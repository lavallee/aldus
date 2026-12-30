"""Words, and lines of words, measured in the faces of the book.

A line plan is a list of breaks and small spacing adjustments for one paragraph.
It is keyed to the words, their measured widths and the column, so a changed word
gets a new plan. Nothing here changes the copy.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby

from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont

from .common import FONTS, require
from .sheet import PAPER, fonts

SIZE = 10
KIN = "Relative"
KIN_FACE = "SourceSerif4Caption-SemiboldIt.ttf"
# The number of a note, raised after the words it supports. The private characters
# carry it through the family markup.
SUP = ("\ue010", "\ue011")
RAISED = re.compile(SUP[0] + r"(\d+)" + SUP[1])
SMALL, RISE = 0.64, 0.36
# The place of an explanation set beside the text. It takes no room and does not print.
PIN = ("\ue012", "\ue013")
PINNED = re.compile(PIN[0] + r"(\d+)" + PIN[1])


def register():
    fonts()
    if KIN not in fm.getRegisteredFontNames():
        fm.registerFont(TTFont(KIN, str(FONTS / KIN_FACE)))


@dataclass(frozen=True)
class Word:
    text: str
    runs: tuple
    width: float
    size: float = SIZE
    person: str | None = None
    indent: float = 0
    base: str = "Body"


def advance(text, face, size):
    if face == "Pin":
        return 0
    if face == "Sup":
        # Every figure takes the same room, so a new number leaves the lines alone.
        return len(text) * fm.stringWidth("0", "Label", size * SMALL) + size * 0.05
    return fm.stringWidth(text.replace("\xa0", " "), face, size)


def words(spans, size=SIZE, *, indent=0, faces=None):
    """Keep marked names, dates and common place names together."""
    pieces = []
    for s in spans:
        if "face" in s:
            pieces.append((s["text"], s["face"], None))
        elif "id" in s:
            name = "Ancestor" if s["kind"] == "line" else KIN
            pieces.append((s["text"].replace(" ", "\xa0"), name, s["id"]))
        else:
            for i, part in enumerate(s["text"].split("*")):
                if part:
                    pieces.append((part, "Em" if i % 2 else "Body", None))
    if any(SUP[0] in part for part, _, _ in pieces):
        pieces = [
            (bit, "Sup" if i % 2 else font, None if i % 2 else pid)
            for part, font, pid in pieces
            for i, bit in enumerate(RAISED.split(part))
            if bit
        ]
    if any(PIN[0] in part for part, _, _ in pieces):
        pieces = [
            (bit, "Pin" if i % 2 else font, None if i % 2 else pid)
            for part, font, pid in pieces
            for i, bit in enumerate(PINNED.split(part))
            if bit
        ]
    if faces:
        pieces = [(part, faces.get(font, font), pid) for part, font, pid in pieces]
    base = faces["Body"] if faces else "Body"
    chars = [(c, font, pid) for part, font, pid in pieces for c in part]
    plain = "".join(c for c, _, _ in chars)
    for m in re.finditer(
        r"\b(?:(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}|New [A-Z]\w+|Mr\. [A-Z]\w+|\d+ (?:acres?|pounds?|shillings?|years?))\b",
        plain,
    ):
        for i in range(m.start(), m.end()):
            if chars[i][0] == " ":
                chars[i] = ("\xa0", *chars[i][1:])
    result = []
    for space, seq in groupby(chars, key=lambda item: item[0] == " "):
        if space:
            continue
        seq = list(seq)
        person = next((k for _, _, k in seq if k), None)
        runs = tuple(
            ("".join(c for c, _, _ in g), f) for f, g in groupby(seq, key=lambda item: item[1])
        )
        value = "".join(v for v, f in runs if f != "Pin")
        width = sum(advance(t, f, size) for t, f in runs)
        # An indent consumes measure before the first word. It must be
        # present in the break request, but outside the word's link rectangle.
        inset = 0 if result else indent
        result.append(Word(value, runs, width + inset, size, person, inset, base))
    return result


def request(tokens, width):
    def shown(w):
        return "".join("0" * len(t) if f == "Sup" else t for t, f in w.runs if f != "Pin")

    return {
        "words": [shown(w) for w in tokens],
        "widths": [round(w.width, 5) for w in tokens],
        "gap": round(fm.stringWidth(" ", "Body", tokens[0].size), 5),
        "width": int(width) if width == int(width) else round(width, 5),
        "size": tokens[0].size,
    }


def identity(query):
    return sha256(json.dumps(query, sort_keys=True).encode()).hexdigest()[:20]


def greedy(tokens, width):
    """Ordinary D-style wrapping with marked names protected."""
    gap = fm.stringWidth(" ", "Body", tokens[0].size)
    group = []
    for w in tokens:
        if group and sum(a.width + gap for a in group) + w.width > width:
            yield [len(group), 0]
            group = []
        group.append(w)
    if group:
        yield [len(group), 0]


@dataclass
class Line:
    words: list
    tracking: int

    @property
    def text(self):
        return " ".join(t.text for t in self.words).replace("\xa0", " ")

    @property
    def size(self):
        return self.words[0].size

    @property
    def extra(self):
        return self.size * self.tracking / 1000

    @property
    def space(self):
        return fm.stringWidth(" ", self.words[0].base, self.size) * (1 + self.tracking / 100)

    @property
    def width(self):
        return (
            sum(t.width for t in self.words)
            + (len(self.words) - 1) * self.space
            + (len(self.text) - 1) * self.extra
        )

    def draw(self, sh, x, y, targets=None, tone=0):
        """A TrueType subset in ReportLab ignores PDF Tw. Apply it on the spaces only."""
        c = sh.canvas
        c.saveState()
        c.setFillGray(tone)
        base = self.words[0].base
        x += self.words[0].indent
        text = c.beginText(sh.x + x, PAPER[1] - y - self.size)
        text.setFont(base, self.size)
        cursor = x
        for i, word in enumerate(self.words):
            if i:
                text.setFont(base, self.size)
                text.setCharSpace(self.extra + self.space - fm.stringWidth(" ", base, self.size))
                text.textOut(" ")
                cursor += self.space + self.extra
            advance = word.width - word.indent + self.extra * len(word.text)
            if targets and word.person in targets:
                sh.link(cursor, y, advance - self.extra, self.size * 1.2, targets[word.person])
            cursor += advance
            text.setCharSpace(self.extra)
            for run, face in word.runs:
                if face == "Pin":
                    continue
                if face == "Sup":
                    text.setFont("Label", self.size * SMALL)
                    text.setRise(self.size * RISE)
                    text.textOut(run)
                    text.setRise(0)
                    continue
                text.setFont(face, self.size)
                text.textOut(run.replace("\xa0", " "))
        text.setCharSpace(0)
        c.drawText(text)
        c.restoreState()


def shape(tokens, plan):
    start = 0
    result = []
    for count, t in plan:
        require(
            isinstance(count, int)
            and 0 < count <= len(tokens) - start
            and isinstance(t, int)
            and abs(t) <= 20,
            "Invalid line data",
        )
        result.append(Line(tokens[start : start + count], t))
        start += count
    require(start == len(tokens), "Missing words in the line plan")
    return result


def spread(rows, width):
    ends = [r.width for r in rows[:-1]]
    return (max(ends) - min(ends)) / width if ends else 0


def baseline(tokens, width):
    plan = list(greedy(tokens, width))
    if len(plan) > 1 and plan[-1][0] == 1 and plan[-2][0] >= 3 and tokens[-1].text.count("\xa0") == 0:
        pair = Line(tokens[-2:], 0)
        if pair.width <= width:
            plan[-2][0] -= 1
            plan[-1][0] += 1
    return plan
