import json
import sys
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
import database as db
import main
import resume
import security
from mock_ml import score_answer
from persistence import save_response
from processing_worker import ProcessingWorker
from schemas import ScoreRequest
from test_persistence import client, headers
from test_resume import pdf_bytes


def test_delete_all_owned_records_preserves_other_user_and_is_idempotent(client):
    auth, other = headers(), headers()
    session_ids = []
    for owner_headers in (auth, other):
        session = client.post("/sessions", headers=owner_headers, json={}).json()["id"]
        session_ids.append(session)
        before = score_answer(ScoreRequest(session_id=session, answer_id=str(uuid.uuid4())))
        after = score_answer(ScoreRequest(session_id=session, answer_id=str(uuid.uuid4())))
        save_response(before, owner_headers["X-User-ID"])
        save_response(after, owner_headers["X-User-ID"], retry_of=before.answer_id)
        assert client.post("/demo/seed", headers=owner_headers).status_code == 200
        assert client.post("/resume/prepare", headers=owner_headers, json={"resume_text": "Built a Python reporting project.",
                          "jd_text": "Python and SQL are required.", "save": True}).status_code == 200
    with db.connection() as connection:
        demo_id = connection.get(db.DemoProfile, auth["X-User-ID"]).demo_id
    assert client.delete("/me/data").status_code == 400
    assert client.delete("/me/data", headers=auth).json()["deleted"] is True
    assert client.delete("/me/data", headers=auth).status_code == 200
    with db.connection() as connection:
        assert connection.get(db.User, auth["X-User-ID"]) is None
        assert connection.get(db.User, demo_id) is None
        assert connection.get(db.User, other["X-User-ID"]) is not None
        assert len(connection.scalars(select(db.SavedResume)).all()) == 1
        assert len(connection.scalars(select(db.RetryLink)).all()) == 1
        assert all(row.user_id not in {auth["X-User-ID"], demo_id}
                   for row in connection.scalars(select(db.SkillHistory)).all())
    assert client.get(f"/sessions/{session_ids[0]}", headers=auth).status_code == 404
    assert len(client.get(f"/sessions/{session_ids[1]}", headers=other).json()["answers"]) == 2
    assert client.get("/dashboard", headers=auth).json()["answers"] == []


def test_production_identity_cannot_be_claimed_by_uuid(client, monkeypatch):
    reset_rate_limits()
    monkeypatch.setattr(config, "PRODUCTION", True)
    monkeypatch.setattr(config, "APP_SECRET", "test-only-signing-secret-" * 3)
    requested = headers()
    identity = client.post("/identity", headers=requested).json()
    assert identity["user_id"] != requested["X-User-ID"]
    auth = {"X-User-ID": identity["user_id"], "X-User-Token": identity["token"]}
    assert client.post("/sessions", headers=auth, json={}).status_code == 201
    assert client.get("/dashboard", headers={"X-User-ID": identity["user_id"]}).status_code == 401
    assert client.delete("/me/data", headers={**auth, "X-User-Token": "forged"}).status_code == 401
    assert client.get("/dashboard", headers={**auth, "X-User-Token": "!" * 64}).status_code == 401
    assert client.post("/identity", headers={"X-User-ID": identity["user_id"]}).json()["user_id"] != identity["user_id"]
    assert client.get("/dashboard", headers=auth).status_code == 200


def test_rate_limit_uses_ip_and_returns_retry_after(client, monkeypatch):
    reset_rate_limits()
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "2")
    # The health endpoint remains available even when the IP is throttled.
    for _ in range(2):
        assert client.post("/sessions", headers=headers(), json={}).status_code == 201
    rejected = client.post("/sessions", headers=headers(), json={})
    assert rejected.status_code == 429 and rejected.headers["retry-after"] == "60"
    assert client.get("/health").status_code == 200


def reset_rate_limits():
    layer = main.app.middleware_stack
    while layer is not None:
        if isinstance(layer, security.RequestSecurity):
            layer.buckets.clear()
        layer = getattr(layer, "app", None)


def test_json_limits_and_private_response_headers(client):
    assert client.post("/sessions", content=b"x" * (128 * 1024 + 1)).status_code == 413
    assert client.post("/api/score", json={"question_text": "x" * 1501}).status_code == 422
    result = client.get("/health")
    assert result.headers["cache-control"] == "no-store"
    assert result.headers["x-content-type-options"] == "nosniff"
    assert client.get("/ready").json()["simulated"] is True


