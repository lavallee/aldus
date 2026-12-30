"""The steps in making a book.

aldus new FOLDER      start a book with a small working example
aldus build FOLDER    set the book, check the PDF and put it in FOLDER/out
aldus share FOLDER    a smaller PDF for the screen
aldus ebook FOLDER    an EPUB

The steps in writing one. `aldus guide` explains them.

aldus plan FOLDER CHAPTER     start the plan of a chapter
aldus draft FOLDER CHAPTER    ask your model for a first draft
aldus review FOLDER           check the text against its sources and plans
aldus read FOLDER CHAPTER     ask your readers where the text loses them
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
GUIDE = Path(__file__).with_name("GUIDE.md")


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


def guide():
    print(GUIDE.read_text(encoding="utf8"))


def plan(folder, name, propose=False):
    from .writing import ask, copy, draft
    from .writing import plan as plans

    chapter = copy.named(folder, name, new=True)
    if propose:
        writer, _ = ask.settings(folder)
        require(writer, "writing.yaml names no writer")
        about = "Nothing has been written yet."
        if chapter.is_file():
            about = "The chapter as it stands:\n" + copy.parse(folder, chapter).page()
        path = draft.propose(folder, chapter, copy.sources(folder), writer, about)
    else:
        path = plans.start(folder, chapter)
    print(f"{path}. Correct it, then write.")


def draft(folder, name):
    from .book import load, people
    from .writing import ask, copy
    from .writing import draft as drafts
    from .writing import plan as plans

    chapter = copy.named(folder, name, new=True)
    settled = plans.read(folder, chapter, needed=True)
    writer, _ = ask.settings(folder)
    require(writer, "writing.yaml names no writer")
    family = people(load(folder / "people.yaml", needed=True))
    path = drafts.draft(folder, chapter.stem, settled, copy.sources(folder), writer, family)
    print(f"{path}. Your chapter has not changed.")


def review(folder, name=None):
    """Free checks. A stop makes the command fail, so it can guard a commit."""
    from .book import load
    from .writing import copy
    from .writing import plan as plans
    from .writing.review import review as check

    people, records, sources = (
        load(folder / "people.yaml"),
        load(folder / "records.yaml"),
        copy.sources(folder),
    )
    typed = " ".join(str(v) for r in records.values() for v in (r, *(r.get("passages") or [])))
    bad = 0
    for path in [copy.named(folder, name)] if name else copy.chapters(folder):
        text = copy.parse(folder, path)
        stops, looks = check(text, plans.read(folder, path), sources, people, typed)
        bad += len(stops)
        print(f"\n{path.name}: {len(stops)} to settle, {len(looks)} to look at")
        for mark, rows in (("STOP", stops), ("look", looks)):
            for n, what in rows:
                print(f"  {mark} {f'({n})' if n else '   '} {what}")
    return int(bool(bad))


def read(folder, name, changes=False):
    from .writing import ask, copy
    from .writing import plan as plans
    from .writing import read as readings

    chapter = copy.named(folder, name)
    settled = plans.read(folder, chapter, needed=True)
    _, readers = ask.settings(folder)
    path, found, lost = readings.read(folder, chapter, settled, copy.sources(folder), readers, changes)
    for r in found:
        print(f"\n{r['id']}. ({r['paragraph']}) {r['readers']}, {r['kinds']}: {r['quote']}")
        print(f"   {r['fault']}\n   Suggested: {r['fix']}")
    if lost:
        print(f"\n{lost} findings quoted words that are not in the chapter, and were dropped.")
    told = f"{len(found)} findings. Write take or leave beside each, and why, in {path}"
    print("\n" + (told if found else "No findings."))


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
    steps.add_parser("guide")
    for name in ("plan", "draft", "review", "read"):
        step = steps.add_parser(name)
        step.add_argument("folder", type=Path)
        step.add_argument("chapter", nargs="?" if name == "review" else None)
        if name == "plan":
            step.add_argument("--propose", action="store_true", help="ask your model for one")
        if name == "read":
            step.add_argument(
                "--changes", action="store_true", help="only what changed since last time"
            )
    args = parser.parse_args(argv)
    try:
        if args.step == "guide":
            guide()
            return 0
        if args.step == "plan":
            plan(args.folder, args.chapter, args.propose)
            return 0
        if args.step == "draft":
            draft(args.folder, args.chapter)
            return 0
        if args.step == "review":
            return review(args.folder, args.chapter)
        if args.step == "read":
            read(args.folder, args.chapter, args.changes)
            return 0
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
