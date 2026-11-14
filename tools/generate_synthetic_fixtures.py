"""Offline SYNTHETIC transport fixtures; never training or accuracy evidence.

Windows audio uses installed System.Speech voices. Video is original procedural
art, deliberately unsuitable for claims about human landmark accuracy.
"""

import argparse
import array
import csv
import hashlib
import json
import math
import random
import subprocess
import tempfile
import wave
from pathlib import Path

from PIL import Image, ImageDraw
import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "test_fixtures" / "synthetic"
TEXT = [
    "I am a software engineer who enjoys building useful tools. My recent project helps people practice technical interviews and explain their decisions clearly.",
    "We first spoke with users to understand the problem. I built a small prototype, wrote automated tests, and measured how quickly people could complete a task.",
    "One challenge was choosing between speed and reliability. I discussed the trade off with my team and added a simple retry strategy with clear error messages.",
    "The result was a working demonstration with a repeatable test process. Next I would collect consented feedback, review the limitations, and improve the most confusing steps.",
]
CONDITIONS = ["clear", "slow", "normal", "fast", "fillers", "repeated_words", "long_pauses", "short_pauses", "silence", "noisy"]
BEHAVIORS = ["look_camera", "look_down", "look_side", "head_turned", "upright", "slouch", "glances"]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_wave(path, samples):
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        output.writeframes(samples.tobytes())


def generate_audio():
    destination = OUTPUT / "audio"
    destination.mkdir(parents=True, exist_ok=True)
    manifest = []
    with tempfile.TemporaryDirectory(prefix="speakez-synthetic-") as temporary:
        workspace = Path(temporary)
        jobs, specs = [], []
        for index in range(20):
            condition = CONDITIONS[index % 10]
            rate = {"slow": -3, "fast": 3}.get(condition, 0)
            parts = TEXT.copy()
            if condition == "fillers":
                parts = ["Um, " + parts[0], "Uh, " + parts[1], "You know, " + parts[2], "Basically, " + parts[3]]
            if condition == "repeated_words":
                parts[0] = "I am I am a software engineer. " + parts[0]
                parts[2] = "We built we built the prototype. " + parts[2]
            voice = "Microsoft David Desktop" if index < 10 else "Microsoft Zira Desktop"
            specs.append((index, condition, parts, voice))
            if condition != "silence":
                for part_index, phrase in enumerate(parts):
                    jobs.append({"text": phrase, "rate": rate, "voice": voice,
                                 "path": str(workspace / f"{index}-{part_index}.wav")})
        jobs_path = workspace / "jobs.json"
        jobs_path.write_text(json.dumps(jobs), encoding="utf-8")
        # No interpolated transcript or path is evaluated as PowerShell code.
        script = workspace / "speak.ps1"
        script.write_text('''param([string]$Jobs)
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  foreach ($job in (Get-Content -LiteralPath $Jobs -Raw | ConvertFrom-Json)) {
    $synth.SelectVoice($job.voice)
    $synth.Rate = $job.rate
    $synth.SetOutputToWaveFile($job.path)
    $synth.Speak($job.text)
    $synth.SetOutputToNull()
  }
} finally { $synth.Dispose() }
''', encoding="utf-8")
        subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Jobs", str(jobs_path)],
                       check=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for index, condition, parts, voice in specs:
            samples = array.array("h", [0] * 16000)
            silences = [{"start": 0., "end": 1., "source": "inserted_digital_silence"}]
            segments = []
            if condition == "silence":
                samples = array.array("h", [0] * (16000 * 30))
                silences = [{"start": 0., "end": 30., "source": "inserted_digital_silence"}]
            else:
                for part_index, phrase in enumerate(parts):
                    converted = workspace / "converted.wav"
                    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-i", str(workspace / f"{index}-{part_index}.wav"),
                                    "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(converted)], check=True, capture_output=True)
                    with wave.open(str(converted), "rb") as audio:
                        chunk = array.array("h")
                        chunk.frombytes(audio.readframes(audio.getnframes()))
                    start = len(samples) / 16000
                    samples.extend(chunk)
                    segments.append({"start": start, "end": len(samples) / 16000, "text": phrase,
                                     "timing_basis": "synthesized_chunk_bounds_not_word_alignment"})
                    pause = {"long_pauses": 2.5, "short_pauses": .3}.get(condition, .8)
                    start = len(samples) / 16000
                    samples.extend(array.array("h", [0] * round(pause * 16000)))
                    silences.append({"start": start, "end": len(samples) / 16000, "source": "inserted_digital_silence"})
            if condition == "noisy":
                rng = random.Random(762 + index)
                samples = array.array("h", [max(-32768, min(32767, sample + rng.randint(-650, 650))) for sample in samples])
            path = destination / f"synthetic_{index + 1:02d}_{condition}.wav"
            write_wave(path, samples)
            manifest.append({"file": f"audio/{path.name}", "label": "SYNTHETIC", "condition": condition,
                             "duration_sec": len(samples) / 16000, "sample_rate": 16000, "channels": 1,
                             "transcript": "" if condition == "silence" else " ".join(parts),
                             "source": "digital_silence" if condition == "silence" else "offline_windows_system_speech",
                             "voice": None if condition == "silence" else voice, "seed": 762 + index,
                             "known_silence_intervals": silences, "speech_chunks": segments,
                             "silence_is_zero_valued": condition != "noisy", "human_performance_labels": None,
                             "sha256": digest(path)})
    (OUTPUT / "audio_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(manifest)} SYNTHETIC WAV files")


