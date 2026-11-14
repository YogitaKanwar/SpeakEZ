import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

ML_MODE = os.getenv("ML_MODE", "mock").strip().lower()
DEVICE = os.getenv("DEVICE", "cpu").strip().lower()

if ML_MODE not in {"mock", "real"}:
    raise ValueError("ML_MODE must be mock or real.")

# This is a proposed callable boundary, not a claim that Member A's module exists.
ML_PROCESSOR = os.getenv("ML_PROCESSOR", "ml.api:process_audio").strip()
COMPUTE_TYPE = os.getenv("COMPUTE_TYPE", "int8").strip()

APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
PRODUCTION = APP_ENV == "production"
APP_SECRET = os.getenv("APP_SECRET", "")
CORS_ORIGINS = [origin.strip() for origin in os.getenv(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"
).split(",") if origin.strip()]
ISOLATE_PROCESSING = os.getenv("ISOLATE_PROCESSING", "true" if PRODUCTION else "false").lower() == "true"


def validate_production():
    if PRODUCTION:
        if len(APP_SECRET) < 32:
            raise ValueError("Production requires an APP_SECRET of at least 32 characters.")
        if not CORS_ORIGINS or any(not origin.startswith("https://") or "*" in origin for origin in CORS_ORIGINS):
            raise ValueError("Production CORS_ORIGINS must list explicit HTTPS origins.")

