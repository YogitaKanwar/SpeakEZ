from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from audio import AudioBodyLimit, validate_audio
from config import DEVICE, ML_MODE
from mock_ml import score_answer
from mock_ml import score_recording
from ml_service import process_recording
from schemas import ScoreRequest, ScoreResponse

app = FastAPI(
    title="SpeakEZ API",
    description="B1 development API; scoring responses are simulated.",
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
        "inference_status": "simulated" if ML_MODE == "mock" else "requires_member_a_and_contract_provenance_update",
    }


@app.post("/api/score", response_model=ScoreResponse)
def score(request: ScoreRequest) -> ScoreResponse:
    if ML_MODE == "real":
        raise HTTPException(409, "Real mode requires a recording. Use /api/audio/score; sample JSON is not inference.")
    return score_answer(request)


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
    def process(path, duration):
        if ML_MODE == "real":
            return process_recording(path, duration, request)
        return score_recording(request, duration)

    return validate_audio(audio, process)
