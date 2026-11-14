from typing import Annotated
from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from audio import AudioBodyLimit, validate_audio
from config import CORS_ORIGINS, DEVICE, ML_MODE, validate_production
from mock_ml import score_answer
from mock_ml import score_recording
from ml_service import process_recording
from schemas import ScoreRequest, ScoreResponse
import database
from persistence import router_for, save_response, owner
from fastapi import Header
from starlette.responses import JSONResponse


@asynccontextmanager
async def lifespan(app):
    validate_production()
    database.init_db()
    import config
    if config.ML_MODE == "real" and os.getenv("ML_WARMUP", "false").lower() == "true":
        try:
            from processing_worker import deadline, worker
            app.state.ml_status = worker.run("warmup", {}, deadline("ML_TIMEOUT_SECONDS", 120))
            app.state.ml_status["worker_pid"] = worker.process.pid
        except HTTPException:
            app.state.ml_status = {"ready": False, "error": "Model warmup failed or timed out."}
    yield
    from processing_worker import worker
    worker.close()

app = FastAPI(
    lifespan=lifespan,
    title="SpeakEZ API",
    description="Communication coaching API with explicit simulated or real score provenance.",
    version="0.1.0",
)


@app.exception_handler(Exception)
async def unexpected_error(request, error):
    logging.getLogger("speakez").error("Unhandled backend error: %s", type(error).__name__)
    return JSONResponse({"detail": "An unexpected server error occurred. Please retry."}, status_code=500)

app.add_middleware(AudioBodyLimit)
from security import RequestSecurity, router as identity_router
app.add_middleware(RequestSecurity)
app.include_router(identity_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-User-ID", "X-User-Token"],
)


@app.get("/health")
def health() -> dict[str, object]:
    models = model_status()
    return {
        "status": "ok",
        "ml_mode": ML_MODE,
        "device": DEVICE,
        "model_load_time_ms": 0.0 if ML_MODE == "mock" else models.get("model_load_time_ms"),
        "inference_status": "simulated" if ML_MODE == "mock" else "ready" if models["ready"] else "requires_configured_member_a_processor",
        "models": models,
    }


def model_status():
    status = dict(getattr(app.state, "ml_status", {"ready": ML_MODE == "mock", "provenance": "simulated" if ML_MODE == "mock" else "not_loaded"}))
    if ML_MODE == "real" and status["ready"]:
        from processing_worker import worker
        status["ready"] = bool(worker.process is not None and worker.process.is_alive()
                               and worker.process.pid == status.get("worker_pid"))
    return status


@app.get("/ready")
def ready():
    from sqlalchemy import text
    with database.connection() as connection:
        connection.execute(text("SELECT 1"))
    status = model_status()
    if not status["ready"]:
        raise HTTPException(503, "Models are not ready. Check the configured ML module, weights and warmup.")
    return {"ready": True, "ml_mode": ML_MODE, "simulated": ML_MODE == "mock"}


@app.post("/api/score", response_model=ScoreResponse)
def score(request: ScoreRequest, x_user_id: str | None = Header(default=None)) -> ScoreResponse:
    if ML_MODE == "real":
        raise HTTPException(409, "Real mode requires a recording. Use /api/audio/score; sample JSON is not inference.")
    response = score_answer(request)
    if x_user_id:
        response.flags.append("demo_sample")
    return save_response(response, owner(x_user_id), "sample") if x_user_id else response


@app.post("/api/audio/score", response_model=ScoreResponse)
def score_audio(
    audio: Annotated[UploadFile, File(description="1–180 seconds; up to 10 MiB")],
    metadata: Annotated[str, Form(description="JSON using the existing ScoreRequest contract")],
) -> ScoreResponse:
    try:
        request = ScoreRequest.model_validate_json(metadata)
    except ValidationError as exc:
        audio.file.close()
        raise HTTPException(422, "Invalid recording metadata; use the ScoreRequest schema.") from exc
    return score_upload(audio, request)


def score_upload(audio: UploadFile, request: ScoreRequest) -> ScoreResponse:
    def process(path, duration):
        if ML_MODE == "real":
            return process_recording(path, duration, request)
        return score_recording(request, duration)

    try:
        return validate_audio(audio, process)
    except ValidationError as error:
        raise HTTPException(422, "Camera aggregates or processor response violate the recording contract.") from error


app.include_router(router_for(score_upload))
from interview import router as interview_router
app.include_router(interview_router)
from resume import router as resume_router
app.include_router(resume_router)
from coaching import router as coaching_router
app.include_router(coaching_router)
from privacy import router as privacy_router
app.include_router(privacy_router)
