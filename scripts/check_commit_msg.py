#!/usr/bin/env python3
"""Enforce conventional commit message format from agents.md §5."""

from __future__ import annotations

import re
import sys
from pathlib import Path

PATTERN = re.compile(
    r"^(feat|fix|docs|style|refactor|test|chore|perf|build|ci|revert)"
    r"\((daemon|launcher|physics|adapters|shared|cli|tests|docs|deps)\): "
    r"[a-z][^\n]{0,71}(?<!\.)$"
)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        sys.stderr.write("Usage: check_commit_msg.py <commit-msg-file>\n")
        return 2
    first_line = Path(args[0]).read_text(encoding="utf-8").splitlines()[0].strip()
    if not PATTERN.match(first_line):
        sys.stderr.write(f"Invalid commit message header: {first_line!r}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
