"""Typed audio handoff inspection. Never repairs upstream values or invents scores."""

import json
import math
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from schemas import Adaptive, AudioFeatures, Explanation, ScoreRequest, ScoreResponse, Scores, Webcam
from content_feedback import ContentFeedback


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class PipelineEvent(StrictModel):
    # Zero/reversed intervals are retained for a complete diagnostic report.
    start: float = Field(ge=0)
    end: float = Field(ge=0)


class PipelineWord(PipelineEvent):
    word: str = Field(min_length=1)


class PipelineSpeech(StrictModel):
    transcript: str
    words: list[PipelineWord]
    filler_events: list[PipelineWord]
    pause_events: list[PipelineEvent]


class PipelineFeatures(AudioFeatures):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    repetition_rate: float = Field(ge=0, le=1)


class PipelineScores(Scores):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class PipelineWebcam(Webcam):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class PipelineExplanation(Explanation):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class PipelineAdaptive(Adaptive):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class AudioPipelineOutput(StrictModel):
    speech: PipelineSpeech
    audio_features: PipelineFeatures
    duration_sec: float | None = Field(default=None, gt=0)
    scores: PipelineScores | None = None
    webcam: PipelineWebcam | None = None
    explanations: list[PipelineExplanation] | None = None
    adaptive: PipelineAdaptive | None = None
    flags: list[str] = Field(default_factory=list)
    simulated: bool | None = None
    relevance_basis: Literal["topic_match", "rubric"] = "topic_match"
    content_feedback: ContentFeedback | None = None


class Issue(StrictModel):
    code: str
    severity: Literal["error", "warning"]
    path: str
    message: str


class AdapterReport(BaseModel):
    source: AudioPipelineOutput | None = None
    issues: list[Issue] = Field(default_factory=list)
    unavailable: list[str] = Field(default_factory=list)
    response: ScoreResponse | None = None


def load_audio_json(path: Path) -> dict:
    """Read fixtures as data only, accepting BOM/no-BOM UTF-16 LE and UTF-8."""
    data = path.read_bytes()
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-16-le" if b"\x00" in data[:100] else "utf-8-sig"
    result = json.loads(data.decode(encoding))
    if not isinstance(result, dict):
        raise ValueError("Audio output must be a JSON object.")
    return result


