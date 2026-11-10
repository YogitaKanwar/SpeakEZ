from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import DEVICE, ML_MODE
from mock_ml import score_answer
from schemas import ScoreRequest, ScoreResponse

app = FastAPI(
    title="SpeakEZ API",
    description="B1 development API; scoring responses are simulated.",
    version="0.1.0",
)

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
def health() -> dict[str, str | float]:
    return {
        "status": "ok",
        "ml_mode": ML_MODE,
        "device": DEVICE,
        "model_load_time_ms": 0.0,
    }


@app.post("/api/score", response_model=ScoreResponse)
def score(request: ScoreRequest) -> ScoreResponse:
    return score_answer(request)
