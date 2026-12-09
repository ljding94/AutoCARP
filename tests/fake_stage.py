#!/usr/bin/env python
"""Controllable subprocess stand-in for runner tests."""

import argparse
from pathlib import Path
import sys
import time

parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=["ok", "fail", "sleep", "noop"])
parser.add_argument("--exit", type=int, default=1)
parser.add_argument("--seconds", type=float, default=1.0)
parser.add_argument("--write", action="append", default=[], help="relative path=content")
parser.add_argument("--print", dest="printed", action="append", default=[])
args = parser.parse_args()

for item in args.write:
    relative, separator, content = item.partition("=")
    if not separator:
        raise SystemExit(f"--write requires path=content, got {item!r}")
    target = Path(relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")

for line in args.printed:
    print(line)

if args.mode == "sleep":
    time.sleep(args.seconds)
elif args.mode == "fail":
    sys.exit(args.exit)
sys.exit(0)
