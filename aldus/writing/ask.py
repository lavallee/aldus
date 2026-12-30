"""Send a question to a model through a command you choose.

Aldus knows nothing about any model or service. `writing.yaml` in the book names commands that
take a prompt on standard input and print an answer:

    writer: claude -p
    readers:
      claude: claude -p
      codex: codex exec --sandbox read-only --skip-git-repo-check -
"""

from __future__ import annotations

import hashlib
import json
import shlex
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

from ..book import fields, load
from ..common import require

MINUTES = 15
AT_ONCE = 6


def settings(folder):
    spec = load(folder / "writing.yaml")
    require(spec, f"To use a model, name its command in {folder / 'writing.yaml'}. See aldus guide")
    fields("writing.yaml", spec, (), ("writer", "readers"))
    readers = spec.get("readers") or {}
    require(isinstance(readers, dict), "writing.yaml: give each reader a name and a command")
    return spec.get("writer"), readers


def ask(command, prompt, cache, usable=lambda text: bool(text.strip())):
    """One answer, kept by the exact question, so that a reading cut short can go on."""
    key = hashlib.sha256(f"{command}\n{prompt}".encode()).hexdigest()[:20]
    saved = cache / f"{key}.txt"
    if saved.is_file():
        return saved.read_text(encoding="utf8")
    args = shlex.split(command)
    require(args and shutil.which(args[0]), f"writing.yaml: there is no program for {command!r}")
    # In an empty folder, so that a reader who can open files finds none of the book.
    with tempfile.TemporaryDirectory() as empty:
        try:
            done = subprocess.run(
                args, input=prompt, cwd=empty, capture_output=True, text=True, timeout=60 * MINUTES
            )
        except subprocess.TimeoutExpired as err:
            raise ValueError(f"{args[0]} took more than {MINUTES} minutes") from err
    good = done.returncode == 0 and usable(done.stdout)
    require(good, f"{args[0]} gave no usable answer. {(done.stderr or done.stdout)[-300:]}")
    cache.mkdir(parents=True, exist_ok=True)
    saved.write_text(done.stdout, encoding="utf8")
    return done.stdout


def rows(text, key="findings"):
    """The list in a JSON answer, or None. Some models talk before and after it."""
    start, end = text.find("{"), text.rfind("}")
    try:
        found = json.loads(text[start : end + 1])[key]
    except (ValueError, KeyError, TypeError):
        return None
    return found if isinstance(found, list) and all(isinstance(r, dict) for r in found) else None


def together(jobs, cache):
    """JOBS are (label, command, prompt). Returns (label, findings) and what could not be read."""
    failed = []

    def run(job):
        label, command, prompt = job
        try:
            return label, rows(ask(command, prompt, cache, lambda t: rows(t) is not None))
        except (ValueError, OSError) as err:
            failed.append(f"{label[0]}, {label[1]}: {err}")
            return label, []

    with ThreadPoolExecutor(AT_ONCE) as pool:
        return list(pool.map(run, jobs)), failed
