"""Generated media verifies transport, timing construction and lexical helpers.

These tests do not measure ASR, human delivery, gaze or posture accuracy.
"""

import array
import csv
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import wave
from pathlib import Path

import pytest
from fastapi import UploadFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import audio
from ml.features import audio_pipeline
from schemas import ScoreResponse
from test_persistence import client, headers

FIXTURES = Path(__file__).resolve().parents[2] / "test_fixtures" / "synthetic"


def audio_rows():
    path = FIXTURES / "audio_manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


@pytest.mark.parametrize("index", range(20))
def test_synthetic_audio_format_upload_cleanup_and_provenance(client, index):
    rows = audio_rows()
    if len(rows) != 20 or not (FIXTURES / rows[index]["file"]).is_file():
        pytest.skip("Generate offline synthetic fixtures with tools/generate_synthetic_fixtures.py")
    item = rows[index]
    path = FIXTURES / item["file"]
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == item["sha256"]
    with wave.open(io.BytesIO(data), "rb") as source:
        assert (source.getframerate(), source.getnchannels(), source.getsampwidth()) == (16000, 1, 2)
        assert source.getnframes() / 16000 == pytest.approx(item["duration_sec"])
        samples = array.array("h"); samples.frombytes(source.readframes(source.getnframes()))
    if item["silence_is_zero_valued"]:
        for event in item["known_silence_intervals"]:
            assert not any(samples[round(event["start"] * 16000):round(event["end"] * 16000)])
    normalized_path = []
    def inspect(path, duration):
        normalized_path.append(path)
        with wave.open(str(path), "rb") as normalized:
            assert (normalized.getframerate(), normalized.getnchannels()) == (16000, 1)
        assert duration == pytest.approx(item["duration_sec"], abs=.001)
    upload = UploadFile(io.BytesIO(data), filename="synthetic.wav", headers={"content-type": "audio/wav"})
    audio.validate_audio(upload, inspect)
    assert normalized_path and not normalized_path[0].exists()
    auth = headers()
    session = client.post("/sessions", headers=auth, json={}).json()["id"]
    camera = index % 2 == 1
    metrics = {"enabled": True, "gaze_ratio": .8, "head_pose_var": .1, "posture_score": .9,
               "away_events": [], "slouch_events": []} if camera else None
    result = client.post("/answers", headers=auth, files={"audio": (path.name, data, "audio/wav")},
                         data={"metadata": json.dumps({"session_id": session, "answer_id": f"fixture-{index}",
                               "target_skill": "fluency", "webcam_enabled": camera, "webcam_metrics": metrics})})
    assert result.status_code == 200, result.text
    validated = ScoreResponse.model_validate(result.json())
    assert validated.simulated is True and validated.transcript == ""
    assert validated.webcam.enabled == camera
    # The mock must never pass the source script off as measured transcription.
    assert "audio_analysis_unavailable" in validated.flags
    if item["condition"] == "silence":
        assert "silent_or_near_silent_audio" in validated.flags


def test_source_transcripts_exercise_actual_member_a_lexical_helpers_and_inserted_pause_bounds():
    rows = audio_rows()
    if not rows:
        pytest.skip("Generate the synthetic audio manifest")
    for item in rows:
        tokens = audio_pipeline._tokens_from_transcript(item["transcript"])
        if item["condition"] == "fillers":
            assert audio_pipeline._count_text_fillers(tokens) >= 4
        if item["condition"] == "repeated_words":
            assert audio_pipeline._count_repetition_tokens(tokens) >= 2
        if item["condition"] == "long_pauses":
            # This supplies known construction intervals, not inferred VAD.
            regions = [(part["start"], part["end"]) for part in item["speech_chunks"]]
            pauses = audio_pipeline._build_pause_events(regions, [], item["duration_sec"])
            assert len(pauses) == 3
            assert all(event["end"] - event["start"] == pytest.approx(2.5) for event in pauses)
        if item["condition"] == "silence":
            assert tokens == []


@pytest.mark.parametrize("index", range(7))
def test_procedural_video_decodes_to_expected_frames(index):
    manifest = FIXTURES / "video_manifest.csv"
    if not manifest.exists():
        pytest.skip("Generate synthetic video fixtures")
    with manifest.open(encoding="utf-8") as source:
        item = list(csv.DictReader(source))[index]
    path = FIXTURES / item["file"]
    if not path.is_file():
        pytest.skip("Generate synthetic video fixtures")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
    result = subprocess.run([audio.ffmpeg_executable(), "-v", "error", "-i", str(path), "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-frames:v", "1", "pipe:1"], check=True, capture_output=True, timeout=20)
    assert len(result.stdout) == 640 * 480 * 3
    assert item["purpose"] == "decoding_playback_initialization_only"


def test_real_asr_on_synthetic_speech_when_available():
    if any(importlib.util.find_spec(module) is None for module in ("torch", "librosa", "faster_whisper", "silero_vad", "parselmouth")):
        pytest.skip("Real ASR dependencies/checkpoints are unavailable; synthetic transport is tested separately")
    path = FIXTURES / "audio" / "synthetic_01_clear.wav"
    if not path.is_file():
        pytest.skip("Generate offline audio fixtures")
    result = audio_pipeline.extract(path)
    assert result["speech"]["transcript"].strip()
    assert result["speech"]["words"]
