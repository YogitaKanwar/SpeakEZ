import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

ML_MODE = os.getenv("ML_MODE", "mock").strip().lower()
DEVICE = os.getenv("DEVICE", "cpu").strip().lower()

if ML_MODE != "mock":
    raise ValueError("B1 supports ML_MODE=mock only; real ML models are not implemented.")

