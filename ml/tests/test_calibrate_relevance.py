import json

import numpy as np
import pandas as pd

from ml.tools import calibrate_relevance


def test_calibration_fits_similarity_and_saves_config(monkeypatch, tmp_path):
    rows = 12
    labels = [0, 1, 2] * 4
    source = tmp_path / "labels.csv"
    pd.DataFrame({
        "question": [f"question {i}" for i in range(rows)],
        "answer": [f"answer {i}" for i in range(rows)],
        "label": labels,
    }).to_csv(source, index=False)
    # Question embeddings are the x-axis; answer embeddings encode cosine.
    def fake_encode(texts):
        count = len(texts) // 2
        indexes = [int(text.rsplit(" ", 1)[1]) for text in texts[:count]]
        cosine = np.asarray(indexes, dtype=float) / (rows - 1)
        q_vectors = np.tile([1.0, 0.0], (count, 1))
        a_vectors = np.column_stack([cosine, np.sqrt(1.0 - cosine**2)])
        return np.vstack([q_vectors, a_vectors])
    monkeypatch.setattr(
        calibrate_relevance, "encode_texts", fake_encode
    )
    config_path = tmp_path / "weights.json"
    config_path.write_text(json.dumps({"relevance": {}, "resume_match": {}}), encoding="utf-8")
    monkeypatch.setattr(calibrate_relevance, "WEIGHTS_PATH", config_path)

    result = calibrate_relevance.fit_weights(source)

    assert result["training_rows"] == rows
    assert result["rubric_weight"] == 0.0
    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["relevance"]["similarity_scale"] > 0


def test_calibration_uses_first_40_and_reports_last_6(monkeypatch, tmp_path):
    rows = 46
    source = tmp_path / "labels.csv"
    pd.DataFrame({
        "question": [f"question {i}" for i in range(rows)],
        "answer": [f"answer {i}" for i in range(rows)],
        "label": [i % 3 for i in range(rows)],
    }).to_csv(source, index=False)
    def fake_encode(texts):
        count = len(texts) // 2
        indexes = [int(text.rsplit(" ", 1)[1]) for text in texts[:count]]
        cosine = np.asarray(indexes, dtype=float) / (rows - 1)
        q_vectors = np.tile([1.0, 0.0], (count, 1))
        a_vectors = np.column_stack([cosine, np.sqrt(1.0 - cosine**2)])
        return np.vstack([q_vectors, a_vectors])
    monkeypatch.setattr(
        calibrate_relevance, "encode_texts", fake_encode
    )
    config_path = tmp_path / "weights.json"
    config_path.write_text(json.dumps({"relevance": {}, "resume_match": {}}), encoding="utf-8")
    monkeypatch.setattr(calibrate_relevance, "WEIGHTS_PATH", config_path)
    monkeypatch.setattr(calibrate_relevance, "ML_DIR", tmp_path)

    result = calibrate_relevance.fit_weights(source, fit_rows=40, holdout_rows=6)

    assert result["training_rows"] == 40
    assert result["holdout"]["rows"] == 6
    assert [pair["row_number"] for pair in result["holdout"]["pairs"]] == list(range(41, 47))
    assert all(pair["question"].startswith("question 4") for pair in result["holdout"]["pairs"])
