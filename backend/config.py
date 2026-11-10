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

