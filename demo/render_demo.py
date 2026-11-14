"""Frame the genuine browser recording and mix authorized offline narration.

The browser capture remains continuous and at its original speed. Headers and
disclosure captions are presentation annotations, not application UI.
"""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "demo" / ".work"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def timestamp(seconds):
    centiseconds = round(seconds * 100)
    return f"{centiseconds // 360000}:{centiseconds // 6000 % 60:02}:{centiseconds // 100 % 60:02}.{centiseconds % 100:02}"


def probe(path):
    result = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True)
    match = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", result.stderr)
    if match is None:
        raise RuntimeError(f"Cannot inspect media duration: {path}")
    duration = int(match[1]) * 3600 + int(match[2]) * 60 + float(match[3])
    return duration, result.stderr


def main():
    evidence = json.loads((WORK / "capture_evidence.json").read_text(encoding="utf-8"))
    if not evidence.get("completed"):
        raise RuntimeError("Capture did not complete; do not render a failed run as successful.")
    source = Path(evidence["rawVideo"])
    duration, raw_probe = probe(source)
    if not 180 <= duration <= 240:
        raise RuntimeError(f"Capture is {duration}s; expected 3–4 minutes before publishing.")
    fonts = WORK / "fonts"; fonts.mkdir(exist_ok=True)
    for name in ["segoeui.ttf", "seguisb.ttf"]:
        shutil.copyfile(Path("C:/Windows/Fonts") / name, fonts / name)
    header = '''[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Brand,Segoe UI,27,&H00FFFFFF,&H00FFFFFF,&H000B1824,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,7,160,160,17,1
Style: Chapter,Segoe UI,25,&H00EFE9E3,&H00FFFFFF,&H000B1824,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,160,160,53,1
Style: Source,Segoe UI,18,&H00CECE73,&H00FFFFFF,&H000B1824,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,9,160,160,22,1
Style: Caption,Segoe UI,24,&H00FFFFFF,&H00FFFFFF,&H000B1824,&H00000000,0,0,0,0,100,100,0,0,1,0,0,2,145,145,32,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    rows = []
    for index, scene in enumerate(evidence["scenes"]):
        start, end = timestamp(scene["start"]), timestamp(scene["end"])
        rows.extend([
            f"Dialogue: 0,{start},{end},Brand,,0,0,0,,SpeakEZ  /  FINAL DEMONSTRATION",
            f"Dialogue: 0,{start},{end},Chapter,,0,0,0,,{index + 1:02d}  {scene['title']}",
            f"Dialogue: 0,{start},{end},Source,,0,0,0,,ACTUAL APP  •  MOCK INFERENCE\\NSYNTHETIC MICROPHONE  •  TTS NARRATION",
            f"Dialogue: 0,{start},{end},Caption,,0,0,0,,{scene['caption']}",
        ])
    (WORK / "graphics.ass").write_text(header + "\n".join(rows) + "\n", encoding="utf-8-sig")
    command = [FFMPEG, "-y", "-hide_banner", "-i", str(source)]
    filters = ["[0:v]fps=25,pad=1920:1080:160:90:color=0x0b1824,ass=demo/.work/graphics.ass:fontsdir=demo/.work/fonts[v]"]
    labels = []
    for index, scene in enumerate(evidence["scenes"], 1):
        command += ["-i", str(WORK / f"narration_{scene['id']}.wav")]
        delay = round((scene["start"] + .3) * 1000)
        label = f"voice{index}"
        filters.append(f"[{index}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={delay}|{delay}[{label}]")
        labels.append(f"[{label}]")
    clip_index = len(evidence["scenes"]) + 1
    command += ["-i", str(WORK / "captured_microphone.webm")]
    delay = round(evidence["replayAudioStart"] * 1000)
    filters.append(f"[{clip_index}:a]atrim=start=0:duration=3.5,asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,volume=0.8,afade=t=in:d=0.12,afade=t=out:st=3.25:d=0.25,adelay={delay}|{delay}[excerpt]")
    labels.append("[excerpt]")
    filters.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0:dropout_transition=0,loudnorm=I=-16:TP=-1.5:LRA=9,apad=whole_dur={duration},atrim=duration={duration}[a]")
    filter_path = WORK / "render_filters.txt"
    filter_path.write_text(";\n".join(filters), encoding="utf-8")
    output = ROOT / "demo" / "SpeakEZ_Final_Demo.mp4"
    command += ["-filter_complex", filter_path.read_text(encoding="utf-8"), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
                "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart",
                "-t", str(duration), "-metadata", "title=SpeakEZ final demonstration - actual app, synthetic input, mock scoring", str(output)]
    with (WORK / "render.log").open("w", encoding="utf-8") as log:
        subprocess.run(command, cwd=ROOT, stdout=log, stderr=log, check=True)
    final_duration, details = probe(output)
    # Decode the entire output; a readable container header alone is insufficient.
    decoded = subprocess.run([FFMPEG, "-v", "error", "-i", str(output), "-f", "null", "-"], capture_output=True, text=True, check=True)
    verification = {"file": str(output), "duration_sec": final_duration, "bytes": output.stat().st_size,
                    "sha256": hashlib.sha256(output.read_bytes()).hexdigest(), "ffmpeg_full_decode_passed": not decoded.stderr.strip(),
                    "video": "H.264 yuv420p 1920x1080 25fps", "audio": "AAC 48kHz stereo; offline Zira narration + real captured synthetic-mic excerpt",
                    "continuous_capture": True, "speed": 1, "raw_probe": raw_probe, "final_probe": details}
    (WORK / "media_verification.json").write_text(json.dumps(verification, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in verification.items() if not key.endswith("probe")}, indent=2))


if __name__ == "__main__":
    main()
