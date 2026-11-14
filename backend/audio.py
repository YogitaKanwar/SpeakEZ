"""Bounded, ephemeral audio ingestion for mock scoring or a real processor boundary."""

import os
import shutil
import subprocess
import tempfile
import wave
import array
from pathlib import Path
from collections.abc import Callable
from typing import TypeVar

import imageio_ffmpeg
from fastapi import HTTPException, UploadFile
from starlette.responses import JSONResponse

MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_AUDIO_BYTES + 64 * 1024
MIN_DURATION_SEC = 1
MAX_DURATION_SEC = 180
ALLOWED_TYPES = {
    "audio/webm", "video/webm", "audio/ogg", "application/ogg",
    "audio/mp4", "video/mp4", "audio/wav", "audio/x-wav", "audio/wave",
}


class AudioBodyLimit:
    """Limit actual body bytes before multipart spooling, including chunked uploads."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["method"] not in {"POST", "PUT", "PATCH", "DELETE"}:
            return await self.app(scope, receive, send)
        limit = MAX_REQUEST_BYTES if scope["path"] in {"/api/audio/score", "/answers", "/resume/extract"} else 128 * 1024
        headers = dict(scope.get("headers", []))
        try:
            declared = int(headers.get(b"content-length", b"0"))
        except ValueError:
            declared = 0
        if declared > limit:
            response = JSONResponse({"detail": "Request exceeds the upload or JSON size limit."}, 413)
            return await response(scope, receive, send)
        # Read at most the limit before parsing, so rejected chunked bodies cannot
        # strand multipart spool files. No user-supplied filename is written.
        messages = []
        count = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            count += len(message.get("body", b""))
            if count > limit:
                response = JSONResponse({"detail": "Request exceeds the upload or JSON size limit."}, 413)
                return await response(scope, receive, send)
            messages.append(message)
            if not message.get("more_body", False):
                break
        iterator = iter(messages)

        async def replay():
            return next(iterator, {"type": "http.disconnect"})

        await self.app(scope, replay, send)


def ffmpeg_executable() -> str:
    return os.getenv("FFMPEG_BINARY") or shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()


T = TypeVar("T")


def validate_audio(upload: UploadFile, process: Callable[[Path, float], T] | None = None) -> T | None:
    """Decode/validate WAV; run a callback while files exist, then delete on every exit."""
    try:
        media_type = (upload.content_type or "").split(";", 1)[0].strip().lower()
        if media_type not in ALLOWED_TYPES:
            raise HTTPException(415, "Use WebM, Ogg, MP4, or WAV audio.")
        data = upload.file.read(MAX_AUDIO_BYTES + 1)
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Audio must be at most 10 MiB.")
        if not data:
            raise HTTPException(422, "The recording is empty.")
        with tempfile.TemporaryDirectory(prefix="speakez-audio-") as directory:
            source = Path(directory) / "source.audio"
            converted = Path(directory) / "normalized.wav"
            source.write_bytes(data)
            try:
                subprocess.run(
                    [ffmpeg_executable(), "-nostdin", "-hide_banner", "-loglevel", "error",
                     "-protocol_whitelist", "file,pipe", "-i", str(source),
                     "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
                     "-c:a", "pcm_s16le", "-t", str(MAX_DURATION_SEC + 1), str(converted)],
                    check=True, capture_output=True, timeout=30,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except (OSError, RuntimeError) as exc:
                raise HTTPException(503, "Audio conversion is unavailable. Check the server ffmpeg setup.") from exc
            except subprocess.TimeoutExpired as exc:
                raise HTTPException(422, "Audio conversion timed out. Try a shorter recording.") from exc
            except subprocess.CalledProcessError as exc:
                raise HTTPException(422, "The file does not contain decodable audio.") from exc
            try:
                with wave.open(str(converted), "rb") as audio:
                    duration = audio.getnframes() / audio.getframerate()
                    if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (16000, 1, 2):
                        raise HTTPException(422, "Audio normalization failed.")
                    samples = array.array("h")
                    samples.frombytes(audio.readframes(audio.getnframes()))
                    peak = max((abs(sample) for sample in samples), default=0)
            except (wave.Error, EOFError) as exc:
                raise HTTPException(422, "The file does not contain valid audio.") from exc
            if not MIN_DURATION_SEC <= duration <= MAX_DURATION_SEC:
                raise HTTPException(422, "Record between 1 and 180 seconds of audio.")
            if process is not None:
                result = process(converted, duration)
                if hasattr(result, "flags") and peak <= 16:
                    result.flags.append("silent_or_near_silent_audio")
                return result
    finally:
        upload.file.close()
