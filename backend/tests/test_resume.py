import json
import sys
import types
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select

import database as db
import resume
from main import app


def pdf_bytes(text="Python SQL project built a reporting dashboard", pages=1):
    """Tiny real PDF fixture with a standard font, text stream and correct xref."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    page_ids = []
    for _ in range(pages):
        page_id = len(objects) + 1
        page_ids.append(page_id)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>".encode())
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 30 740 Td ({escaped}) Tj ET".encode()
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{page} 0 R' for page in page_ids)}] /Count {pages} >>".encode()
    data = b"%PDF-1.4\n"
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data)); data += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"
    start = len(data)
    data += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    data += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    return data + f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF".encode()


@pytest.fixture
def client(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'resume.sqlite'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with TestClient(app) as connection:
        yield connection
    engine.dispose()


def test_real_pdf_extraction_without_storage(client):
    response = client.post("/resume/extract", files={"file": ("resume.pdf", pdf_bytes(), "application/pdf")})
    assert response.status_code == 200, response.text
    assert "Python SQL" in response.json()["text"]
    assert response.json()["stored"] is False
    with db.connection() as connection:
        assert connection.scalars(select(db.SavedResume)).all() == []


@pytest.mark.parametrize("data,mime,status", [(b"x", "text/plain", 415), (b"not pdf", "application/pdf", 422),
    (b"%PDF-broken", "application/pdf", 422), (pdf_bytes(""), "application/pdf", 422),
    (pdf_bytes(pages=16), "application/pdf", 413), (b"%PDF-" + b"x" * (5 * 1024 * 1024), "application/pdf", 413)], ids=["wrong-type", "not-pdf", "broken-pdf", "scanned", "too-many-pages", "too-large"])
def test_invalid_scanned_long_or_oversized_pdf(client, data, mime, status):
    assert client.post("/resume/extract", files={"file": ("resume.pdf", data, mime)}).status_code == status


def test_fallback_questions_match_evidence_and_storage_consent(client):
    auth = {"X-User-ID": str(uuid.uuid4())}
    body = {"resume_text": "Built a Python SQL reporting project.\nCreated a dashboard for a local team.", "jd_text": "Python SQL Docker communication skills required"}
    response = client.post("/resume/prepare", headers=auth, json=body)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["match"]["score"] is None
    assert data["matcher_source"] == "keyword_fallback"
    assert data["match"]["matched_skills"] == ["python", "sql"]
    assert "docker" in data["match"]["missing_skills"]
    assert len(data["questions"]) == 5
    assert "Built a Python SQL" in data["questions"][0]["question_text"]
    with db.connection() as connection:
        assert connection.scalars(select(db.SavedResume)).all() == []
    assert client.post("/resume/prepare", headers=auth, json={**body, "save": True}).json()["resume_stored"] is True
    with db.connection() as connection:
        assert len(connection.scalars(select(db.SavedResume)).all()) == 1


def test_typed_member_a_matcher_and_invalid_evidence_fallback(monkeypatch):
    module = types.ModuleType("test_resume_matcher_module")
    module.match = lambda resume_text, jd_text: {"score": 72, "matched_skills": ["sql"], "missing_skills": [], "supporting_lines": [{"skill": "sql", "line": "SQL project"}]}
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setenv("RESUME_MATCHER", f"{module.__name__}:match")
    assert resume.match_resume("SQL project", "SQL required")[1] == "member_a_matcher"
    assert resume.match_resume("No matching evidence", "SQL required")[1] == "keyword_fallback"