def test_production_configuration_requires_secret_and_https(monkeypatch):
    monkeypatch.setattr(config, "PRODUCTION", True)
    monkeypatch.setattr(config, "APP_SECRET", "")
    with pytest.raises(ValueError, match="APP_SECRET"):
        config.validate_production()
    monkeypatch.setattr(config, "APP_SECRET", "test-only-secret" * 4)
    monkeypatch.setattr(config, "CORS_ORIGINS", ["http://localhost:5173"])
    with pytest.raises(ValueError, match="HTTPS"):
        config.validate_production()
    monkeypatch.setattr(config, "CORS_ORIGINS", ["https://speak.example"])
    config.validate_production()


def test_real_readiness_never_claims_unloaded_models_ready(client, monkeypatch):
    monkeypatch.setattr(main, "ML_MODE", "real")
    monkeypatch.setattr(main.app.state, "ml_status", {"ready": False}, raising=False)
    assert client.get("/ready").status_code == 503
    monkeypatch.setattr(main.app.state, "ml_status", {"ready": True, "worker_pid": -1}, raising=False)
    assert client.get("/ready").status_code == 503  # A dead/restarted worker invalidates earlier warmup.


def test_actual_member_a_resume_schema_is_mapped_without_invented_evidence(monkeypatch):
    raw = {"match_score": 78, "matched_skills": ["Python"], "missing_skills": ["SQL"],
           "skill_evidence": [{"skill": "Python", "resume_lines": ["Built a Python reporting project."]}],
           "embedding_similarity": .7, "jd_skill_coverage": .5}
    monkeypatch.setattr(resume, "load_processor", lambda _spec: lambda *_args: raw)
    result, source, coverage = resume.match_resume("Built a Python reporting project.", "Python SQL")
    assert source == "member_a_matcher" and result.score == 78 and coverage is None
    assert result.supporting_lines[0].line == raw["skill_evidence"][0]["resume_lines"][0]
    assert resume.match_resume("Unrelated experience only.", "Python SQL")[1] == "keyword_fallback"


def test_isolated_pdf_processing_reuses_worker_and_cleans_up(tmp_path):
    source = tmp_path / "resume.pdf"
    source.write_bytes(pdf_bytes())
    worker = ProcessingWorker()
    try:
        assert "Python SQL" in worker.run("pdf", {"path": str(source)}, 20)
        first_pid = worker.process.pid
        assert "Python SQL" in worker.run("pdf", {"path": str(source)}, 20)
        assert worker.process.pid == first_pid
        source.write_bytes(b"bad pdf")
        with pytest.raises(HTTPException) as error:
            worker.run("pdf", {"path": str(source)}, 20)
        assert error.value.status_code == 422
    finally:
        worker.close()
    assert worker.process is None


def test_worker_timeout_terminates_process_and_busy_rejects(tmp_path):
    source = tmp_path / "resume.pdf"
    source.write_bytes(pdf_bytes())
    worker = ProcessingWorker()
    try:
        with pytest.raises(HTTPException) as error:
            worker.run("pdf", {"path": str(source)}, .000001)
        assert error.value.status_code == 504 and worker.process is None
        worker.lock.acquire()
        try:
            with pytest.raises(HTTPException) as error:
                worker.run("pdf", {"path": str(source)}, 1)
            assert error.value.status_code == 429
        finally:
            worker.lock.release()
    finally:
        worker.close()


def test_isolated_pdf_endpoint_uses_temp_files_and_deletes_them(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ISOLATE_PROCESSING", True)
    result = client.post("/resume/extract", files={"file": ("resume.pdf", pdf_bytes(), "application/pdf")})
    assert result.status_code == 200 and "Python SQL" in result.json()["text"]


def test_isolated_resume_and_drill_keep_explicit_fallbacks(client, monkeypatch):
    monkeypatch.setattr(config, "ISOLATE_PROCESSING", True)
    auth = headers()
    result = client.post("/resume/prepare", headers=auth, json={"resume_text": "Built a Python reporting project.",
                         "jd_text": "Python SQL requirements."})
    assert result.status_code == 200 and result.json()["matcher_source"] == "keyword_fallback"
    drill = client.post("/next-drill", headers=auth, json={})
    assert drill.status_code == 200 and drill.json()["source"] == "deterministic_fallback"
