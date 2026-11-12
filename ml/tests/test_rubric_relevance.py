import json

import pytest

from ml.features.rubric_relevance import rubric_relevance


def test_rubric_relevance_calls_injected_callable_at_zero_temperature():
    calls = []

    def fake_llm(prompt, temperature=1.0):
        calls.append((prompt, temperature))
        return {"score": 82, "reason": "The answer gives a specific example and answers the question."}

    result = rubric_relevance("Why this role?", "I built a dashboard in Python.", llm=fake_llm)
    assert result == {
        "score": 82.0,
        "reason": "The answer gives a specific example and answers the question.",
    }
    assert calls[0][1] == 0.0
    assert "generic statement" in calls[0][0]


def test_rubric_relevance_retries_invalid_json_once():
    outputs = iter([
        "not json",
        json.dumps({"score": 45, "reason": "It partly answers the question."}),
    ])
    calls = []

    def fake_llm(prompt, temperature=1.0):
        calls.append((prompt, temperature))
        return next(outputs)

    result = rubric_relevance("Question?", "Some answer", llm=fake_llm)
    assert result["score"] == 45.0
    assert len(calls) == 2
    assert all(temperature == 0.0 for _prompt, temperature in calls)
    assert "corrected JSON" in calls[1][0]


def test_rubric_relevance_rejects_unrecoverable_output():
    calls = []

    def fake_llm(_prompt, temperature=0.0):
        calls.append(temperature)
        return '{"score": 120, "reason": "Too high."}'

    with pytest.raises(ValueError, match="between 0 and 100"):
        rubric_relevance("Question?", "Answer", llm=fake_llm)
    assert calls == [0.0, 0.0]
