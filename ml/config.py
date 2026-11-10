"""Shared paths and conservative defaults for laptop-friendly ML jobs."""

from pathlib import Path
import torch

ML_ROOT = Path(__file__).resolve().parent
DATA_DIR = ML_ROOT / "data"
FEATURES_DIR = ML_ROOT / "features"
MODELS_DIR = ML_ROOT / "models"
RESULTS_DIR = ML_ROOT / "results"
NOTEBOOKS_DIR = ML_ROOT / "notebooks"
TOOLS_DIR = ML_ROOT / "tools"
TESTS_DIR = ML_ROOT / "tests"

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
COMPUTE_TYPE = "float16" if DEVICE == "cuda" else "int8"
# Small batches reduce peak memory on 12 GB systems and remain safe on CPU.
BATCH_SIZE = 2 if DEVICE == "cuda" else 1
CHUNK_SECONDS = 30
VAD_PAUSE_THRESHOLD_SEC = 0.7

for _directory in (DATA_DIR, FEATURES_DIR, MODELS_DIR, RESULTS_DIR):
    _directory.mkdir(parents=True, exist_ok=True)
