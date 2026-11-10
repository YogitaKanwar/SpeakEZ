"""Small smoke tests for shared runtime configuration."""

from ml import config


def test_compute_settings_match_device() -> None:
    assert config.DEVICE in {"cpu", "cuda"}
    assert config.COMPUTE_TYPE == ("float16" if config.DEVICE == "cuda" else "int8")
    assert config.BATCH_SIZE >= 1


def test_workspace_paths_are_scoped_to_ml() -> None:
    assert config.DATA_DIR.parent == config.ML_ROOT
    assert config.MODELS_DIR.parent == config.ML_ROOT
