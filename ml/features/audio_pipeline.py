"""Speech extraction for the SpeakEZ answer audio contract."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import wave
from pathlib import Path
from typing import Any, TypedDict

SAMPLE_RATE = 16_000
MIN_AUDIO_SEC = 0.25
PAUSE_THRESHOLD_SEC = 0.7
WHISPER_MODEL = "small"
INITIAL_PROMPT = (
    "Um, uh, like, you know, so, actually. Technical terms may include "
    "Power BI, Tableau, Docker, Kubernetes, and version control."
)
_FILLER_WORDS = {"um", "uh", "er", "erm", "like", "basically", "actually"}
_TOKEN_RE = re.compile(r"[^\w']+", flags=re.UNICODE)


class TimedWord(TypedDict):
    word: str
    start: float
    end: float


class TimedPause(TypedDict):
    start: float
    end: float


class SpeechPart(TypedDict):
    transcript: str
    words: list[TimedWord]
    filler_events: list[TimedWord]
    pause_events: list[TimedPause]


class AudioFeatures(TypedDict):
    wpm: float
    speech_ratio: float
    pause_ratio: float
    avg_pause_sec: float
    pitch_mean: float | None
    pitch_std: float | None
    energy_std: float
    jitter: float | None
    shimmer: float | None
    filler_rate: float
    repetition_rate: float


class AudioParts(TypedDict):
    speech: SpeechPart
    audio_features: AudioFeatures


_WHISPER: Any = None
_WHISPER_DEVICE: str | None = None
_WHISPER_COMPUTE_TYPE: str | None = None
_VAD_MODEL: Any = None


def _read_audio(wav_path: str | Path) -> tuple[Any, float]:
    """Read one WAV as mono 16 kHz float audio and reject unusable inputs."""
    path = Path(wav_path)
    if not path.is_file():
        raise FileNotFoundError(f"Audio file does not exist: {path}")
    try:
        with wave.open(str(path), "rb") as source:
            frames, rate = source.getnframes(), source.getframerate()
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"Expected a readable WAV file: {path}") from exc
    if rate <= 0 or frames <= 0:
        raise ValueError(f"Audio file is empty: {path}")
    source_duration = frames / rate
    if source_duration < MIN_AUDIO_SEC:
        raise ValueError(
            f"Audio is too short ({source_duration:.3f}s); provide at least "
            f"{MIN_AUDIO_SEC:.2f}s of audio."
        )

    import librosa
    import numpy as np

    audio, _ = librosa.load(path, sr=SAMPLE_RATE, mono=True, dtype=np.float32)
    if audio.size == 0:
        raise ValueError(f"Audio file is empty after decoding: {path}")
    duration = float(audio.size / SAMPLE_RATE)
    if duration < MIN_AUDIO_SEC:
        raise ValueError(
            f"Decoded audio is too short ({duration:.3f}s); provide at least "
            f"{MIN_AUDIO_SEC:.2f}s of audio."
        )
    return audio, duration


def _transcribe(wav_path: Any, question_text: str | None) -> tuple[str, list[TimedWord]]:
    """Transcribe in English, preferring CUDA and falling back to CPU int8."""
    global _WHISPER, _WHISPER_DEVICE, _WHISPER_COMPUTE_TYPE
    import torch
    from faster_whisper import WhisperModel

    if _WHISPER is None:
        import os

        cpu_threads = max(1, min(os.cpu_count() or 1, 4))
        if torch.cuda.is_available():
            try:
                _WHISPER = WhisperModel(
                    WHISPER_MODEL,
                    device="cuda",
                    compute_type="int8_float16",
                    num_workers=1,
                )
                _WHISPER_DEVICE = "cuda"
                _WHISPER_COMPUTE_TYPE = "int8_float16"
            except Exception as exc:
                print(
                    f"CUDA Whisper model loading failed ({exc}); falling back to CPU int8.",
                    file=sys.stderr,
                )
        if _WHISPER is None:
            _WHISPER = WhisperModel(
                WHISPER_MODEL,
                device="cpu",
                compute_type="int8",
                cpu_threads=cpu_threads,
                num_workers=1,
            )
            _WHISPER_DEVICE = "cpu"
            _WHISPER_COMPUTE_TYPE = "int8"
        print(
            f"Using device: {_WHISPER_DEVICE} (compute_type={_WHISPER_COMPUTE_TYPE})",
            file=sys.stderr,
        )

    prompt = INITIAL_PROMPT
    if question_text:
        prompt = f"{INITIAL_PROMPT}. Question: {question_text}"
    # extract() passes its already-decoded 16 kHz waveform so Whisper does not
    # open and decode the WAV a second time.
    audio_input = str(wav_path) if isinstance(wav_path, (str, Path)) else wav_path
    segments, _info = _WHISPER.transcribe(
        audio_input,
        language="en",
        word_timestamps=True,
        initial_prompt=prompt,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 100},
        beam_size=1,
        temperature=0.0,
        condition_on_previous_text=False,
    )
    text_parts: list[str] = []
    words: list[TimedWord] = []
    for segment in segments:
        text_parts.append(segment.text.strip())
        for item in segment.words or []:
            word = str(item.word).strip()
            start, end = float(item.start), float(item.end)
            if word and math.isfinite(start) and math.isfinite(end) and end >= start:
                words.append({"word": word, "start": start, "end": end})
    return " ".join(part for part in text_parts if part), words


def _vad_segments(audio: Any) -> list[tuple[float, float]]:
    """Return Silero speech regions in seconds on CPU."""
    global _VAD_MODEL
    import numpy as np
    import torch
    from silero_vad import get_speech_timestamps, load_silero_vad

    if _VAD_MODEL is None:
        torch.set_num_threads(1)
        _VAD_MODEL = load_silero_vad()
    tensor = torch.from_numpy(np.asarray(audio, dtype=np.float32))
    regions = get_speech_timestamps(
        tensor,
        _VAD_MODEL,
        sampling_rate=SAMPLE_RATE,
        threshold=0.5,
        min_speech_duration_ms=120,
        min_silence_duration_ms=100,
        return_seconds=True,
    )
    return [(float(region["start"]), float(region["end"])) for region in regions]


def _clean_word(word: str) -> str:
    """Normalize a timed transcription token for matching."""
    return _TOKEN_RE.sub("", word.casefold()).strip("_")


def _find_fillers(words: list[TimedWord]) -> list[TimedWord]:
    """Find lexical fillers, including the two-word phrase 'you know'."""
    events: list[TimedWord] = []
    index = 0
    while index < len(words):
        token = _clean_word(words[index]["word"])
        if token == "you" and index + 1 < len(words) and _clean_word(words[index + 1]["word"]) == "know":
            events.append({
                "word": "you know",
                "start": words[index]["start"],
                "end": words[index + 1]["end"],
            })
            index += 2
            continue
        if token in _FILLER_WORDS:
            events.append(dict(words[index]))
        index += 1
    return events


def _count_repetitions(words: list[TimedWord]) -> int:
    """Count consecutive repetitions of greedy one-to-three-word phrases."""
    return _count_repetition_tokens([_clean_word(item["word"]) for item in words])


def _count_repetition_tokens(tokens: list[str]) -> int:
    """Count consecutive repetitions in already normalized text tokens."""
    count = 0
    index = 0
    while index < len(tokens):
        match_size = 0
        repeat_count = 0
        for size in range(min(3, (len(tokens) - index) // 2), 0, -1):
            phrase = tokens[index:index + size]
            if not all(phrase) or phrase != tokens[index + size:index + 2 * size]:
                continue
            repeats = 2
            cursor = index + 2 * size
            while cursor + size <= len(tokens) and tokens[cursor:cursor + size] == phrase:
                repeats += 1
                cursor += size
            match_size, repeat_count = size, repeats
            break
        if match_size:
            count += repeat_count - 1
            index += match_size * repeat_count
        else:
            index += 1
    return count


def _tokens_from_transcript(transcript: str) -> list[str]:
    """Tokenize stored transcript text without inventing timestamps."""
    return [token.casefold() for token in re.findall(r"[\w']+", transcript, flags=re.UNICODE)]


def _count_text_fillers(tokens: list[str]) -> int:
    """Count transcript fillers, including the two-token phrase 'you know'."""
    count = 0
    index = 0
    while index < len(tokens):
        if tokens[index] == "you" and tokens[index:index + 2] == ["you", "know"]:
            count += 1
            index += 2
        elif tokens[index] in _FILLER_WORDS:
            count += 1
            index += 1
        else:
            index += 1
    return count


def _normalize_speech_segments(
    segments: list[tuple[float, float]], duration: float
) -> list[tuple[float, float]]:
    """Clamp, sort, and merge Silero regions to the audio duration."""
    clipped = sorted(
        (max(0.0, start), min(duration, end))
        for start, end in segments
        if math.isfinite(start) and math.isfinite(end) and end > start
    )
    merged: list[tuple[float, float]] = []
    for start, end in clipped:
        if start >= duration or end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _build_pause_events(
    segments: list[tuple[float, float]], words: list[TimedWord], duration: float
) -> list[TimedPause]:
    """Combine long Silero gaps and long timestamp gaps, then merge overlaps."""
    pauses: list[tuple[float, float]] = []
    for (_left_start, left_end), (right_start, _right_end) in zip(segments, segments[1:]):
        if right_start - left_end > PAUSE_THRESHOLD_SEC:
            pauses.append((left_end, right_start))

    ordered_words = sorted(words, key=lambda word: (word["start"], word["end"]))
    for left, right in zip(ordered_words, ordered_words[1:]):
        gap_start = max(0.0, left["end"])
        gap_end = min(duration, right["start"])
        if gap_end - gap_start > PAUSE_THRESHOLD_SEC:
            pauses.append((gap_start, gap_end))

    merged: list[tuple[float, float]] = []
    for start, end in sorted(pauses):
        start, end = max(0.0, start), min(duration, end)
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return [{"start": start, "end": end} for start, end in merged]


def _clip_words_to_speech(
    words: list[TimedWord],
    segments: list[tuple[float, float]],
    pauses: list[TimedPause],
    duration: float,
    min_word_duration: float = 0.02,
) -> list[TimedWord]:
    """Keep each word in one speech region, outside pauses, and at least 20 ms."""
    clipped_words: list[TimedWord] = []
    for word in words:
        raw_start = max(0.0, min(duration, word["start"]))
        raw_end = max(0.0, min(duration, word["end"]))
        if raw_end < raw_start:
            continue

        candidates: list[tuple[float, float, float, float, float]] = []
        for segment_start, segment_end in segments:
            base_start = max(raw_start, segment_start)
            base_end = min(raw_end, segment_end)
            if base_end < base_start:
                continue
            free_spans = [(segment_start, segment_end)]
            for pause in pauses:
                next_spans: list[tuple[float, float]] = []
                for span_start, span_end in free_spans:
                    pause_start, pause_end = pause["start"], pause["end"]
                    if pause_end <= span_start or pause_start >= span_end:
                        next_spans.append((span_start, span_end))
                    else:
                        if pause_start > span_start:
                            next_spans.append((span_start, pause_start))
                        if pause_end < span_end:
                            next_spans.append((pause_end, span_end))
                free_spans = next_spans
            for free_start, free_end in free_spans:
                start, end = max(base_start, free_start), min(base_end, free_end)
                if end >= start:
                    candidates.append((end - start, start, end, free_start, free_end))

        if not candidates:
            continue
        _overlap, start, end, free_start, free_end = max(candidates, key=lambda item: item[0])
        if end - start < min_word_duration:
            target_duration = min_word_duration + 1e-6
            if free_end - free_start < target_duration:
                continue
            # Expand around the observed midpoint within the selected speech span.
            midpoint = (start + end) / 2.0
            start = max(free_start, min(midpoint - target_duration / 2.0,
                                        free_end - target_duration))
            end = start + target_duration

        clipped_words.append({"word": word["word"], "start": start, "end": end})
    return sorted(clipped_words, key=lambda word: (word["start"], word["end"]))


def _acoustic_features(audio: Any) -> dict[str, float | None]:
    """Calculate RMS spread and Praat pitch, local jitter and local shimmer."""
    import librosa
    import numpy as np
    import parselmouth

    samples = np.asarray(audio, dtype=np.float32)
    rms = librosa.feature.rms(
        y=samples,
        frame_length=400,
        hop_length=160,
        center=True,
    )[0]
    energy_std = float(np.std(rms)) if rms.size else 0.0

    sound = parselmouth.Sound(samples, sampling_frequency=SAMPLE_RATE)
    pitch = sound.to_pitch_ac(time_step=0.01, pitch_floor=75.0, pitch_ceiling=500.0)
    frequencies = pitch.selected_array["frequency"]
    voiced = frequencies[frequencies > 0]
    if voiced.size:
        semitones = 69.0 + 12.0 * np.log2(voiced / 440.0)
        pitch_mean: float | None = float(np.mean(semitones))
        pitch_std: float | None = float(np.std(semitones))
    else:
        pitch_mean = pitch_std = None

    jitter: float | None = None
    shimmer: float | None = None
    if voiced.size:
        try:
            point_process = parselmouth.praat.call(
                sound, "To PointProcess (periodic, cc)", 75.0, 500.0
            )
            jitter_value = parselmouth.praat.call(
                point_process, "Get jitter (local)", 0, 0, 0.0001, 0.02, 1.3
            )
            shimmer_value = parselmouth.praat.call(
                [sound, point_process], "Get shimmer (local)", 0, 0,
                0.0001, 0.02, 1.3, 1.6,
            )
            jitter = float(jitter_value) if math.isfinite(float(jitter_value)) else None
            shimmer = float(shimmer_value) if math.isfinite(float(shimmer_value)) else None
        except (parselmouth.PraatError, ValueError, ZeroDivisionError):
            # Very short or irregular voiced regions may not support these measures.
            pass

    return {
        "pitch_mean": pitch_mean,
        "pitch_std": pitch_std,
        "energy_std": energy_std,
        "jitter": jitter,
        "shimmer": shimmer,
    }


def extract(
    wav_path: str | Path,
    question_text: str | None = None,
    *,
    context: dict[str, Any] | None = None,
    stage_timings: dict[str, float] | None = None,
) -> AudioParts:
    """Return the speech and audio_features portions of the answer contract."""
    read_started = time.perf_counter()
    audio, duration = _read_audio(wav_path)
    if stage_timings is not None:
        stage_timings["audio_read_sec"] = time.perf_counter() - read_started
    started = time.perf_counter()
    transcript, words = _transcribe(audio, question_text)
    if stage_timings is not None:
        stage_timings["asr_sec"] = time.perf_counter() - started
    started = time.perf_counter()
    regions = _normalize_speech_segments(_vad_segments(audio), duration)
    if stage_timings is not None:
        stage_timings["vad_sec"] = time.perf_counter() - started
    if context is not None:
        context.update({"audio": audio, "duration_sec": duration, "vad_segments": regions})
    pauses = _build_pause_events(regions, words, duration)
    words = _clip_words_to_speech(words, regions, pauses, duration)
    speech_duration = sum(max(0.0, end - start) for start, end in regions)
    speech_duration = min(speech_duration, duration)
    pause_duration = sum(event["end"] - event["start"] for event in pauses)
    fillers = _find_fillers(words)
    repetitions = _count_repetitions(words)
    started = time.perf_counter()
    acoustic = _acoustic_features(audio)
    if stage_timings is not None:
        stage_timings["acoustic_features_sec"] = time.perf_counter() - started

    speech: SpeechPart = {
        "transcript": transcript,
        "words": words,
        "filler_events": fillers,
        "pause_events": pauses,
    }
    features: AudioFeatures = {
        "wpm": (len(words) / speech_duration * 60.0) if speech_duration > 0 else 0.0,
        "speech_ratio": min(1.0, max(0.0, speech_duration / duration)),
        "pause_ratio": min(1.0, max(0.0, pause_duration / duration)),
        "avg_pause_sec": (pause_duration / len(pauses)) if pauses else 0.0,
        "pitch_mean": acoustic["pitch_mean"],
        "pitch_std": acoustic["pitch_std"],
        "energy_std": float(acoustic["energy_std"] or 0.0),
        "jitter": acoustic["jitter"],
        "shimmer": acoustic["shimmer"],
        "filler_rate": len(fillers) / duration * 60.0,
        "repetition_rate": repetitions / duration * 60.0,
    }
    return {"speech": speech, "audio_features": features}


def extract_from_transcript(wav_path: str | Path, transcript: str) -> AudioParts:
    """Extract VAD/acoustic and transcript features without running Whisper.

    Stored dataset transcripts have no word-level timing. This path therefore
    returns an empty timed-word/event list rather than fabricating timestamps.
    """
    audio, duration = _read_audio(wav_path)
    regions = _normalize_speech_segments(_vad_segments(audio), duration)
    pauses = _build_pause_events(regions, [], duration)
    speech_duration = min(sum(end - start for start, end in regions), duration)
    tokens = _tokens_from_transcript(transcript)
    filler_count = _count_text_fillers(tokens)
    repetition_count = _count_repetition_tokens(tokens)
    acoustic = _acoustic_features(audio)
    speech: SpeechPart = {
        "transcript": transcript,
        "words": [],
        "filler_events": [],
        "pause_events": pauses,
    }
    features: AudioFeatures = {
        "wpm": len(tokens) / speech_duration * 60.0 if speech_duration > 0 else 0.0,
        "speech_ratio": min(1.0, max(0.0, speech_duration / duration)),
        "pause_ratio": min(1.0, max(0.0, sum(item["end"] - item["start"] for item in pauses) / duration)),
        "avg_pause_sec": (
            sum(item["end"] - item["start"] for item in pauses) / len(pauses)
            if pauses else 0.0
        ),
        "pitch_mean": acoustic["pitch_mean"],
        "pitch_std": acoustic["pitch_std"],
        "energy_std": float(acoustic["energy_std"] or 0.0),
        "jitter": acoustic["jitter"],
        "shimmer": acoustic["shimmer"],
        "filler_rate": filler_count / duration * 60.0,
        "repetition_rate": repetition_count / duration * 60.0,
    }
    return {"speech": speech, "audio_features": features}


def main() -> None:
    """Run the extraction pipeline and print JSON plus elapsed time."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav_path", type=Path, help="Input WAV file")
    parser.add_argument("--question", dest="question_text", help="Optional prompt text")
    args = parser.parse_args()
    started = time.perf_counter()
    result = extract(args.wav_path, args.question_text)
    elapsed = time.perf_counter() - started
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"processing_time_sec: {elapsed:.3f}", file=sys.stderr)


if __name__ == "__main__":
    main()
