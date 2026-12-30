"""Cold readings of a chapter, and what the writer decided about each finding.

A reader is given the chapter in stages and is never sent what comes later, because a model asked
to pretend that it has not read something goes on knowing it. Code checks that every finding quotes
words that are really there.
"""

from __future__ import annotations

import csv
import hashlib

from ..common import require
from . import ask
from .copy import parse, plain, sentences, shown

STAGES = 4
COLUMNS = ("id", "paragraph", "readers", "kinds", "quote", "fault", "fix", "decision", "reason")
SENSE = {
    "who": "a person arrives, or comes back after a gap, and the reader cannot tell who they are",
    "assumed": "an event, a place, a law or a term is mentioned as if the reader already knew it",
    "which": "the words fit more than one thing and the reader has to work out which is meant",
    "literal": "taken at its word, the sentence says something untrue or odd",
    "jump": "the text turns to a new time, place or subject and nothing says how it follows",
    "why": "something is done or decided, and the reader needs a reason that has not been given",
}
SHAPE = {
    "promise": "the opening leads the reader to expect something that comes late, thin or never",
    "buried": "a turning point or a serious consequence passes in a clause, when the reader needed "
    "to stop on it",
    "irony": "the facts on the page carry a contradiction or a consequence that the text walks past",
    "weight": "a detail takes more room than it earns",
    "repeat": "the reader is told the same thing twice",
    "obvious": "the text explains what an intelligent reader already knows or would supply",
    "connected": "a link is made between two events that a coincidence of date or place cannot bear",
    "conflict": "two places in the text disagree",
    "ending": "the last paragraph sums up, moralizes or reaches past what the chapter has told",
}
FACTS = {
    "wrong": "the sources contradict it",
    "beyond": "it goes further than the sources do: a stronger verb, a wider claim, a cause, a "
    "motive, a feeling, an order of events or a certainty that they do not give",
    "source": "the right fact, credited to the wrong person or document",
    "omitted": "the sources hold something, left out here, that would make a fair reader take the "
    "sentence differently, such as another account that disagrees",
}
ANSWER = (
    'Answer with JSON only: {"findings": [{"paragraph": 1, "quote": "exact words copied from that '
    'paragraph, no longer than needed", "kind": "one of the kinds", "fault": "what goes wrong for '
    'the reader, in one sentence", "fix": "the smallest change, keeping every fact"}]}. Report '
    "fewer findings, or none, if fewer are real."
)


def listed(kinds):
    return "\n".join(f"- {k}: {v}" for k, v in kinds.items())


def sense(copy, reader, first, last):
    return f"""You are reading a chapter of family history in order. You have it from the beginning \
to paragraph {last}. More follows, which you have not seen. Use no files or tools.

The reader is: {reader}

Go through paragraphs {first} to {last} one sentence at a time. At each sentence you know only what \
came before it on the page. Say to yourself what it literally states, then what the writer must have \
meant. Record each place where the two differ, or where this reader would stop:
{listed(SENSE)}

Do not report preferences of style, a question the text has raised on purpose, or anything the \
reader can work out from the page so far. {ANSWER}

<chapter>
{copy.page(last)}
</chapter>"""


def shape(copy, reader, plan):
    point = f"\nThe chapter should leave them with this: {plan['point']}\n" if plan else ""
    return f"""You are the editor of a complete chapter of family history, reading it for its shape. \
Use no files or tools.

The reader is: {reader}
{point}
First, for yourself, list what the opening tells the reader to expect and where each thing is \
delivered. List each point where a life changes direction and how much room it gets. Then report \
these faults:
{listed(SHAPE)}

Do not report preferences of style or ask for new subjects. {ANSWER}

<chapter>
{copy.page()}
</chapter>"""


def facts(copy, sources, lines=()):
    only = "\n".join(f"- ({n}) {s}" for n, s in lines)
    only = f"\nCheck only these sentences:\n{only}\n" if lines else ""
    return f"""Check a chapter of family history against its sources before it is printed. Use no \
files or tools.

Go through it one statement at a time and find the words in the sources that support it. Report \
these faults:
{listed(FACTS)}

A plain inference, arithmetic from the sources and common knowledge of the period are not faults. \
Neither is leaving something out, unless it changes how a statement should be taken. In the fault, \
name the source and quote it. Do not report wording. {ANSWER}
{only}
<chapter>
{copy.page(notes=True)}
</chapter>

<sources>
{shown(sources.values())}
</sources>"""


def fits(copy, reader, lines):
    changed = "\n".join(f"- ({n}) {s}" for n, s in lines)
    return f"""A finished chapter of family history has been corrected. Read it all once, then look \
only at the corrected sentences listed below. Use no files or tools.

The reader is: {reader}

Report only faults that a correction brought in or left behind: a word that now points at the wrong \
thing, a contradiction with another paragraph, a reason or a step that went missing, a sentence that \
no longer follows from the one before it, something now said twice, a mistake in grammar. {ANSWER}

<corrected>
{changed}
</corrected>

<chapter>
{copy.page()}
</chapter>"""


