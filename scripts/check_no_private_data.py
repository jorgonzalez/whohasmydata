#!/usr/bin/env python3
"""Stop personal data from reaching git.

Two checks:
1. No tracked or staged path may be private: anything under private/, .env files,
   token or credential files.
2. With --staged (the pre-commit hook), no staged file may contain any value from
   private/profile.json (your e-mails, phone numbers, name, LinkedIn URL...).
   CI has no profile, so there only check 1 runs.

Exit code 0 = clean, 1 = something private would be committed.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "private" / "profile.json"

BLOCKED_PATTERNS = [
    "private/*",
    "*.env",
    ".env*",
    "*token*.json",
    "*credentials*.json",
    "*.sqlite",
    "*.eml",
]


def is_blocked(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(name, p) for p in BLOCKED_PATTERNS)


def _strings(value) -> list[str]:
    """Every string in a JSON value, skipping keys that start with '_' (notes)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    if isinstance(value, dict):
        return [s for k, v in value.items() if not k.startswith("_") for s in _strings(v)]
    return []


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def sensitive_values(profile: dict, example: dict | None = None) -> list[str]:
    """Values from the profile worth searching for: long enough and not left as placeholders."""
    placeholders = set(_strings(example)) if example else set()
    skip = {"en", "de", "personal", "former_work", "private_mobile", "germany"}
    values = []
    for s in _strings(profile):
        s = s.strip()
        if len(s) < 6 or s in placeholders or s.lower() in skip:
            continue
        values.append(s)
    return values


def find_leaks(text: str, values: list[str]) -> list[str]:
    lowered = text.lower()
    text_digits = _digits(text)
    hits = []
    for v in values:
        d = _digits(v)
        if v.lower() in lowered:
            hits.append(v)
        elif re.fullmatch(r"[+\d\s()\-/.]+", v) and len(d) >= 8 and d[-8:] in text_digits:
            # phone numbers written with different spacing or prefixes
            hits.append(v)
    return hits


def _git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [line for line in out.splitlines() if line]


def _redact(value: str) -> str:
    return value[:2] + "…" + value[-2:] if len(value) > 6 else "…"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--staged", action="store_true", help="check staged files (pre-commit)")
    args = parser.parse_args(argv)

    paths = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR") if args.staged else _git("ls-files")
    problems = [f"private path: {p}" for p in paths if is_blocked(p)]

    if args.staged and PROFILE.exists():
        example_file = ROOT / "examples" / "profile.example.json"
        example = json.loads(example_file.read_text()) if example_file.exists() else None
        values = sensitive_values(json.loads(PROFILE.read_text()), example)
        for p in paths:
            if is_blocked(p):
                continue
            try:
                text = subprocess.run(["git", "show", f":{p}"], cwd=ROOT, capture_output=True,
                                      check=True).stdout.decode("utf-8", errors="ignore")
            except subprocess.CalledProcessError:
                continue
            for hit in find_leaks(text, values):
                problems.append(f"{p} contains a value from private/profile.json ({_redact(hit)})")

    if problems:
        print("Personal data check failed:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1
    print("Personal data check: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
