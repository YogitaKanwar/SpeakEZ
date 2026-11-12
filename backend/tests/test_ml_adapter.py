import copy
import importlib
import json
import sys
import types
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main
import ml_service
from ml_adapter import inspect_audio_output, load_audio_json
from mock_ml import score_answer
from schemas import ScoreRequest, ScoreResponse
from test_audio import wav_bytes

SAMPLE = Path(__file__).with_name("fixtures") / "sample_audio_output.utf16.json"


def complete_fixture():
    data = score_answer(ScoreRequest()).model_dump()
    speech = {key: data.pop(key) for key in ("transcript", "words", "filler_events", "pause_events")}
    return {"speech": speech, **{key: data[key] for key in (
        "audio_features", "duration_sec", "scores", "webcam", "explanations", "adaptive", "flags", "simulated")}}


def codes(report):
    return {issue.code for issue in report.issues}


def test_utf16_sample_is_retained_and_questionable_values_are_reported():
    assert SAMPLE.read_bytes().startswith(b"\xff\xfe")
    raw = load_audio_json(SAMPLE)
    original = copy.deepcopy(raw)
    report = inspect_audio_output(raw, fixture=True)
    assert raw == original
    assert report.source.speech.transcript == raw["speech"]["transcript"]
    assert report.source.audio_features.repetition_rate == 0
    assert report.source.speech.words[5].start == report.source.speech.words[5].end == 4.14
    assert report.response is None
    assert {"invalid_interval", "short_pause", "pause_word_overlap", "contextual_filler",
            "repetition_inconsistent", "duration_unavailable", "low_pitch_review", "unclassified_time", "fixture_only"} <= codes(report)
    assert sum(issue.code == "invalid_interval" for issue in report.issues) == 3
    assert sum(issue.code == "pause_word_overlap" for issue in report.issues) == 5
    assert set(report.unavailable) == {"duration_sec", "scores", "webcam", "explanations", "adaptive"}


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-8", "utf-8-sig"])
def test_json_encodings(tmp_path, encoding):
    path = tmp_path / "fixture.json"
    path.write_bytes(json.dumps({"speech": {"transcript": "Résumé नमस्ते"}}, ensure_ascii=False).encode(encoding))
    assert load_audio_json(path)["speech"]["transcript"] == "Résumé नमस्ते"


def test_complete_fixture_maps_into_unchanged_contract():
    raw = complete_fixture()
    report = inspect_audio_output(raw, request=ScoreRequest(answer_id="fixture-answer"), fixture=True)
    assert report.response is not None, report.issues
    response = report.response
    assert isinstance(response, ScoreResponse)
    assert response.answer_id == "fixture-answer"
    assert response.transcript == raw["speech"]["transcript"]
    assert response.words[0].model_dump() == raw["speech"]["words"][0]
    assert response.audio_features.model_dump() == raw["audio_features"]
    assert response.simulated is True
    assert "fixture_only" in response.flags
    assert response.model_dump().keys() == score_answer(ScoreRequest()).model_dump().keys()


@pytest.mark.parametrize("field,value", [("speech_ratio", 1.1), ("pause_ratio", -0.1), ("energy_std", 2),
    ("jitter", 2), ("shimmer", -1), ("repetition_rate", 1.1), ("wpm", -1), ("pitch_mean", float("inf")),
    ("filler_rate", float("nan")), ("wpm", "fast")])
def test_invalid_feature_fields_are_not_coerced_or_clamped(field, value):
    raw = complete_fixture()
    raw["audio_features"][field] = value
    report = inspect_audio_output(raw, fixture=True)
    assert report.response is None
    assert "invalid_field" in codes(report)


@pytest.mark.parametrize("mutation,expected", [
    (lambda x: x["speech"]["words"][0].update(end=0.1), "invalid_interval"),
    (lambda x: x["speech"]["words"][1].update(start=0.3), "timeline_order"),
    (lambda x: x["speech"]["words"][-1].update(end=40.0), "out_of_bounds"),
    (lambda x: x["speech"]["pause_events"][0].update(start=6.0), "pause_word_overlap"),
    (lambda x: x["speech"]["filler_events"][0].update(start=10.7), "filler_alignment"),
    (lambda x: x["speech"].update(transcript="Different words"), "transcript_word_mismatch"),
    (lambda x: x["audio_features"].update(speech_ratio=0.9, pause_ratio=0.9), "ratio_sum"),
    (lambda x: x["speech"].update(unknown=[]), "invalid_field"),
])
def test_timeline_and_schema_inconsistencies(mutation, expected):
    raw = complete_fixture()
    mutation(raw)
    report = inspect_audio_output(raw, request=ScoreRequest(), fixture=True)
    assert report.response is None
    assert expected in codes(report)


