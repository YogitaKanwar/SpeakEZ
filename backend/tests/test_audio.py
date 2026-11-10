import io
import json
import math
import struct
import subprocess
import sys
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import audio as ingestion
from main import app


def wav_bytes(seconds=1.25, rate=44100, channels=2):
    output = io.BytesIO()
    with wave.open(output, "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(b"".join(
            struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * index / rate))) * channels
            for index in range(int(rate * seconds))
        ))
    return output.getvalue()


@pytest.fixture
def client():
    with TestClient(app) as connection:
        yield connection


@pytest.fixture
def temp_audio(monkeypatch, tmp_path):
    original = ingestion.tempfile.TemporaryDirectory
    monkeypatch.setattr(ingestion.tempfile, "TemporaryDirectory", lambda **kw: original(dir=tmp_path, **kw))
    return tmp_path


def post(client, data, mime="audio/wav", metadata=None):
    return client.post("/api/audio/score", files={"audio": ("../../answer.wav", data, mime)},
                       data={"metadata": json.dumps(metadata or {})})


def test_real_conversion_metadata_contract_and_cleanup(client, monkeypatch, temp_audio):
    original = ingestion.subprocess.run
    observed = []

    def inspect_conversion(*args, **kwargs):
        result = original(*args, **kwargs)
        converted = Path(args[0][-1])
        with wave.open(str(converted)) as file:
            observed.append((file.getframerate(), file.getnchannels(), file.getsampwidth(), file.getnframes()))
        return result

    monkeypatch.setattr(ingestion.subprocess, "run", inspect_conversion)
    metadata = {"session_id": "real-session", "answer_id": "answer-7", "question_text": "My question?",
                "mode": "focus_15", "target_skill": "structure", "difficulty": 4, "webcam_enabled": False}
    response = post(client, wav_bytes(), metadata=metadata)
    assert response.status_code == 200, response.text
    result = response.json()
    assert all(result[key] == value for key, value in metadata.items() if key != "webcam_enabled")
    assert result["simulated"] is True
    assert result["webcam"]["enabled"] is False
    assert result["scores"]["eye_contact"] is None
    assert result["scores"]["posture"] is None
    assert result["transcript"] == ""
    assert result["words"] == result["pause_events"] == result["filler_events"] == []
    assert result["duration_sec"] == 1.25
    assert "audio_analysis_unavailable" in result["flags"]
    assert result.keys() == client.post("/api/score", json={}).json().keys()
    assert observed == [(16000, 1, 2, 20000)]
    assert list(temp_audio.iterdir()) == []


@pytest.mark.parametrize("extension,mime,codec", [
    ("webm", "audio/webm;codecs=opus", "libopus"),
    ("ogg", "audio/ogg", "libopus"),
    ("mp4", "audio/mp4", "aac"),
])
def test_browser_audio_formats(client, tmp_path, extension, mime, codec):
    source = tmp_path / "input.wav"
    encoded = tmp_path / f"input.{extension}"
    source.write_bytes(wav_bytes())
    subprocess.run([ingestion.ffmpeg_executable(), "-v", "error", "-i", str(source),
                    "-c:a", codec, str(encoded)], check=True, capture_output=True)
    response = post(client, encoded.read_bytes(), mime, {"webcam_enabled": True, "mode": "full_30"})
    assert response.status_code == 200, response.text
    assert response.json()["webcam"]["enabled"] is True


@pytest.mark.parametrize("data,mime,status", [
    (b"", "audio/wav", 422),
    (b"not audio", "audio/webm", 422),
    (b"data", "text/plain", 415),
    (b"data", "application/octet-stream", 415),
])
def test_rejected_uploads_are_deleted(client, temp_audio, data, mime, status):
    assert post(client, data, mime).status_code == status
    assert list(temp_audio.iterdir()) == []


@pytest.mark.parametrize("seconds", [0.2, 181.5])
def test_decoded_duration_limits(client, temp_audio, seconds):
    response = post(client, wav_bytes(seconds, rate=16000, channels=1))
    assert response.status_code == 422
    assert "between 1 and 180" in response.json()["detail"]
    assert list(temp_audio.iterdir()) == []


def test_file_and_request_size_limits(client):
    response = post(client, b"x" * (ingestion.MAX_AUDIO_BYTES + 1))
    assert response.status_code == 413
    response = client.post("/api/audio/score", content=b"x",
                           headers={"Content-Length": str(ingestion.MAX_REQUEST_BYTES + 1)})
    assert response.status_code == 413


def test_chunked_body_limit_before_multipart_parsing(client, monkeypatch, temp_audio):
    monkeypatch.setattr(ingestion, "MAX_REQUEST_BYTES", 1024)
    response = client.post("/api/audio/score", content=(b"x" * 600 for _ in range(3)),
                           headers={"Content-Type": "multipart/form-data; boundary=test"})
    assert response.status_code == 413
    assert list(temp_audio.iterdir()) == []


@pytest.mark.parametrize("metadata", ["{", '{"mode":"bad"}', '{"difficulty":6}'])
def test_invalid_metadata(client, metadata):
    response = client.post("/api/audio/score", files={"audio": ("x.wav", b"data", "audio/wav")},
                           data={"metadata": metadata})
    assert response.status_code == 422


@pytest.mark.parametrize("failure,status", [(FileNotFoundError(), 503),
    (subprocess.TimeoutExpired("ffmpeg", 30), 422),
    (subprocess.CalledProcessError(1, "ffmpeg"), 422)])
def test_converter_failures_always_cleanup(client, monkeypatch, temp_audio, failure, status):
    def fail(*args, **kwargs):
        raise failure
    monkeypatch.setattr(ingestion.subprocess, "run", fail)
    assert post(client, wav_bytes()).status_code == status
    assert list(temp_audio.iterdir()) == []


def test_missing_audio_or_metadata(client):
    assert client.post("/api/audio/score", data={"metadata": "{}"}).status_code == 422
    assert client.post("/api/audio/score", files={"audio": ("x.wav", b"data", "audio/wav")}).status_code == 422
