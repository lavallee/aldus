"""The running text: paragraphs broken into lines, ready for the page maker."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from statistics import median

from reportlab.pdfbase.pdfmetrics import stringWidth as length

from . import galley as g
from . import rag
from .common import require
from .sheet import MUTED, W

COL = (W - 18) / 2
COLS = (0, W - COL)
SIZE, LEAD, GAP = 10, 13.3, 8


class Lines:
    """Chosen line breaks, kept beside the book so that unchanged copy sets at once."""

    def __init__(self, path):
        self.path = path
        self.plans = json.loads(path.read_text()) if path.is_file() else {}
        self.fresh = False

    def get(self, key, tokens, width):
        if key not in self.plans:
            self.plans[key] = [list(row) for row in rag.choose(tokens, width)]
            self.fresh = True
        return self.plans[key]

    def save(self, used):
        if self.fresh:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            kept = {k: self.plans[k] for k in sorted(used) if k in self.plans}
            self.path.write_text(json.dumps(kept, separators=(",", ":")) + "\n")


class Text:
    """The paragraphs of a book in lines, and a record of where each was printed."""

    def __init__(self, book):
        self.book = book
        self.plans = Lines(book.work / "lines.json")
        self.stats = {}
        self.lines = {}
        self.locations = []
        self.overlays = []
        self.again = set()  # lines set a second time, around an explanation

    def paragraph(self, copy, width, kind, *, indent=0):
        tokens = g.words(self.book.spans(copy), SIZE, indent=indent)
        key = g.identity(g.request(tokens, width))
        if key not in self.lines:
            rows = g.shape(tokens, self.plans.get(key, tokens, width))
            plain = g.shape(tokens, g.baseline(tokens, width))
            require(max(r.width for r in rows) <= width + 0.05, "Column overrun: " + rows[0].text)
            self.lines[key] = rows
            self.stats[key] = {
                "kind": kind,
                "width": width,
                "indent": indent,
                "size": SIZE,
                "lead": LEAD,
                "words": sum(len(r.text.split()) for r in rows),
                "lines": len(rows),
                "before": round(100 * g.spread(plain, width), 3),
                "after": round(100 * g.spread(rows, width), 3),
                "ending": round(rows[-1].width / width, 4),
                "last_words": len(rows[-1].text.split()),
            }
        return key

    def depth(self, key):
        return len(self.lines[key]) * self.stats[key]["lead"] if key else 0

    def print(self, sheet, key, x, y, start=0, stop=None):
        if not key:
            return y
        for j, row in enumerate(self.lines[key][start:stop], start):
            row.draw(sheet, x, y, self.book.home, self.stats[key].get("tone", 0))
            self.locations.append(
                [sheet.n, key, j, x + row.words[0].indent, round(y + row.size, 3), row.text]
            )
            y += self.stats[key]["lead"]
        return y

    def summary(self):
        """Count the lines, after making sure that each was printed once."""
        printed = {k for _, k, *_ in self.locations}
        # Settings that were only tried, for notes and captions, drop out here.
        self.stats = {k: v for k, v in self.stats.items() if k in printed or not v.get("free")}
        stats = {k: v for k, v in self.stats.items() if not v.get("free")}
        rows = {(k, i) for _, k, i, *_ in self.locations if k in stats}
        wanted = {(k, i) for k, v in stats.items() for i in range(v["lines"])} - self.again
        require(rows == wanted, f"Missing lines {wanted - rows}")
        self.plans.save(stats)
        long = [d for d in stats.values() if d["lines"] >= 4]
        return {
            "paragraphs": len(stats),
            "words": sum(d["words"] for d in stats.values()),
            "lines": len(self.locations),
            # The difference between the longest and shortest line, as a percentage of the column.
            "ordinary_edge": round(median(d["before"] for d in long), 2) if long else None,
            "chosen_edge": round(median(d["after"] for d in long), 2) if long else None,
            "short_endings": sum(
                d["lines"] > 1 and (d["ending"] < 0.25 or d["last_words"] < 2) for d in stats.values()
            ),
        }


@dataclass
class Unit:
    kind: str
    value: object
    h: float
    gap: float = GAP
    wide: bool = False
    # Cost of breaking after this item, None for a forbidden break.
    cut: float | None = 0
    people: set = field(default_factory=set)
    keys: tuple = ()
    source: int = -1  # index of the first line of its paragraph


def copy_units(text, block):
    """A paragraph as separate lines. A dated one carries its date above the first."""
    copy, date = block.value
    key = text.paragraph(copy, COL, block.kind, indent=SIZE if block.indent else 0)
    rows = text.lines[key]
    named = {w.person for row in rows for w in row.words}
    for i, r in enumerate(rows):
        people = {w.person for w in r.words if w.person}
        if i == 0:
            people.update(set(block.usage) - named)
        cut = 0
        if i + 1 < len(rows):
            cut = 6 if re.search(r"[.!?][”’]?\d{0,2}$", r.text) else 10
            if i == 0 or i == len(rows) - 2:
                cut = None
        meta = date if date and not i else None
        yield Unit(
            "line", (key, i, meta), LEAD + (17 if meta else 0), 0 if i else GAP, cut=cut, people=people
        )


def fitted(x, face, ideal, width):
    """The size at which a line of type fits its measure, up to the ideal."""
    return min(ideal, (width - 0.1) / length(x, face, 1))


def passage(blocks):
    """Indent each paragraph that follows another. Floating pictures do not interrupt."""
    prior = False
    for b in blocks:
        if b.kind in ("body", "event"):
            b.indent = prior and b.kind == "body"
            prior = True
        elif b.kind in ("chapter", "heading", "turn", "verse", "call"):
            prior = False


def shade(sh, x, y, width, h, gray=0.935):
    left, bottom, *_ = sh.rect(x, y, width, h)
    c = sh.canvas
    c.saveState()
    c.setFillGray(gray)
    c.rect(left, bottom, width, h, fill=1, stroke=0)
    c.restoreState()


def draw(text, sh, unit, x, y):
    """One line of a paragraph, with its date where it opens an entry."""
    key, i, date = unit.value
    if date:
        sh.text(x, y + 10.4, date, "Label", 10.4, MUTED)
        y += 17
    text.print(sh, key, x, y, i, i + 1)
