import json
import sys
import types

import httpx
import pytest

import llm
import relevance_rubric as adapter


@pytest.mark.parametrize("output", [
    {"score": 84, "reason": "Specific supporting example."},
    {"score": 101, "reason": "Invalid range."},
    {"score": 50},
    {"score": 50, "reason": "line one\nline two"},
])
def test_shared_rubric_owns_prompt_and_wrapper_preserves_temperature(monkeypatch, output):
    monkeypatch.setenv("LLM_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("LLM_ENDPOINT", "https://example.invalid/chat/completions")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    received, requests = [], []
    module = types.ModuleType("ml.features.rubric_relevance")
    shared_prompt = "Shared rubric prompt with its own criteria and question/answer."
    def shared(question, answer, llm):
        received.append((question, answer))
        return llm(shared_prompt, temperature=0.0)
    module.rubric_relevance = shared
    monkeypatch.setitem(sys.modules, module.__name__, module)
    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(output)}}]})
    original = httpx.Client
    monkeypatch.setattr(llm.httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs))
    result = adapter.assess_relevance("Describe a project.", "I built a dashboard.")
    assert received == [("Describe a project.", "I built a dashboard.")]
    assert shared_prompt in requests[0]["messages"][0]["content"]
    assert requests[0]["temperature"] == 0.0
    if output.get("score") == 84:
        assert result.score == 84
        assert len(requests) == 1
    else:
        assert result is None
        assert len(requests) == 2


def test_offline_shared_rubric_stays_unavailable(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    module = types.ModuleType("ml.features.rubric_relevance")
    module.rubric_relevance = lambda question, answer, llm: llm("Shared prompt", temperature=0)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    assert adapter.assess_relevance("Question?", "Answer.") is None


def test_missing_shared_rubric_does_not_use_an_independent_prompt(monkeypatch):
    monkeypatch.setitem(sys.modules, "ml.features.rubric_relevance", None)
    monkeypatch.setattr(adapter, "call_json", lambda *args, **kwargs: pytest.fail("Do not invent a rubric prompt"))
    assert adapter.assess_relevance("Question?", "Answer.") is None


def test_actual_shared_rubric_accepts_backend_provider_wrapper(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("LLM_ENDPOINT", "https://example.invalid/chat/completions")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    requests = []
    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert payload["temperature"] == 0
        assert "Assess all three criteria" in payload["messages"][0]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(
            {"score": 84, "reason": "Direct answer with a specific example."})}}]})
    original = httpx.Client
    monkeypatch.setattr(llm.httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs))
    result = adapter.assess_relevance("Describe a project.", "I built a dashboard.")
    assert result.score == 84
    assert result.reason == "Direct answer with a specific example."
    assert len(requests) == 1