def generate_video():
    destination = OUTPUT / "video"
    destination.mkdir(parents=True, exist_ok=True)
    manifest = []
    for behavior in BEHAVIORS:
        path = destination / f"synthetic_{behavior}.mp4"
        command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "640x480",
                   "-r", "15", "-i", "pipe:0", "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "28", "-pix_fmt", "yuv420p",
                   "-movflags", "+faststart", str(path)]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            for frame_index in range(300):
                elapsed = frame_index / 15
                image = Image.new("RGB", (640, 480), "#e9f4f3")
                draw = ImageDraw.Draw(image)
                shift = int(20 * math.sin(elapsed * 2)) if behavior == "glances" else 0
                lean = 45 if behavior == "slouch" else 0
                head_x, head_y = 320 + lean + shift, 140 + (25 if behavior == "look_down" else 0)
                draw.line([(320, 370), (320 + lean, 230)], fill="#335d65", width=45)
                draw.line([(220 + lean, 260), (420 + lean, 260)], fill="#335d65", width=30)
                draw.ellipse((head_x - 55, head_y - 65, head_x + 55, head_y + 65), fill="#e8b68b", outline="#335d65", width=3)
                eye_shift = 15 if behavior in {"look_side", "head_turned"} else shift // 2
                for offset in [-22, 22]:
                    draw.ellipse((head_x + offset + eye_shift - 4, head_y - 10, head_x + offset + eye_shift + 4, head_y - 2), fill="#202d39")
                draw.arc((head_x - 20, head_y + 5, head_x + 20, head_y + 30), 0, 180, fill="#202d39", width=3)
                draw.text((20, 20), "SYNTHETIC DECODING FIXTURE - NOT A HUMAN RECORDING", fill="#202d39")
                draw.text((20, 45), f"Condition illustration: {behavior}   {elapsed:.1f}s", fill="#202d39")
                process.stdin.write(image.tobytes())
            process.stdin.close()
            error = process.stderr.read()
            if process.wait(timeout=60):
                raise RuntimeError(error.decode(errors="replace"))
        finally:
            if process.poll() is None:
                process.kill()
            process.stderr.close()
        manifest.append({"file": f"video/{path.name}", "label": "SYNTHETIC", "behavior": behavior, "duration_sec": 20,
                         "width": 640, "height": 480, "fps": 15, "codec": "h264", "pixel_format": "yuv420p",
                         "source": "original_procedural_pillow_animation", "rights": "project_generated",
                         "purpose": "decoding_playback_initialization_only", "human_accuracy_evidence": False, "sha256": digest(path)})
    with (OUTPUT / "video_manifest.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=manifest[0].keys())
        writer.writeheader(); writer.writerows(manifest)
    print(f"Generated {len(manifest)} SYNTHETIC H.264 clips")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=["all", "audio", "video"], default="all")
    args = parser.parse_args()
    if args.kind in {"all", "audio"}:
        generate_audio()
    if args.kind in {"all", "video"}:
        generate_video()
