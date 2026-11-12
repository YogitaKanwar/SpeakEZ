import json

from ml.features import resume_match


def test_resume_match_finds_skills_and_evidence(monkeypatch, tmp_path):
    config = tmp_path / "weights.json"
    config.write_text(json.dumps({"resume_match": {
        "embedding_weight": 0.4, "skills_coverage_weight": 0.6,
    }}), encoding="utf-8")
    monkeypatch.setattr(resume_match, "WEIGHTS_PATH", config)
    monkeypatch.setattr(resume_match, "cosine_similarity", lambda _r, _j: 0.5)
    monkeypatch.setattr(resume_match, "_MATCHER", None)

    resume = "Built data pipelines with Python and pandas.\nPresented results to a small team."
    jd = "Need Python, pandas, SQL, and teamwork."
    result = resume_match.match(resume, jd)

    assert result["matched_skills"] == ["pandas", "Python"] or set(result["matched_skills"]) == {"pandas", "Python"}
    assert set(result["missing_skills"]) == {"SQL", "teamwork"}
    evidence = {item["skill"]: item["resume_lines"] for item in result["skill_evidence"]}
    assert evidence["Python"] == ["Built data pipelines with Python and pandas."]
    assert evidence["pandas"] == ["Built data pipelines with Python and pandas."]
    assert 0 <= result["match_score"] <= 100


def test_resume_match_rejects_blank_resume():
    try:
        resume_match.match("  ", "Python required")
    except ValueError as error:
        assert "resume_text" in str(error)
    else:
        raise AssertionError("blank resume should be rejected")
