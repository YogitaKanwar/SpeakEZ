"""Small, shared CPU-only sentence embedding helper."""

from __future__ import annotations

from typing import Any

import numpy as np
from sentence_transformers import SentenceTransformer

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
_MODEL: Any = None


def _get_model() -> Any:
    """Load the compact encoder once, always on CPU for backend safety."""
    global _MODEL
    if _MODEL is None:
        try:
            # Backend requests must not stall while trying to reach the Hub.
            # Cache the checkpoint during setup, then use it offline at runtime.
            _MODEL = SentenceTransformer(MODEL_NAME, device="cpu", local_files_only=True)
        except OSError as exc:
            raise RuntimeError(
                f"{MODEL_NAME} is not cached locally. Download it once during setup "
                "with SentenceTransformer(model_name, device='cpu')."
            ) from exc
    return _MODEL


def encode_texts(texts: list[str]) -> np.ndarray:
    """Encode a small batch on CPU; normalized rows make dot products cosine."""
    if any(not isinstance(text, str) for text in texts):
        raise TypeError("All texts must be strings")
    if not texts:
        return np.empty((0, 0), dtype=np.float32)
    return _get_model().encode(
        [text if text.strip() else " " for text in texts],
        batch_size=8,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )


def cosine_similarity(text_a: str, text_b: str) -> float:
    """Return cosine similarity for two texts using normalized embeddings."""
    if not isinstance(text_a, str) or not isinstance(text_b, str):
        raise TypeError("Both inputs must be strings")
    if not text_a.strip() or not text_b.strip():
        return 0.0
    vectors = encode_texts([text_a, text_b])
    return float(np.clip(np.dot(vectors[0], vectors[1]), -1.0, 1.0))


__all__ = ["cosine_similarity", "encode_texts", "MODEL_NAME"]
