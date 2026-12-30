"""Number the notes of a chapter and mark their places in its text.

Each row of notes.tsv has one of three kinds. A `foot` gives the source for the
claim just before its number. An `aside` explains something and stands beside or
after the words it explains, without a number. An `end` supports a stretch of the
chapter and stands in the list of sources after the text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .common import require
from .galley import PIN, SUP

LINK = re.compile(r"\[\[[^|\]]+\|([^\]]+)\]\]")


def reading(raw):
    """The words a reader sees, and for each letter the place just after it in the source."""
    out, ends, i = [], [], 0
    while i < len(raw):
        if m := LINK.match(raw, i):
            name = m[1].replace("*", "")
            out.append(name)
            # A number never splits a linked name.
            ends += [None] * (len(name) - 1) + [m.end()]
            i = m.end()
            continue
        i += 1
        if raw[i - 1] != "*":
            out.append(raw[i - 1])
            ends.append(i)
    return "".join(out), ends


@dataclass
class Mark:
    n: int
    block: int
    kind: str
    text: str
    ref: str


def number(section):
    """The notes in reading order, and the text of each block that carries one.

    A footnote has its number. An explanation has an unseen pin, and counts apart.
    """
    texts = {
        i: reading(b.value[0]) for i, b in enumerate(section.blocks) if b.kind in ("body", "event")
    }
    found = []
    for i, (kind, at) in section.places.items():
        if kind == "end":
            continue
        hits = [(b, t.index(at)) for b, (t, _) in texts.items() if at in t]
        require(
            len(hits) == 1 and texts[hits[0][0]][0].count(at) == 1,
            f"A note in {section.key} needs one place, not {len(hits)}: {at!r}",
        )
        b, start = hits[0]
        end = texts[b][1][start + len(at) - 1]
        require(end is not None, f"A number falls inside a name in {section.key}: {at!r}")
        found.append((b, end, kind, i))
    found.sort()
    require(len({f[:2] for f in found}) == len(found), f"Two notes at one place in {section.key}")
    marks, copy = [], {}
    count = {"foot": 0, "aside": 0}
    for b, _, kind, i in found:
        _, text, ref = section.notes[i]
        count[kind] += 1
        marks.append(Mark(count[kind], b, kind, text, ref))
    for m, (b, end, kind, _) in reversed(list(zip(marks, found, strict=True))):
        raw = copy.get(b, section.blocks[b].value[0])
        a, z = SUP if kind == "foot" else PIN
        copy[b] = raw[:end] + a + str(m.n) + z + raw[end:]
    return marks, copy