def stages(copy, count=STAGES):
    """Stretches of about equal length, cut between paragraphs."""
    rows = [p for p in copy.paragraphs if p.kind != "note"]
    total, cuts, start, run = sum(len(p.text.split()) for p in rows), [], 1, 0
    for p in rows:
        run += len(p.text.split())
        if run >= total * (len(cuts) + 1) / count or p is rows[-1]:
            cuts.append((start, p.n))
            start = p.n + 1
    return cuts


def locate(copy, row):
    """The paragraph and sentence that a finding quotes, trying the paragraph it names first."""
    quote = plain(row.get("quote", "")).strip(" .…")
    if not quote:
        return None
    named = str(row.get("paragraph", ""))
    for p in sorted(copy.paragraphs, key=lambda p: str(p.n) != named):
        for s in sentences(p.text):
            if quote in plain(s):
                return p.n, s
        if quote in plain(p.text):  # it runs over the end of a sentence
            return p.n, str(row["quote"])
    return None


def merge(copy, answers):
    """One row for each sentence, since a sentence is what gets mended. Agreement comes first."""
    kept, lost = {}, 0
    for (reader, _), found in answers:
        for row in found:
            if spot := locate(copy, row):
                kept.setdefault(spot, []).append(
                    {"reader": reader, **{k: str(row.get(k, "")) for k in ("kind", "fault", "fix")}}
                )
            else:
                lost += 1
    out = []
    for (n, quote), notes in kept.items():
        names = sorted({x["reader"] for x in notes})
        kinds = "+".join(sorted({x["kind"] for x in notes}))
        told = [" / ".join(dict.fromkeys(x[k] for x in notes)) for k in ("fault", "fix")]
        out.append(
            dict(paragraph=n, readers="+".join(names), kinds=kinds, quote=quote)
            | dict(zip(("fault", "fix"), told, strict=True))
        )
    out.sort(key=lambda r: (-r["readers"].count("+"), r["paragraph"]))
    return [{"id": i, **r} for i, r in enumerate(out, 1)], lost


# What has been read, and what was decided.
def shelf(folder, chapter):
    return folder / "readings" / chapter.stem


def rows(path):
    with path.open(newline="", encoding="utf8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def waiting(folder, chapter):
    """Findings that no one has answered."""
    return [
        f"{path.name}, {r['id']}"
        for path in sorted(shelf(folder, chapter).glob("*.tsv"))
        for r in rows(path)
        if r["decision"] not in ("take", "leave") or not r["reason"]
    ]


def last_read(folder, chapter):
    past = sorted(shelf(folder, chapter).glob("*.md"))
    return past[-1] if past else None


def save(folder, chapter, raw, found):
    place = shelf(folder, chapter)
    place.mkdir(parents=True, exist_ok=True)
    name = f"{len(list(place.glob('*.md'))) + 1:02}-{hashlib.sha256(raw.encode()).hexdigest()[:8]}"
    (place / f"{name}.md").write_text(raw, encoding="utf8")
    with (place / f"{name}.tsv").open("w", newline="", encoding="utf8") as f:
        table = csv.DictWriter(f, COLUMNS, delimiter="\t", lineterminator="\n", restval="")
        table.writeheader()
        table.writerows(found)
    return place / f"{name}.tsv"


def changed(old, new):
    """The sentences of NEW that OLD does not have. Moving one is not a correction."""
    before = {plain(s) for p in old.paragraphs for s in sentences(p.text)}
    return [(p.n, s) for p in new.paragraphs for s in sentences(p.text) if plain(s) not in before]


def read(folder, chapter, plan, sources, readers, only_changes=False):
    """Read a chapter, or what changed in it since the last time. Returns the file of findings."""
    require(readers, "writing.yaml names no readers")
    raw = chapter.read_text(encoding="utf8")
    copy, reader = parse(folder, chapter), plan["reader"]
    if open_rows := waiting(folder, chapter):
        raise ValueError(
            f"{len(open_rows)} findings have no decision, starting with {open_rows[0]}. Write take "
            "or leave beside each, with a reason, before you ask again"
        )
    past = last_read(folder, chapter)
    if past and past.read_text(encoding="utf8") == raw:
        raise ValueError(f"Nothing has changed since {past.name} was read")
    jobs = []
    if only_changes:
        require(past, "This chapter has not been read yet. Leave out --changes")
        lines = changed(parse(folder, chapter, past.read_text(encoding="utf8")), copy)
        require(lines, "No sentence has changed since the last reading")
        for name, command in readers.items():
            jobs.append(((name, "fit"), command, fits(copy, reader, lines)))
            if sources:
                jobs.append(((name, "facts"), command, facts(copy, sources, lines)))
    else:
        for name, command in readers.items():
            jobs.append(((name, "shape"), command, shape(copy, reader, plan)))
            jobs += [
                ((name, f"sense to {b}"), command, sense(copy, reader, a, b)) for a, b in stages(copy)
            ]
            if sources:
                jobs.append(((name, "facts"), command, facts(copy, sources)))
    answers, failed = ask.together(jobs, folder / ".aldus/calls")
    # A reading with a part missing is not saved as if it were whole. The answers are kept.
    require(not failed, "Not read:\n  " + "\n  ".join(failed) + "\n  Run it again to go on")
    found, lost = merge(copy, answers)
    return save(folder, chapter, raw, found), found, lost
