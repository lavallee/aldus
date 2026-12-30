"""The steps in writing a chapter, with a small program standing in for the model."""

import csv
import json
import sys

import pytest
import yaml

from aldus.cli import main
from aldus.writing import copy, read
from aldus.writing.review import ADDS, PATTERNS, figures

LEASE = """---
title: Lease of Low Farm, 1830
made: signed on the day
---
Amos Hale shall have the use of the Low Farm for twenty-one years.

## Notes
The rent was forty pounds. The term ended in 1851.
"""
TEXT = """# The lease | Low Farm | 1830

[[amos|Amos Hale]], a farmer, took Low Farm in 1830. He was to “have the use of the Low Farm” for years.

He paid forty pounds. His daughter [[ruth|Ruth]] was born there.

In 1851 the lease ran out. They left the farm.

Ruth married a miller.
"""
PLAN = {
    "reader": "A cousin",
    "point": "The lease ran out, so they left.",
    "promises": [{"says": "He was to", "keeps": "the lease ran out"}],
    "turns": [{"event": "the lease ran out", "cost": "They left the farm"}],
    "people": {"amos": "a farmer", "ruth": "His daughter"},
    "leave_out": ["the pig"],
}
MODEL = """
import json, pathlib, sys
text = sys.stdin.read()
log = pathlib.Path(sys.argv[1])
log.mkdir(exist_ok=True)
(log / f"{len(list(log.iterdir()))}-{hash(text)}.txt").write_text(text)
print("Certainly. " + pathlib.Path(sys.argv[2]).read_text())
"""


@pytest.fixture
def lease(hale, tmp_path):
    for name, text in {
        "sources/lease.md": LEASE,
        "chapters/02-lease.md": TEXT,
        "plans/02-lease.yaml": yaml.safe_dump(PLAN),
    }.items():
        (hale / name).parent.mkdir(exist_ok=True)
        (hale / name).write_text(text)
    (tmp_path / "model.py").write_text(MODEL)
    return hale


def answers(folder, text):
    """Let the model give this answer. Returns the folder of the questions it was asked."""
    home = folder.parent
    (home / "answer").write_text(text if isinstance(text, str) else json.dumps({"findings": text}))
    command = f"{sys.executable} {home / 'model.py'} {home / 'asked'} {home / 'answer'}"
    spec = {"writer": command, "readers": {"one": command, "two": command + " "}}
    (folder / "writing.yaml").write_text(yaml.safe_dump(spec))
    return home / "asked"


def edit(folder, old, new, name="chapters/02-lease.md"):
    path = folder / name
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new))


def finding(quote="He paid forty pounds.", n=2):
    return {"paragraph": n, "quote": quote, "kind": "why", "fault": "For what?", "fix": "Say so."}


@pytest.mark.parametrize("rule", PATTERNS, ids=lambda r: r.name)
def test_each_pattern_catches_one_sentence_and_spares_another(rule):
    assert rule.find.search(rule.catches)
    assert not rule.find.search(rule.spares)


def test_too_is_questioned_only_when_it_adds():
    assert ADDS.search("He too was a miller.") and ADDS.search("She went, too.")
    assert not ADDS.search("It climbed too steeply.")


def test_numbers_are_the_same_in_words_and_digits():
    assert figures("twenty-one years, forty pounds and 1,200 acres") == {"21", "40", "1200"}


def test_a_sound_chapter_passes(lease, capsys):
    assert main(["review", str(lease), "02-lease"]) in (None, 0)
    assert "0 to settle, 0 to look at" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("have the use of the Low Farm", "have the run of the Low Farm", "No source has these words"),
        ("forty pounds", "fifty pounds", "No source gives this number: 50"),
        ("In 1851 the lease ran out.", "In 1830 they gave it up.", "never kept"),
        (", a farmer,", "", "amos arrives before"),
        ("They left the farm.", "It was a wet year.", "without what it cost"),
        ("a miller.", "a miller. She kept the pig.", "The plan leaves this out"),
    ],
)
def test_review_finds(lease, capsys, old, new, said):
    edit(lease, old, new)
    main(["review", str(lease), "02-lease"])
    assert said in capsys.readouterr().out


def test_a_reader_is_never_sent_what_comes_later(lease):
    asked = answers(lease, [])
    assert not main(["read", str(lease), "lease"])
    staged = [t for t in (p.read_text() for p in asked.iterdir()) if "More follows" in t]
    assert len(staged) == 2 * len(read.stages(copy.parse(lease, copy.named(lease, "lease"))))
    for text in staged:
        last = int(text.split("to paragraph ")[1].split(".")[0])
        assert f"({last}) " in text and f"({last + 1}) " not in text
    assert any("married a miller" not in t for t in staged)


def test_findings_are_located_joined_and_have_to_be_answered(lease, capsys):
    answers(lease, [finding(), finding("words that are not there")])
    assert not main(["read", str(lease), "lease"])
    assert "were dropped" in capsys.readouterr().out
    (table,) = (lease / "readings/02-lease").glob("*.tsv")
    (row,) = read.rows(table)
    assert row["readers"] == "one+two" and row["paragraph"] == "2"

    edit(lease, "He paid forty pounds.", "He paid forty pounds in rent.")
    assert main(["read", str(lease), "lease", "--changes"])
    assert "no decision" in capsys.readouterr().err

    row |= {"decision": "take", "reason": "It was the rent."}
    with table.open("w", newline="") as f:
        out = csv.DictWriter(f, read.COLUMNS, delimiter="\t")
        out.writeheader()
        out.writerow(row)
    asked = answers(lease, [])
    for old in asked.iterdir():
        old.unlink()
    assert not main(["read", str(lease), "lease", "--changes"])
    for text in (p.read_text() for p in asked.iterdir()):
        assert "- (2) He paid forty pounds in rent." in text and "- (1)" not in text


def test_a_reader_that_fails_leaves_nothing_behind(lease, capsys):
    answers(lease, "I would rather not.")
    assert main(["read", str(lease), "lease"])
    assert "Not read" in capsys.readouterr().err
    assert not (lease / "readings").exists()


def test_a_plan_and_a_draft_never_replace_yours(lease, capsys):
    answers(lease, "```yaml\nreader: A cousin\npoint: They left.\n```")
    assert main(["plan", str(lease), "lease", "--propose"])
    assert "yours to edit" in capsys.readouterr().err
    assert not main(["plan", str(lease), "03-mill", "--propose"])
    assert yaml.safe_load((lease / "plans/03-mill.yaml").read_text())["point"] == "They left."
    before = (lease / "chapters/02-lease.md").read_text()
    answers(lease, "# The lease\n\nAmos took it.")
    assert not main(["draft", str(lease), "lease"])
    assert (lease / "drafts/02-lease-1.md").read_text() == "# The lease\n\nAmos took it.\n"
    assert (lease / "chapters/02-lease.md").read_text() == before


def test_the_guide_is_in_the_package(capsys):
    assert not main(["guide"])
    assert "Writing a chapter" in capsys.readouterr().out
