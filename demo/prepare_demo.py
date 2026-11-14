"""Prepare authorized offline narration; no cloud provider or human recording."""

import json
import subprocess
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "demo" / ".work"


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    scenes = json.loads((ROOT / "demo" / "scene_plan.json").read_text(encoding="utf-8"))
    jobs = [{"path": str(WORK / f"narration_{scene['id']}.wav"), "text": scene["narration"]} for scene in scenes]
    (WORK / "narration_jobs.json").write_text(json.dumps(jobs), encoding="utf-8")
    script = WORK / "narrate.ps1"
    script.write_text('''param([string]$Jobs)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  $speaker.SelectVoice('Microsoft Zira Desktop')
  $speaker.Rate = 1
  foreach ($job in (Get-Content -LiteralPath $Jobs -Raw | ConvertFrom-Json)) {
    $speaker.SetOutputToWaveFile($job.path)
    $speaker.Speak($job.text)
    $speaker.SetOutputToNull()
  }
} finally { $speaker.Dispose() }
''', encoding="utf-8")
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                    "-Jobs", str(WORK / "narration_jobs.json")], check=True, timeout=180,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    durations = {}
    for scene in scenes:
        with wave.open(str(WORK / f"narration_{scene['id']}.wav"), "rb") as file:
            duration = file.getnframes() / file.getframerate()
        durations[scene["id"]] = duration
        print(f"{scene['id']}: narration {duration:.2f}s / scene {scene['seconds']}s")
    (WORK / "narration_durations.json").write_text(json.dumps(durations, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