def test_contextual_fillers_and_repetition_are_not_silently_removed():
    raw = load_audio_json(SAMPLE)
    report = inspect_audio_output(raw, duration_sec=63.0, fixture=True)
    assert report.source.speech.filler_events[0].word == "actually"
    assert "I am I am" in report.source.speech.transcript
    assert {"contextual_filler", "repetition_inconsistent", "wpm_definition_review"} <= codes(report)


def test_camera_consent_mismatch_blocks_fixture_mapping():
    report = inspect_audio_output(complete_fixture(), request=ScoreRequest(webcam_enabled=True), fixture=True)
    assert report.response is None
    assert "camera_consent_mismatch" in codes(report)


def test_real_output_preserves_real_provenance_and_unavailable_scores():
    raw = complete_fixture()
    raw["simulated"] = False
    raw["scores"]["structure"] = None
    report = inspect_audio_output(raw, request=ScoreRequest())
    assert report.response is not None, report.issues
    assert report.response.simulated is False
    assert report.response.scores.structure is None
    assert report.response.relevance_basis == "topic_match"


@pytest.mark.parametrize("provenance", [None, True])
def test_real_output_requires_explicit_false_provenance(provenance):
    raw = complete_fixture()
    raw["simulated"] = provenance
    report = inspect_audio_output(raw, request=ScoreRequest())
    assert report.response is None
    assert "real_provenance_required" in codes(report)


def test_absent_ml_module_returns_503_and_audio_is_deleted(monkeypatch, tmp_path):
    import audio
    original = audio.tempfile.TemporaryDirectory
    monkeypatch.setattr(audio.tempfile, "TemporaryDirectory", lambda **kw: original(dir=tmp_path, **kw))
    monkeypatch.setattr(main, "ML_MODE", "real")
    monkeypatch.setattr(ml_service, "ML_PROCESSOR", "speakez_missing_member_a_module:process_audio")
    with TestClient(main.app) as client:
        response = client.post("/api/audio/score", files={"audio": ("answer.wav", wav_bytes(), "audio/wav")}, data={"metadata": "{}"})
        assert response.status_code == 503
        assert "unavailable" in response.json()["detail"]
        assert "transcript" not in response.json()
        assert client.post("/api/score", json={}).status_code == 409
        assert client.get("/health").json()["model_load_time_ms"] is None
    assert list(tmp_path.iterdir()) == []


def test_real_callable_receives_normalized_audio_cpu_int8_and_metadata(monkeypatch):
    seen = []
    module = types.ModuleType("member_a_test_processor")

    def process_audio(audio_path, *, device, compute_type, metadata, assess_answer):
        assert callable(assess_answer)
        with wave.open(audio_path) as source:
            seen.append((Path(audio_path), device, compute_type, metadata,
                         source.getframerate(), source.getnchannels()))
        return {"speech": {"transcript": "My actual words", "words": [{"word": "My", "start": 0.0, "end": 0.2},
                {"word": "actual", "start": 0.2, "end": 0.6}, {"word": "words", "start": 0.6, "end": 1.0}],
                "filler_events": [], "pause_events": []}, "audio_features": complete_fixture()["audio_features"]}

    module.process_audio = process_audio
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(main, "ML_MODE", "real")
    monkeypatch.setattr(ml_service, "ML_PROCESSOR", f"{module.__name__}:process_audio")
    monkeypatch.setattr(ml_service, "DEVICE", "cpu")
    monkeypatch.setattr(ml_service, "COMPUTE_TYPE", "int8")
    with TestClient(main.app) as client:
        response = client.post("/api/audio/score", files={"audio": ("answer.wav", wav_bytes(), "audio/wav")},
                               data={"metadata": json.dumps({"answer_id": "actual-audio"})})
    assert response.status_code == 503
    assert response.json()["detail"]["unavailable"] == ["scores", "webcam", "explanations", "adaptive"]
    assert any(issue["code"] == "real_provenance_required" for issue in response.json()["detail"]["issues"])
    path, device, compute, metadata, rate, channels = seen[0]
    assert (device, compute, rate, channels) == ("cpu", "int8", 16000, 1)
    assert metadata["answer_id"] == "actual-audio"
    assert not path.exists()


def test_real_configuration_is_accepted_without_loading_models(monkeypatch):
    import config
    with monkeypatch.context() as environment:
        environment.setenv("ML_MODE", "real")
        environment.setenv("DEVICE", "cpu")
        environment.setenv("COMPUTE_TYPE", "int8")
        importlib.reload(config)
        assert (config.ML_MODE, config.DEVICE, config.COMPUTE_TYPE) == ("real", "cpu", "int8")
    importlib.reload(config)


