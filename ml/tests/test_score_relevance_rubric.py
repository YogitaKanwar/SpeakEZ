import pandas as pd

from ml.tools import score_relevance_rubric


def test_rubric_batch_adds_column_and_reuses_cache(monkeypatch, tmp_path):
    source = tmp_path / "labels.csv"
    cache = tmp_path / "rubric_cache.csv"
    pd.DataFrame({
        "question": [f"question {i}" for i in range(46)],
        "answer": [f"answer {i}" for i in range(46)],
        "label": [i % 3 for i in range(46)],
    }).to_csv(source, index=False)
    calls = []

    def fake_rubric(question, answer):
        calls.append((question, answer))
        return {"score": 50, "reason": "It partly answers the question."}

    monkeypatch.setattr(score_relevance_rubric, "rubric_relevance", fake_rubric)
    first = score_relevance_rubric.score_file(source, cache)
    assert len(calls) == 46
    assert "rubric_score" in first.columns
    assert len(pd.read_csv(cache)) == 46

    score_relevance_rubric.score_file(source, cache)
    assert len(calls) == 46
