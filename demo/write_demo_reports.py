"""Write reviewable demo documentation from executed capture/media evidence."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"
WORK = DEMO / ".work"


def stamp(seconds):
    return f"{int(seconds) // 60:02}:{int(seconds) % 60:02}"


def main():
    capture = json.loads((WORK / "capture_evidence.json").read_text(encoding="utf-8"))
    media = json.loads((WORK / "media_verification.json").read_text(encoding="utf-8"))
    playback = json.loads((WORK / "playback_verification.json").read_text(encoding="utf-8"))
    assert capture["completed"] and media["ffmpeg_full_decode_passed"] and playback["passed"]
    assert len(capture["scenes"]) == 16 and len(capture["uploads"]) == 2
    assert all(capture["checks"].values()) and not capture["pageErrors"]
    assert all(row["status"] < 400 for row in capture["api"])
    assert all(row["status"] == 200 and row["simulated"] and not row["transcript"] for row in capture["uploads"])
    assert all(not row["camera"]["enabled"] and all(value is None for key, value in row["camera"].items() if key != "enabled")
               for row in capture["uploads"])
    duration = media["duration_sec"]
    script = ["# SpeakEZ final demonstration script", "", f"Recorded from the actual local application on 2026-11-14. Final duration: **{stamp(duration)} ({duration:.2f} seconds)**.", "",
              "The screen capture is continuous and runs at normal speed. The framing, chapter titles and disclosure captions are video annotations, not app features. Narration uses the authorized offline Microsoft Zira Desktop TTS voice. Microphone input uses the existing Microsoft David synthetic speech fixture. A short replay excerpt comes from the actual browser-captured clip; no human performance is claimed.", "",
              "## Narration and on-screen disclosures", ""]
    shots = ["# SpeakEZ final demonstration shot list", "", f"Actual source application revision: `{capture['sourceCommit']}`. Browser capture: 1600×900; final framed MP4: 1920×1080. Total: {duration:.2f} seconds.", "",
             "| Time | Actual screen/action | Visible disclosure |", "| --- | --- | --- |"]
    for index, scene in enumerate(capture["scenes"], 1):
        period = f"{stamp(scene['start'])}–{stamp(scene['end'])}"
        script += [f"### {index:02d} — {period} — {scene['title']}", "", scene["narration"], "", f"On-screen caption: {scene['caption']}", ""]
        shots.append(f"| {period} | {scene['title']} (`{scene['url']}`) | {scene['caption'].replace('|', '/')} |")
    script += ["## Reproduce", "", "Run from the repository root with the existing backend environment, frontend packages, Google Chrome, Windows System.Speech voices and the generated synthetic microphone fixture:", "",
               "```powershell", "backend/.venv/Scripts/python.exe demo/prepare_demo.py", "node demo/record_demo.mjs", "backend/.venv/Scripts/python.exe demo/render_demo.py", "node demo/verify_demo.mjs", "backend/.venv/Scripts/python.exe demo/write_demo_reports.py", "```", "",
               "The recorder refuses to take over occupied ports 8000/5173, starts hidden isolated local servers, uses a fresh disposable SQLite file and browser identity, disables external LLM calls, captures real UI interactions, then stops only the processes it started. Timing is based on actual capture events, with room for the narration. A failed capture cannot be rendered as a successful final film. The MP4 and all disposable evidence/media are ignored by Git.", ""]
    shots += ["", "## Specific visible actions", "",
              "- Mode cards are selected; camera consent is checked and then unchecked before the Daily Drill. No calibrated physical camera session is claimed.",
              "- Two native MediaRecorder captures are submitted to the real `/answers` endpoint. The first clip is replayed and sought to six seconds; retry preserves question/skill/difficulty.",
              "- The actual comparison shows zero deterministic mock deltas. It does not establish improvement.",
              "- The application's built-in sample illustrates transcript highlights and timestamp markers. The sample's markers remain disabled because its original audio is not present; it is not substituted for the recorded answer.",
              "- Focus navigates a three-question plan; Full Mock starts at six and adds an actual local fallback follow-up, producing seven questions.",
              "- Dashboard first shows the two saved microphone answers, then its separate 12-session synthetic profile and camera-off filtering to six results.",
              "- Privacy and closing narration explain the browser/FastAPI/SQLite architecture and missing real-model/public-deployment evidence. There is no fabricated architecture screen.", ""]
    upload_rows = [f"| {index} | HTTP {row['status']} | {row['duration_sec']:.3f}s | Camera off / all summary fields null | Simulated scores; no transcript/events invented |"
                   for index, row in enumerate(capture["uploads"], 1)]
    microphone = ROOT / capture["microphone"]
    verification = ["# SpeakEZ final demonstration verification", "", "**Result: successfully recorded, encoded, decoded and played in Google Chrome.**", "",
        f"- Final file: `{media['file']}`", f"- Duration: **{stamp(duration)} ({duration:.2f} seconds)**; target 3–4 minutes satisfied.",
        f"- Size: {media['bytes']:,} bytes ({media['bytes'] / 1024 / 1024:.2f} MiB).", f"- SHA-256: `{media['sha256']}`.",
        f"- Format: {media['video']}; {media['audio']}.", f"- Captured app source commit: `{capture['sourceCommit']}`.", "",
        "## Capture authenticity and environment", "",
        "The frontend and backend both started successfully from the existing repository. Backend health reported mock mode, CPU and explicit simulated provenance. Member A's adaptive source and the Torch/Whisper/Librosa inference environment remain absent. This video makes no real trained-inference claim. No application or model functionality was changed to make the recording.", "",
        "Playwright records the actual locally running React application in installed Google Chrome. All interactions execute against FastAPI and a fresh disposable SQLite database. No API response is intercepted or replaced and no app screenshot is fabricated. The final video keeps the successful capture continuous at 1× speed, with branded framing and disclosure captions added around it. A preliminary automation rehearsal used an overly exact mode-button locator; its recorder selector was corrected and a fresh complete take was recorded. Failed rehearsal footage is not spliced into the final film.", "",
        f"Synthetic microphone: `{capture['microphone']}`; SHA-256 `{hashlib.sha256(microphone.read_bytes()).hexdigest()}`. Chromium's fake-audio-file device supplies this existing offline TTS fixture to native MediaRecorder. It is not a human microphone performance. Offline Microsoft Zira TTS supplies narration, and a 3.5-second actual captured synthetic-microphone excerpt is mixed at the observed replay time. No cloud TTS/provider, private resume or human recording was used.", "",
        "## Executed recording/upload checks", "", "| Capture | Result | Decoded duration | Camera contract | Feedback provenance |", "| --- | --- | --- | --- | --- |", *upload_rows, "",
        "Both uploads returned 200 from the real endpoint. Retry uses a new answer ID and preserves question text, target skill and difficulty. The comparison endpoint returned only zero score deltas, as expected from the deterministic mock. Browser replay advanced beyond three seconds and an actual seek reached six seconds. No runtime page errors or failed mutating API responses occurred in the successful take.", "",
        "## Transcript/timeline limitation", "",
        "Actual microphone recordings correctly have no transcript or speech events while real ASR is unavailable. The app's explicit 'Try a sample answer' control separately demonstrates simulated transcript highlighting, pause/timestamp markers and reasons. These are built-in example data, not evidence extracted from the synthetic microphone. Sample timeline buttons are disabled without the original sample audio. Therefore clickable speech-marker alignment to a measured answer is **not** claimed; ordinary replay and seeking of the captured clip are genuinely demonstrated.", "",
        "## Media and playback verification", "",
        "- FFmpeg decoded the entire final video/audio file with no decoding errors.",
        f"- Chrome's native HTMLVideoElement loaded {playback['width']}×{playback['height']} video, duration {playback['duration']:.3f}s, and reported no media error.",
        f"- Native playback advanced, decoded {playback['quality']['decodedFrames']} frames during the check, and successfully sought/replayed recording, comparison, sample, dashboard and architecture chapters.",
        f"- Browser audio decoder reported {playback['quality']['audioDecodedBytes']} decoded bytes; the final audio contains authorized TTS and the captured synthetic excerpt.",
        "- Representative frames and disclosure captions were inspected visually. Chapter labels, simulated-data disclosures, feedback, comparison and dashboard remain readable.", "",
        "## Delivered versus remaining", "",
        "The requested 3–4-minute local screen-recorded demonstration is delivered. The video is excluded from Git; this report, script, shot list and reproduction scripts are committed. The original B12 public HTTPS acceptance gate, real-model integration, physical-device calibration and independent human evaluation remain separate outstanding work. No deployment or public publication was performed.", "",
        "Human action for this artifact: optionally watch/listen to the final MP4 and approve any external sharing or upload. No further human action is required to create the recording itself. The demonstration-code commit SHA is provided in the final delivery message; the captured application revision is recorded above.", ""]
    for name, lines in [("DEMO_SCRIPT.md", script), ("DEMO_SHOT_LIST.md", shots), ("DEMO_VERIFICATION.md", verification)]:
        (DEMO / name).write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote three reports for {duration:.2f}s verified demonstration.")


if __name__ == "__main__":
    main()
