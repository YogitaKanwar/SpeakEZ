"""Report installed ML dependencies and available compute resources."""

from __future__ import annotations

import importlib
import importlib.metadata
import psutil


LIBRARIES: tuple[tuple[str, str], ...] = (
    ("torch", "torch"),
    ("faster-whisper", "faster_whisper"),
    ("silero-vad", "silero_vad"),
    ("librosa", "librosa"),
    ("praat-parselmouth", "parselmouth"),
    ("numpy", "numpy"),
    ("pandas", "pandas"),
    ("scikit-learn", "sklearn"),
    ("xgboost", "xgboost"),
    ("shap", "shap"),
    ("joblib", "joblib"),
    ("sentence-transformers", "sentence_transformers"),
    ("spacy", "spacy"),
    ("matplotlib", "matplotlib"),
    ("pytest", "pytest"),
    ("psutil", "psutil"),
)


def installed_version(distribution: str, module: object) -> str:
    """Return the package version, falling back to the imported module."""
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return str(getattr(module, "__version__", "version unavailable"))


def main() -> int:
    """Import each dependency and print software and hardware status."""
    failures: list[str] = []
    for distribution, module_name in LIBRARIES:
        try:
            module = importlib.import_module(module_name)
            print(f"{distribution}: {installed_version(distribution, module)}")
        except Exception as exc:  # Report all missing/broken packages in one run.
            failures.append(distribution)
            print(f"{distribution}: IMPORT FAILED ({exc})")

    try:
        import torch

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            free_bytes, total_bytes = torch.cuda.mem_get_info(0)
            print(f"GPU: {props.name}")
            print(
                "GPU memory: "
                f"{free_bytes / (1024 ** 3):.1f} GiB free / "
                f"{total_bytes / (1024 ** 3):.1f} GiB total"
            )
        else:
            print("GPU: unavailable (CPU mode)")
    except Exception as exc:
        print(f"GPU: unable to query ({exc})")

    memory = psutil.virtual_memory()
    print(f"Free RAM: {memory.available / (1024 ** 3):.1f} GiB")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
