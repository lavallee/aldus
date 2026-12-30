"""The steps in making a book.

aldus new FOLDER      start a book with a small working example
aldus build FOLDER    set the book, check the PDF and put it in FOLDER/out
aldus share FOLDER    a smaller PDF for the screen
aldus ebook FOLDER    an EPUB
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from . import __version__
from .common import require, write

STARTER = Path(__file__).with_name("starter")


def new(folder):
    require(not folder.exists() or not any(folder.iterdir()), f"{folder} already has files in it")
    shutil.copytree(STARTER, folder, dirs_exist_ok=True)
    print(f"A new book in {folder}. Next: aldus build {folder}")


def build(folder, check=True):
    """Set the book, read it back, and only then put it in place of the last one."""
    from .bound import edition

    require((folder / "book.yaml").is_file(), f"{folder} has no book.yaml")
    made = edition(folder)
    out = folder / "out"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as work:
        path = Path(work) / (made.book.file + ".pdf")
        report = made.render(path)
        if check:
            from .checks import verify

            found = verify(made, path, report)
            write(path.parent / "checks.json", found)
        for file in Path(work).iterdir():
            file.replace(out / file.name)
    if check:
        print(json.dumps(found))
    print(f"{len(made.pages)} pages in {out / path.name}" + ("" if check else ", not checked"))
    return out / path.name


def share(folder, dpi=220):
    from .share import share as smaller

    source = printed(folder)
    print(json.dumps(smaller(source, source.with_name(source.stem + "-screen.pdf"), dpi)))


def printed(folder):
    from .book import Book

    source = folder / "out" / (Book(folder).file + ".pdf")
    require(source.is_file(), f"Run aldus build {folder} first")
    return source


def ebook(folder):
    from .epub import write_book

    path = write_book(folder, printed(folder))
    print(f"{path}, {path.stat().st_size / 1e6:.1f} MB")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="aldus", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--version", action="version", version=f"aldus {__version__}")
    steps = parser.add_subparsers(dest="step", required=True)
    for name in ("new", "build", "share", "ebook"):
        step = steps.add_parser(name)
        step.add_argument("folder", type=Path)
        if name == "build":
            step.add_argument("--no-check", action="store_true", help="skip the checks on the PDF")
        if name == "share":
            step.add_argument("--dpi", type=int, default=220)
    args = parser.parse_args(argv)
    try:
        if args.step == "build":
            build(args.folder, not args.no_check)
        elif args.step == "share":
            share(args.folder, args.dpi)
        else:
            {"new": new, "ebook": ebook}[args.step](args.folder)
    except (ValueError, OSError) as err:
        print(f"aldus: {err}", *getattr(err, "__notes__", ()), sep="\n  ", file=sys.stderr)
        return 1
    return 0
