"""Real-mode adapter for SpeakEZ's frozen backend contract.

This module intentionally returns only AudioPipelineOutput fields.  Inference
models are warmed once at import; unavailable optional resources are reported
to stderr and surface as clear failures when their feature is requested.
"""

from __future__ import annotations

import sys
import time
import json
import re
from pathlib import Path
from typing import Callable, Any

_load_started = time.perf_counter()
_model_load_errors: list[str] = []

from ml import config as _config
from ml.features import audio_pipeline as _audio
from ml.features.audio_pipeline import extract
from ml.features.relevance import relevance_score
from ml.features.resume_match import match
from ml.features.scoring import score_fluency_prosody, load_scoring_models
from ml.models.delivery import explain_delivery, load_delivery_model, score_delivery
from ml.models.adaptive import next_drill as _next_drill
from ml.features.text_similarity import _get_model
from ml.features.resume_match import _load_matcher

_RELEVANCE_CONFIG = json.loads(
    (Path(__file__).resolve().parent / "config" / "relevance_weights.json").read_text(encoding="utf-8")
)["relevance"]
_TOPIC_MATCH_THRESHOLD = float(_RELEVANCE_CONFIG["topic_match_similarity_threshold"])
_DELIVERY_MODEL = load_delivery_model()


def _warm_audio_models() -> None:
    """Initialize Whisper and Silero once, sharing the audio module caches."""
    try:
        # Keep torch ahead of faster-whisper, which depends on ctranslate2.
        import torch
        from faster_whisper import WhisperModel

        selected_device = _config.DEVICE
        selected_compute = _config.COMPUTE_TYPE
        if selected_device == "cuda" and not torch.cuda.is_available():
            selected_device, selected_compute = "cpu", "int8"
        try:
            _audio._WHISPER = WhisperModel(
                "small", device=selected_device, compute_type=selected_compute,
                num_workers=1,
            )
            _audio._WHISPER_DEVICE = selected_device
            _audio._WHISPER_COMPUTE_TYPE = selected_compute
        except Exception as exc:
            if selected_device != "cuda":
                raise
            print(f"Whisper CUDA load failed; retrying CPU int8 ({type(exc).__name__}).", file=sys.stderr)
            _audio._WHISPER = WhisperModel("small", device="cpu", compute_type="int8", num_workers=1)
            _audio._WHISPER_DEVICE = "cpu"
            _audio._WHISPER_COMPUTE_TYPE = "int8"
        from silero_vad import load_silero_vad

        _audio._VAD_MODEL = load_silero_vad()
    except Exception as exc:  # retain importability for diagnostics and offline tools
        _model_load_errors.append(f"audio models: {type(exc).__name__}: {exc}")


def _warm_scoring_models() -> None:
    try:
        load_scoring_models()
    except Exception as exc:
        _model_load_errors.append(f"fluency/prosody models: {type(exc).__name__}: {exc}")
    try:
        _get_model()
        _load_matcher()
    except Exception as exc:
        _model_load_errors.append(f"text/resume models: {type(exc).__name__}: {exc}")


_warm_audio_models()
_warm_scoring_models()
_load_elapsed = time.perf_counter() - _load_started
print(f"SpeakEZ ML model load time: {_load_elapsed:.2f} sec", file=sys.stderr)
for _load_error in _model_load_errors:
    print(f"SpeakEZ model not loaded: {_load_error}", file=sys.stderr)


def match_resume_jd(resume_text: str, jd_text: str) -> dict[str, Any]:
    """Expose the CPU resume/JD matcher separately from audio scoring."""
    return match(resume_text, jd_text)


def next_drill(user_state: dict, mode: str) -> dict[str, Any]:
    """Expose the adaptive selector at B's configured ``ml.api:next_drill`` path."""
    return _next_drill(user_state, mode)


def _clamp_score(value: Any) -> float | None:
    if value is None:
        return None
    return round(min(100.0, max(0.0, float(value))), 2)


