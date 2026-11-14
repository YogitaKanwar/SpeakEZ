"""High-confidence secret and forbidden-artifact checks; never print secrets."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = [re.compile(pattern) for pattern in [
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    r"\bAKIA[0-9A-Z]{16}\b",
    r"\bgh[pousr]_[A-Za-z0-9]{30,}\b",
    r"\bgithub_pat_[A-Za-z0-9_]{40,}\b",
    r"\bsk-(?:proj-)?[A-Za-z0-9_-]{40,}\b",
    r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b",
]]
FORBIDDEN = {".wav", ".mp4", ".webm", ".db", ".sqlite", ".sqlite3", ".joblib", ".pt", ".pth", ".pem", ".key"}


def main():
    paths = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT).decode().split("\0")
    failures = []
    checked = 0
    for name in filter(None, paths):
        path = ROOT / name
        if not path.is_file():
            continue
        if path.suffix.lower() in FORBIDDEN or path.name == ".env" or ".venv" in path.parts or "node_modules" in path.parts:
            failures.append(f"Forbidden artifact: {name}")
            continue
        if path.stat().st_size > 5 * 1024 * 1024:
            failures.append(f"Large tracked/candidate file: {name}")
            continue
        try:
            contents = path.read_text(encoding="utf-8-sig")
        except (UnicodeError, OSError):
            continue
        checked += 1
        for index, line in enumerate(contents.splitlines(), 1):
            if any(pattern.search(line) for pattern in PATTERNS):
                failures.append(f"Possible secret (value redacted): {name}:{index}")
    print(f"Checked {checked} text source/documentation files.")
    for failure in failures:
        print(failure)
    print("PASS: no matched secrets or forbidden artifacts." if not failures else "FAIL: inspect flagged paths before committing.")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
