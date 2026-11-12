import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import interview
import llm
from main import app


def test_bank_has_sixty_tagged_questions():
    bank = json.loads(Path(interview.__file__).with_name("questions.json").read_text())
    assert len(bank) == 60
    assert len({item["id"] for item in bank}) == 60
    assert len({item["question_text"] for item in bank}) == 60
    assert {"fluency", "structure", "relevance", "delivery"} <= {item["target_skill"] for item in bank}
    assert {item["difficulty"] for item in bank} == {1, 2, 3, 4, 5}


@pytest.mark.parametrize("count", [1, 3, 6])
def test_missing_key_role_questions_fallback(count, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with TestClient(app) as client:
        response = client.post("/interview/questions", json={"role": "Data analyst", "difficulty": 3, "count": count})
        assert response.status_code == 200
        data = response.json()
        assert len(data["questions"]) == count
        assert all("Data analyst" in question["question_text"] for question in data["questions"])
        assert data["source"] == "local_question_bank"
        followup = client.post("/interview/followup", json={"question_text": "Example?", "transcript": "I built a dashboard."}).json()
        assert "I built a dashboard" in followup["question"]["question_text"]
        assert client.post("/interview/structure", json={"transcript": ""}).json()["score"] is None


@pytest.mark.parametrize("failure", ["timeout", "http", "bad_json", "bad_schema"])
def test_llm_failure_retries_and_returns_no_invented_result(monkeypatch, failure):
    monkeypatch.setenv("LLM_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("LLM_ENDPOINT", "https://example.invalid/chat/completions")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    calls = []
    def handle(request):
        calls.append(request)
        if failure == "timeout": raise httpx.ReadTimeout("test timeout")
        if failure == "http": return httpx.Response(503)
        content = "not json" if failure == "bad_json" else '{"questions":[]}'
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
    original = httpx.Client
    monkeypatch.setattr(llm.httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs))
    assert llm.call_json("test", {}, interview.Questions) is None
    assert len(calls) == 2


def test_valid_llm_json_and_nonfabricated_checklist(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("LLM_ENDPOINT", "https://example.invalid/chat/completions")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    output = {"questions": [{"id": "one", "question_text": "Explain a useful example.", "target_skill": "structure", "difficulty": 2, "category": "behavioural"}]}
    original = httpx.Client
    monkeypatch.setattr(llm.httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(output)}}]})), **kwargs))
    assert llm.call_json("test", {}, interview.Questions).questions[0].id == "one"
    monkeypatch.delenv("LLM_API_KEY")
    result = interview.structure(interview.StructureInput(transcript="During the project I built a tool because users needed it. The result improved."))
    assert result["source"] == "heuristic_checklist"
    assert result["score"] is None
    assert any(check["present"] for check in result["star"])


def rubric_output():
    return {"prep": [{"name": "Example", "present": True, "evidence": "I built a dashboard"}],
            "star": [], "score": 70, "reasons": ["The result needs detail."],
            "relevance_rubric_score": 84, "relevance_rubric_reason": "Direct example of the requested project."}


@pytest.mark.parametrize("invented_evidence", [False, True])
def test_structure_uses_shared_relevance_assessment_without_a_new_prompt(monkeypatch, invented_evidence):
    from relevance_rubric import RubricResult
    monkeypatch.setenv("LLM_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("LLM_ENDPOINT", "https://example.invalid/chat/completions")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    output = {key: value for key, value in rubric_output().items() if not key.startswith("relevance_")}
    if invented_evidence:
        output["prep"][0]["evidence"] = "Invented achievement"
    received = []
    def assess(question, answer):
        received.append((question, answer))
        return RubricResult(score=84, reason="Direct example of the requested project.")
    monkeypatch.setattr(interview, "assess_relevance", assess)
    requests = []
    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(output)}}]})
    original = httpx.Client
    monkeypatch.setattr(llm.httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs))
    result = interview.structure(interview.StructureInput(question_text="Describe a project you built.",
        transcript="I built a dashboard", allow_llm=True))
    assert len(requests) == 1
    assert "relevance_rubric_score" not in requests[0]["messages"][0]["content"]
    assert received == [("Describe a project you built.", "I built a dashboard")]
    assert result["relevance_rubric_score"] == 84
    assert result["score"] == (None if invented_evidence else 70)


def test_offline_or_missing_question_does_not_invent_relevance(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    result = interview.structure(interview.StructureInput(question_text="Describe a project.", transcript="I built it.", allow_llm=True))
    assert result["relevance_rubric_score"] is None
    assert result["relevance_rubric_reason"] is None
