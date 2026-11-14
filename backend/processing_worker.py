"""One reusable spawned worker; kill and restart it on a processing deadline.

File paths and request/state metadata cross the pipe. Result files live in a temporary
directory and are deleted on success, error, or timeout. Model imports remain
cached in the worker between successful jobs.
"""

import json
import multiprocessing
import os
import tempfile
import threading
from pathlib import Path

from fastapi import HTTPException


def _serve(pipe):
    while True:
        try:
            task, payload, destination = pipe.recv()
        except EOFError:
            break
        try:
            if task == "audio":
                from ml_service import process_recording_local
                from schemas import ScoreRequest
                result = process_recording_local(Path(payload["path"]), payload["duration"],
                                                 ScoreRequest.model_validate(payload["request"])).model_dump()
            elif task == "pdf":
                from resume import parse_pdf_text
                result = parse_pdf_text(Path(payload["path"]).read_bytes())
            elif task == "resume":
                from resume import match_resume_local
                match, source, coverage = match_resume_local(payload["resume_text"], payload["jd_text"])
                result = {"match": match.model_dump(), "source": source, "coverage": coverage}
            elif task == "adaptive":
                from ml_service import load_processor
                result = load_processor(payload["specification"])(payload["state"], payload["mode"])
            elif task == "warmup":
                import config
                from ml_service import load_processor
                function = load_processor(config.ML_PROCESSOR)
                import sys
                module = sys.modules[function.__module__]
                errors = getattr(module, "_model_load_errors", [])
                result = {"ready": not errors, "model_load_time_ms": round(getattr(module, "_load_elapsed", 0) * 1000, 2),
                          "error_count": len(errors)}
            else:
                raise ValueError("Unknown processing task")
            Path(destination).write_text(json.dumps({"result": result}, allow_nan=False), encoding="utf-8")
        except HTTPException as error:
            Path(destination).write_text(json.dumps({"status": error.status_code, "detail": error.detail}), encoding="utf-8")
        except Exception:
            Path(destination).write_text(json.dumps({"status": 503, "detail": "Processing unavailable. No substitute result was generated."}), encoding="utf-8")
        pipe.send(True)


class ProcessingWorker:
    def __init__(self):
        self.lock = threading.Lock()
        self.process = None
        self.pipe = None

    def close(self):
        if self.process is not None:
            if self.process.is_alive():
                self.process.terminate()
            self.process.join(timeout=3)
            if self.process.is_alive():
                self.process.kill()
                self.process.join(timeout=3)
            self.process.close()
            self.process = None
        if self.pipe is not None:
            self.pipe.close()
            self.pipe = None

    def run(self, task: str, payload: dict, timeout: float):
        if not self.lock.acquire(blocking=False):
            raise HTTPException(429, "Processing is busy. Please retry shortly.", headers={"Retry-After": "5"})
        try:
            if self.process is None or not self.process.is_alive():
                self.close()
                context = multiprocessing.get_context("spawn")
                self.pipe, child = context.Pipe()
                self.process = context.Process(target=_serve, args=(child,), daemon=True)
                self.process.start()
                child.close()
            with tempfile.TemporaryDirectory(prefix="speakez-result-") as directory:
                result_path = Path(directory) / "result.json"
                try:
                    self.pipe.send((task, payload, str(result_path)))
                    if not self.pipe.poll(timeout):
                        self.close()
                        raise HTTPException(504, "Processing timed out. Please retry with a shorter input.")
                    self.pipe.recv()
                    result = json.loads(result_path.read_text(encoding="utf-8"))
                except (EOFError, BrokenPipeError, OSError, ValueError) as error:
                    self.close()
                    raise HTTPException(503, "Processing worker unavailable. Please retry.") from error
                if "status" in result:
                    raise HTTPException(result["status"], result["detail"])
                return result["result"]
        finally:
            self.lock.release()


worker = ProcessingWorker()


def deadline(name, default):
    return max(0.01, float(os.getenv(name, str(default))))