def test_real_processor_failure_returns_503_and_removes_audio(monkeypatch):
    paths = []
    module = types.ModuleType("member_a_failure_test")

    def fail(audio_path, **kwargs):
        paths.append(Path(audio_path))
        raise RuntimeError("Test inference failure")

    module.process_audio = fail
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(main, "ML_MODE", "real")
    monkeypatch.setattr(ml_service, "ML_PROCESSOR", f"{module.__name__}:process_audio")
    with TestClient(main.app) as client:
        response = client.post("/api/audio/score", files={"audio": ("answer.wav", wav_bytes(), "audio/wav")}, data={"metadata": "{}"})
    assert response.status_code == 503
    assert "no mock result was substituted" in response.json()["detail"]
    assert paths and not paths[0].exists()


@pytest.mark.parametrize("online", [False, True])
def test_content_callback_hands_rubric_to_processor_once_and_reuses_feedback(monkeypatch, online):
    import interview
    from content_feedback import Structure
    from relevance_rubric import RubricResult
    from test_interview import rubric_output
    calls, paths, rubric_inputs = [], [], []
    def assess(task, data, schema):
        calls.append(data)
        return Structure.model_validate({key: value for key, value in rubric_output().items() if not key.startswith("relevance_")}) if online else None
    monkeypatch.setattr(interview, "call_json", assess)
    monkeypatch.setattr(interview, "assess_relevance", lambda question, answer: RubricResult(score=84, reason="Direct example.") if online else None)
    module = types.ModuleType(f"member_a_content_test_{online}")
    def process_audio(audio_path, *, device, compute_type, metadata, assess_answer):
        paths.append(Path(audio_path))
        transcript = "I built a dashboard"
        assessment = assess_answer(transcript)
        assert assess_answer(transcript) == assessment  # Repeated access reuses the content assessment.
        # This is the exact bridge Member A must implement around relevance_score.
        def relevance_score(question, answer, rubric_score=None):
            rubric_inputs.append((question, answer, rubric_score))
            return {"test_score": 72 if rubric_score is None else rubric_score}
        matched = relevance_score(metadata["question_text"], transcript, rubric_score=assessment["relevance_rubric_score"])
        raw = complete_fixture()
        raw.update(duration_sec=1.25, simulated=False,
                   speech={"transcript": transcript, "words": [
                       {"word": "I", "start": 0., "end": .2}, {"word": "built", "start": .2, "end": .4},
                       {"word": "a", "start": .4, "end": .5}, {"word": "dashboard", "start": .5, "end": 1.}],
                       "filler_events": [], "pause_events": []},
                   explanations=[], relevance_basis="rubric" if online else "topic_match")
        raw["scores"].update(relevance=matched["test_score"], structure=assessment["score"])
        return raw
    module.process_audio = process_audio
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(main, "ML_MODE", "real")
    monkeypatch.setattr(ml_service, "ML_PROCESSOR", f"{module.__name__}:process_audio")
    with TestClient(main.app) as client:
        response = client.post("/api/audio/score", files={"audio": ("answer.wav", wav_bytes(), "audio/wav")},
                               data={"metadata": json.dumps({"question_text": "Describe a project."})})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["simulated"] is False
    assert result["relevance_basis"] == ("rubric" if online else "topic_match")
    assert result["content_feedback"]["relevance_rubric_score"] == (84 if online else None)
    assert rubric_inputs == [("Describe a project.", "I built a dashboard", 84 if online else None)]
    assert len(calls) == 1
    assert not paths[0].exists()


def test_rubric_label_cannot_be_claimed_without_validated_feedback():
    raw = complete_fixture()
    raw.update(simulated=False, relevance_basis="rubric")
    report = inspect_audio_output(raw, request=ScoreRequest())
    assert report.response is None
    assert "contract_violation" in codes(report)


@pytest.mark.parametrize("field,value", [("head_pose_var", float("inf")), ("unknown_camera_field", 1.0)])
def test_bad_nested_camera_fields_are_reported(field, value):
    raw = complete_fixture()
    raw["webcam"][field] = value
    report = inspect_audio_output(raw, fixture=True)
    assert report.response is None
    assert "invalid_field" in codes(report)


def test_multiword_filler_span_aligns_without_changing_source():
    raw = complete_fixture()
    raw["speech"]["filler_events"] = [{"word": "Hi I'm", "start": .2, "end": .72}]
    report = inspect_audio_output(raw, fixture=True)
    assert "filler_alignment" not in codes(report)
    assert report.source.speech.filler_events[0].word == "Hi I'm"
