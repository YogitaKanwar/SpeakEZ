"""Inspect handoff JSON as a fixture, without running inference or fixing values."""

import argparse
import hashlib
import json
from pathlib import Path

from ml_adapter import inspect_audio_output, load_audio_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--duration", type=float, help="Actual source-audio duration, when independently known")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = inspect_audio_output(load_audio_json(args.path), duration_sec=args.duration, fixture=True)
    data = {"source_file": args.path.name, "sha256": hashlib.sha256(args.path.read_bytes()).hexdigest(),
            "encoding": "UTF-16 LE" if args.path.read_bytes().startswith(b"\xff\xfe") else "detected by loader",
            **report.model_dump(exclude={"source", "response"}), "contract_response_available": report.response is not None}
    rendered = json.dumps(data, indent=2, ensure_ascii=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