def _normalize_explanation_impacts(
    explanations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Convert signed score-point impacts to shares while preserving their text/sign."""
    total = sum(abs(float(item["impact"])) for item in explanations)
    normalized = []
    for item in explanations:
        points = abs(float(item["impact"]))
        normalized.append({
            **item,
            "impact": round(points / total, 3) if total > 0 else 0.0,
        })
    return normalized


def _say_show_mismatch(
    relevance_score_value: float | None,
    delivery_score: float | None,
    webcam_enabled: bool,
    eye_contact_score: float | None,
) -> bool:
    """Flag a strong rubric relevance score paired with weak delivery or gaze."""
    if relevance_score_value is None or relevance_score_value < 70.0:
        return False
    weak_delivery = delivery_score is not None and delivery_score < 50.0
    weak_gaze = webcam_enabled and eye_contact_score is not None and eye_contact_score < 40.0
    return weak_delivery or weak_gaze


def process_audio(
    audio_path: str,
    *,
    device: str,
    compute_type: str,
    metadata: dict,
    assess_answer: Callable[[str], dict],
) -> dict:
    """Run real audio inference and return the backend's frozen output shape."""
    if not isinstance(metadata, dict):
        raise TypeError("metadata must be the ScoreRequest dictionary")
    if _audio._WHISPER is not None and device != _audio._WHISPER_DEVICE:
        raise ValueError(
            f"Backend requested device={device}, but import-time Whisper is on "
            f"{_audio._WHISPER_DEVICE}; align backend DEVICE with ml.config and restart."
        )
    if _audio._WHISPER is not None and compute_type != _audio._WHISPER_COMPUTE_TYPE:
        raise ValueError(
            f"Backend requested compute_type={compute_type}, but import-time Whisper "
            f"uses {_audio._WHISPER_COMPUTE_TYPE}; align backend COMPUTE_TYPE with ml.config and restart."
        )
    question = str(metadata.get("question_text") or "")
    call_started = time.perf_counter()
    stage_timings: dict[str, float] = {}
    audio_context: dict[str, Any] = {}
    extracted = extract(
        audio_path, question_text=question or None,
        context=audio_context, stage_timings=stage_timings,
    )
    speech = extracted["speech"]
    features = dict(extracted["audio_features"])

    # The frozen backend contract requires all pause events to exceed 0.7 s
    # and timed-word tokens to match the returned transcript exactly.
    speech["pause_events"] = [
        event for event in speech["pause_events"]
        if float(event["end"]) - float(event["start"]) > 0.7 + 1e-8
    ]
    if speech["pause_events"]:
        features["avg_pause_sec"] = sum(
            float(event["end"]) - float(event["start"])
            for event in speech["pause_events"]
        ) / len(speech["pause_events"])
    else:
        features["avg_pause_sec"] = 0.0
    transcript_tokens = re.findall(r"[\w']+", speech["transcript"].lower())
    timed_tokens = re.findall(
        r"[\w']+", " ".join(word["word"] for word in speech["words"]).lower()
    )
    if transcript_tokens != timed_tokens:
        speech["transcript"] = " ".join(word["word"] for word in speech["words"])

    # Use one transcript and one word alignment for both trained scoring paths.
    features["transcript_words"] = speech["words"]
    scored = score_fluency_prosody(
        audio_path, features, use_embeddings=True, benchmark_cpu=False, device=device,
        cached_audio=audio_context["audio"],
        cached_vad_segments=audio_context["vad_segments"],
        stage_timings=stage_timings,
    )
    features.update(scored.get("aggregate_features", {}))
    # The model was trained with repetitions/minute. The frozen response defines
    # this value as a 0..1 repeated-token fraction, so normalize at the boundary.
    words = speech["words"]
    repeated = _audio._count_repetitions(words)
    features["repetition_rate"] = min(1.0, repeated / max(1, len(words)))
    # Re-run lexical detections from final timed words to keep event lists aligned.
    speech["filler_events"] = _audio._find_fillers(words)

    feedback = assess_answer(speech["transcript"]) if speech["transcript"].strip() else {}
    if feedback is None:
        feedback = {}
    if not isinstance(feedback, dict):
        raise TypeError("assess_answer must return a dictionary")
    rubric_score = feedback.get("relevance_rubric_score")
    relevance_started = time.perf_counter()
    relevance_result = (
        relevance_score(question, speech["transcript"], rubric_score=rubric_score)
        if question and speech["transcript"].strip() and not metadata.get("skip_relevance", False)
        else None
    )
    stage_timings["relevance_sec"] = time.perf_counter() - relevance_started
    topic_match_flag = None
    if relevance_result is not None:
        if relevance_result["score_type"] == "topic_match":
            topic_match_flag = (
                "on_topic" if relevance_result["semantic_similarity"] >= _TOPIC_MATCH_THRESHOLD
                else "off_topic"
            )
        print(
            "ML_RELEVANCE_DIAGNOSTIC " + json.dumps({
                "question": question,
                "raw_similarity": relevance_result["semantic_similarity"],
                "final_relevance": relevance_result["relevance_score"],
                "score_type": relevance_result["score_type"],
                "topic_match_flag": topic_match_flag,
            }, ensure_ascii=False),
            file=sys.stderr,
        )
    webcam_enabled = bool(metadata.get("webcam_enabled", False))
    camera = metadata.get("webcam_metrics")
    flags: list[str] = []
    if device != scored.get("embedding_device"):
        flags.append(f"requested_device_{device}_embedding_device_{scored.get('embedding_device')}")

    if webcam_enabled:
        if not isinstance(camera, dict) or not all(
            camera.get(key) is not None
            for key in ("gaze_ratio", "head_pose_var", "posture_score", "away_events", "slouch_events")
        ):
            raise ValueError("Camera is enabled but complete browser webcam aggregates were not supplied")
        webcam = {key: camera[key] for key in (
            "enabled", "gaze_ratio", "head_pose_var", "posture_score", "away_events", "slouch_events"
        )}
        webcam["enabled"] = True
        eye_contact = 100.0 * float(webcam["gaze_ratio"])
        posture = 100.0 * float(webcam["posture_score"])
        flags.append("webcam_browser_estimates")
    else:
        webcam = {"enabled": False, "gaze_ratio": None, "head_pose_var": None,
                  "posture_score": None, "away_events": None, "slouch_events": None}
        eye_contact = posture = None

    fluency = _clamp_score(scored.get("fluency"))
    prosody = _clamp_score(scored.get("prosody"))
    filler_rate = max(0.0, float(features.get("filler_rate") or 0.0))
    repetition_fraction = float(features["repetition_rate"])
    disfluency = _clamp_score(100.0 / (1.0 + 0.12 * filler_rate + 4.0 * repetition_fraction))
    structure = _clamp_score(feedback.get("score"))
    fusion_features = {
        **features,
        "fluency_score": fluency,
        "prosody_score": prosody,
    }
    delivery, delivery_metadata = score_delivery(
        _DELIVERY_MODEL,
        fusion_features,
        webcam_enabled=webcam_enabled,
        gaze_ratio=float(webcam["gaze_ratio"]) if webcam_enabled else None,
        posture_score=float(webcam["posture_score"]) if webcam_enabled else None,
    )
    if delivery is None:
        available_scores = [value for value in (fluency, prosody) if value is not None]
        delivery = sum(available_scores) / len(available_scores) if available_scores else None
        flags.append("fusion_model_unavailable_fallback_mean")
    delivery = _clamp_score(delivery)
    if structure is None:
        flags.append("unavailable_structure")
    else:
        flags.append("structure_from_assessment_callback")
    if delivery is None:
        flags.append("unavailable_delivery_overall")
    if relevance_result is None:
        flags.append(
            "relevance_skipped_no_rubric_callback"
            if metadata.get("skip_relevance", False)
            else "unavailable_relevance_empty_transcript"
        )
    elif relevance_result["score_type"] == "topic_match":
        flags.append(f"relevance_topic_match_{topic_match_flag}")
    explanations = explain_delivery(
        _DELIVERY_MODEL,
        fusion_features,
        filler_events=speech["filler_events"],
        webcam_enabled=webcam_enabled,
    )
    explanations = _normalize_explanation_impacts(explanations)
    if explanations:
        flags.append("delivery_explanations_from_simple_model")
    else:
        flags.append("explanations_unavailable_model_attribution")
    if delivery_metadata.get("camera_weight_source") == "fixed_rule_config_not_learned":
        flags.append("camera_fusion_fixed_rule_not_learned")
    rubric_relevance_score = (
        relevance_result["relevance_score"]
        if relevance_result is not None and relevance_result["score_type"] == "relevance"
        else None
    )
    if _say_show_mismatch(rubric_relevance_score, delivery, webcam_enabled, eye_contact):
        flags.append("say_vs_show_mismatch")
    flags.extend([
        "adaptive_fallback", "vocal_assertiveness_unavailable", "vocal_energy_unavailable",
    ])
    flags.append("disfluency_heuristic")

    scores = {
        "fluency": fluency,
        "prosody": prosody,
        "disfluency": disfluency,
        "relevance": (
            relevance_result["relevance_score"]
            if relevance_result is not None and relevance_result["score_type"] == "relevance"
            else None
        ),
        "structure": structure,
        "delivery_overall": delivery,
        "eye_contact": _clamp_score(eye_contact),
        "posture": _clamp_score(posture),
        "vocal_assertiveness": None,
        "vocal_energy": None,
    }
    if scores["relevance"] is None:
        flags.append("relevance_needs_rubric")
    ratings = {
        key: value for key, value in scores.items()
        if value is not None and not (key == "relevance" and topic_match_flag is not None)
    }
    if ratings:
        next_skill = min(ratings, key=ratings.get)
    else:
        next_skill = str(metadata.get("target_skill") or "fluency")
    difficulty = max(1, min(5, int(metadata.get("difficulty", 2))))

    # Resume matching has a separate callable because the frozen audio request
    # carries no resume/JD fields or place to return that result.
    if metadata.get("resume_text") and metadata.get("jd_text"):
        match_resume_jd(str(metadata["resume_text"]), str(metadata["jd_text"]))
        flags.append("resume_match_computed_separately")

    nullable_features = ("pitch_mean", "pitch_std", "jitter", "shimmer")
    for feature_name in nullable_features:
        if features.get(feature_name) is None:
            features[feature_name] = 0.0
            flags.append(f"{feature_name}_unavailable_placeholder_zero")

    result = {
        "speech": speech,
        "audio_features": {name: features[name] for name in (
            "wpm", "speech_ratio", "pause_ratio", "avg_pause_sec", "pitch_mean",
            "pitch_std", "energy_std", "jitter", "shimmer", "filler_rate", "repetition_rate",
        )},
        "duration_sec": None,
        "scores": scores,
        "webcam": webcam,
        "explanations": explanations,
        "adaptive": {
            "skill_ratings": ratings,
            "next_skill": next_skill,
            "next_difficulty": difficulty,
            "next_question_type": "general_practice (local fallback; no learned adaptation)",
        },
        "flags": flags,
        "simulated": False,
        "relevance_basis": "rubric" if relevance_result and relevance_result["score_type"] == "relevance" else "topic_match",
    }
    stage_timings["process_audio_total_sec"] = time.perf_counter() - call_started
    print("ML_STAGE_TIMINGS " + json.dumps(stage_timings, sort_keys=True), file=sys.stderr)
    return result


def _warm_up_models() -> float:
    """Run a short silent waveform through each loaded inference resource once."""
    import numpy as np
    import pandas as pd
    import torch
    from ml.features.scoring import _embed_batch, HAND_FEATURES, _estimators
    from ml.features.text_similarity import cosine_similarity
    from ml.features.resume_match import _load_matcher

    started = time.perf_counter()
    silence = np.zeros(16_000, dtype=np.float32)
    if _audio._WHISPER is not None:
        segments, _ = _audio._WHISPER.transcribe(
            silence, language="en", beam_size=1, temperature=0.0,
            condition_on_previous_text=False,
        )
        list(segments)
    _audio._vad_segments(silence)
    acoustic = _audio._acoustic_features(silence)
    extractor, hubert, regressors = load_scoring_models()
    embedding_device = "cuda" if torch.cuda.is_available() else "cpu"
    embedding, _ = _embed_batch([silence], extractor, hubert, embedding_device)
    warm_features = {
        "wpm": 0.0, "speech_ratio": 0.0, "pause_ratio": 0.0,
        "avg_pause_sec": 0.0, "pitch_mean": acoustic["pitch_mean"] or 0.0,
        "pitch_std": acoustic["pitch_std"] or 0.0,
        "energy_std": acoustic["energy_std"] or 0.0,
        "jitter": acoustic["jitter"] or 0.0, "shimmer": acoustic["shimmer"] or 0.0,
        "filler_rate": 0.0, "repetition_rate": 0.0,
    }
    warm_features.update({f"hubert_{index:03d}": float(value)
                          for index, value in enumerate(embedding[0])})
    warm_frame = pd.DataFrame([warm_features])
    for estimator in regressors.values():
        estimator.predict(warm_frame)
    cosine_similarity("warmup question", "warmup answer")
    _load_matcher()
    return time.perf_counter() - started


try:
    _warm_elapsed = _warm_up_models()
    print(f"SpeakEZ silent-model warm-up time: {_warm_elapsed:.2f} sec", file=sys.stderr)
except Exception as _warm_error:
    _model_load_errors.append(f"silent model warm-up: {type(_warm_error).__name__}: {_warm_error}")
    print(f"SpeakEZ silent-model warm-up failed: {_warm_error}", file=sys.stderr)


__all__ = ["process_audio", "match_resume_jd", "next_drill"]
