"""Small helpers that every module shares."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

FONTS = Path(__file__).with_name("fonts")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def require(what, message):
    """Stop with a message a person can act on. A failed check is a failed build."""
    if not what:
        raise ValueError(message)


def command(*args):
    require(
        shutil.which(args[0]), f"Install {args[0]} first. The README lists the programs Aldus needs."
    )
    done = subprocess.run(list(map(str, args)), capture_output=True, text=True, check=False)
    require(done.returncode == 0, f"{args[0]} failed. {done.stderr or done.stdout}")
    return done.stdout
