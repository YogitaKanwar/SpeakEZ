import json

import pytest

from ml.features import relevance


def test_relevance_blends_similarity_and_rubric(monkeypatch, tmp_path):
    config = tmp_path / "weights.json"
    config.write_text(json.dumps({"relevance": {
        "similarity_weight": 0.75, "rubric_weight": 0.25,
        "similarity_scale": 1.0, "similarity_offset": 0.0,
    }}), encoding="utf-8")
    monkeypatch.setattr(relevance, "WEIGHTS_PATH", config)
    monkeypatch.setattr(relevance, "cosine_similarity", lambda _q, _a: 0.8)

    result = relevance.relevance_score("What is Python?", "Python is a language.", rubric_score=60)

    assert result["relevance_score"] == 75.0
    assert "rubric" in result["reason"]
    assert result["semantic_similarity"] == 0.8


def test_relevance_without_rubric_uses_similarity_only(monkeypatch, tmp_path):
    config = tmp_path / "weights.json"
    config.write_text(json.dumps({"relevance": {
        "similarity_weight": 0.75, "rubric_weight": 0.25,
        "similarity_scale": 1.0, "similarity_offset": 0.0,
    }}), encoding="utf-8")
    monkeypatch.setattr(relevance, "WEIGHTS_PATH", config)
    monkeypatch.setattr(relevance, "cosine_similarity", lambda _q, _a: 0.42)
    result = relevance.relevance_score("Question", "Answer")
    assert result["relevance_score"] == 42.0
    assert result["rubric_score"] is None
    assert result["score_type"] == "topic_match"
    assert result["topic_match"] == 42.0


def test_topic_match_is_capped_below_learned_threshold(monkeypatch, tmp_path):
    config = tmp_path / "weights.json"
    config.write_text(json.dumps({"relevance": {
        "similarity_weight": 1.0, "rubric_weight": 0.0,
        "similarity_scale": 1.0, "similarity_offset": 0.0,
        "off_topic_similarity_threshold": 20.0, "off_topic_score_cap": 12.0,
    }}), encoding="utf-8")
    monkeypatch.setattr(relevance, "WEIGHTS_PATH", config)
    monkeypatch.setattr(relevance, "cosine_similarity", lambda _q, _a: 0.18)
    result = relevance.relevance_score("Question", "Answer")
    assert result["relevance_score"] == 12.0
    assert result["topic_match"] == 12.0


@pytest.mark.parametrize("kwargs", [
    {"question": "", "answer": "answer"},
    {"question": "question", "answer": ""},
])
def test_relevance_rejects_empty_text(kwargs):
    with pytest.raises(ValueError):
        relevance.relevance_score(**kwargs)


def test_relevance_rejects_out_of_range_rubric():
    with pytest.raises(ValueError, match="between 0 and 100"):
        relevance.relevance_score("question", "answer", 101)
