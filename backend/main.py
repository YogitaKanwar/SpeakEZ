from typing import Annotated
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from audio import AudioBodyLimit, validate_audio
from config import DEVICE, ML_MODE
from mock_ml import score_answer
from mock_ml import score_recording
from ml_service import process_recording
from schemas import ScoreRequest, ScoreResponse
import database
from persistence import router_for, save_response, owner
from fastapi import Header


@asynccontextmanager
async def lifespan(app):
    database.init_db()
    yield

app = FastAPI(
    lifespan=lifespan,
    title="SpeakEZ API",
    description="Communication coaching API with explicit simulated or real score provenance.",
    version="0.1.0",
)

app.add_middleware(AudioBodyLimit)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "ml_mode": ML_MODE,
        "device": DEVICE,
        "model_load_time_ms": 0.0 if ML_MODE == "mock" else None,
        "inference_status": "simulated" if ML_MODE == "mock" else "requires_configured_member_a_processor",
    }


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