def inspect_audio_output(raw: dict, *, duration_sec: float | None = None,
                         request: ScoreRequest | None = None, fixture: bool = False) -> AdapterReport:
    report = AdapterReport()

    def add(code, path, message, severity="error"):
        report.issues.append(Issue(code=code, path=path, message=message, severity=severity))

    try:
        source = AudioPipelineOutput.model_validate(raw)
    except ValidationError as error:
        for issue in error.errors(include_input=False, include_url=False):
            add("invalid_field", ".".join(map(str, issue["loc"])), issue["msg"])
        return report
    report.source = source
    duration = duration_sec if duration_sec is not None else source.duration_sec
    if duration is None:
        report.unavailable.append("duration_sec")
        add("duration_unavailable", "duration_sec", "Recording duration is absent; event bounds cannot be verified.")
    elif not math.isfinite(duration) or duration <= 0:
        add("invalid_duration", "duration_sec", "Duration must be finite and positive.")
    elif source.duration_sec is not None and abs(source.duration_sec - duration) > 0.1:
        add("duration_mismatch", "duration_sec", "Provider duration differs from the decoded recording duration.")

    speech = source.speech
    for group in ("words", "filler_events", "pause_events"):
        events = getattr(speech, group)
        for index, event in enumerate(events):
            path = f"speech.{group}.{index}"
            if event.end <= event.start:
                add("invalid_interval", path, f"End {event.end:g} must be after start {event.start:g}.")
            if index and event.start < events[index - 1].end - 1e-8:
                add("timeline_order", path, "Events must be ordered and non-overlapping within each list.")
            if duration is not None and event.end > duration + 1e-8:
                add("out_of_bounds", path, "Event exceeds the decoded recording duration.")
            if group == "pause_events":
                if event.end - event.start <= 0.7 + 1e-8:
                    add("short_pause", path, "Frozen contract requires pauses strictly longer than 0.7 seconds.")
                overlapping = [i for i, word in enumerate(speech.words)
                               if min(event.end, word.end) - max(event.start, word.start) > 1e-8]
                if overlapping:
                    add("pause_word_overlap", path, f"Pause overlaps word indices {overlapping}.")
    for index, filler in enumerate(speech.filler_events):
        phrase = re.findall(r"[\w']+", filler.word.lower())
        aligned = any(word == filler for word in speech.words)
        if not aligned:
            for first in range(len(speech.words)):
                for last in range(first, min(len(speech.words), first + 6)):
                    span = speech.words[first:last + 1]
                    if (abs(span[0].start - filler.start) < 1e-6 and abs(span[-1].end - filler.end) < 1e-6
                        and re.findall(r"[\w']+", " ".join(word.word for word in span).lower()) == phrase):
                        aligned = True
        if not aligned:
            add("filler_alignment", f"speech.filler_events.{index}", "Filler must match a word and its timestamps exactly.")
        token = filler.word.lower().strip(".,!?:;")
        if token in {"actually", "like", "well", "so", "you know", "basically", "literally"}:
            add("contextual_filler", f"speech.filler_events.{index}",
                f"'{token}' can carry meaning; review audio/context before calling it a filler.", "warning")

    tokens = re.findall(r"[\w']+", speech.transcript.lower())
    word_tokens = re.findall(r"[\w']+", " ".join(word.word for word in speech.words).lower())
    if tokens != word_tokens:
        add("transcript_word_mismatch", "speech.words", "Word tokens do not match the transcript.")
    repeated = any(tokens[i:i + width] == tokens[i + width:i + 2 * width]
                   for width in (1, 2, 3) for i in range(len(tokens) - 2 * width + 1))
    features = source.audio_features
    if repeated and features.repetition_rate == 0:
        add("repetition_inconsistent", "audio_features.repetition_rate",
            "Adjacent repeated phrase exists with rate 0; confirm the content-word definition and preprocessing.", "warning")
    if features.speech_ratio + features.pause_ratio > 1 + 1e-6:
        add("ratio_sum", "audio_features", "Speech and pause ratios exceed 1 together.")
    elif features.speech_ratio + features.pause_ratio < 0.99:
        add("unclassified_time", "audio_features", "Speech and pause ratios leave time unclassified; confirm VAD definitions.", "warning")
    if speech.pause_events:
        average = sum(event.end - event.start for event in speech.pause_events) / len(speech.pause_events)
        if abs(average - features.avg_pause_sec) > 0.05:
            add("pause_average_mismatch", "audio_features.avg_pause_sec", "Reported average differs from the supplied pause events.", "warning")
    if 0 < features.pitch_mean < 60:
        add("low_pitch_review", "audio_features.pitch_mean", "Pitch below 60 Hz needs units/voicing review; value was retained.", "warning")
    if duration is not None and math.isfinite(duration) and duration > 0:
        if abs(features.filler_rate - len(speech.filler_events) * 60 / duration) > 0.1:
            add("filler_rate_mismatch", "audio_features.filler_rate", "Rate differs from event count per decoded minute.", "warning")
        if abs(features.wpm - len(speech.words) * 60 / duration) > max(5, features.wpm * 0.1):
            add("wpm_definition_review", "audio_features.wpm", "WPM differs from timestamped word count per decoded minute; confirm denominator.", "warning")

    for field in ("scores", "webcam", "explanations", "adaptive"):
        if getattr(source, field) is None:
            report.unavailable.append(field)
            add("unavailable_field", field, "Not supplied; no substitute value was generated.")
    if fixture:
        add("fixture_only", "simulated", "Loaded JSON is sample data, not executable inference.", "warning")
    elif source.simulated is not False:
        add("real_provenance_required", "simulated", "Real processing must explicitly return simulated=false; missing or simulated provenance is rejected.")

    if request is not None and not any(issue.severity == "error" for issue in report.issues):
        payload = request.model_dump(exclude={"webcam_enabled", "webcam_metrics", "retry_of"})
        payload.update(speech.model_dump(), duration_sec=duration, audio_features=features.model_dump(),
                       scores=source.scores.model_dump(), webcam=source.webcam.model_dump(),
                       explanations=[item.model_dump() for item in source.explanations],
                       adaptive=source.adaptive.model_dump(), flags=source.flags + [item.code for item in report.issues],
                       simulated=True if fixture else False, relevance_basis=source.relevance_basis,
                       content_feedback=source.content_feedback)
        try:
            report.response = ScoreResponse.model_validate(payload)
            if report.response.webcam.enabled != request.webcam_enabled:
                add("camera_consent_mismatch", "webcam.enabled", "Provider camera mode differs from current-session consent.")
                report.response = None
        except ValidationError as error:
            for issue in error.errors(include_input=False, include_url=False):
                add("contract_violation", ".".join(map(str, issue["loc"])), issue["msg"])
    return report
