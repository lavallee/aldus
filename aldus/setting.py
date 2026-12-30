"""Set headings, captions and notes: the small type around the reading columns.

The body text has its own line breaks, from aldus.rag. Everything else is broken
here, with one search that accepts a different measure on every line. The same search
lets a paragraph give way to a note set into its outer edge.

Headings are kerned from a table read out of the fonts (tools/kerning.py), and
their lines are balanced, so a title never leaves one word on its own.
"""

from __future__ import annotations

import json
from functools import lru_cache
from hashlib import sha256
from itertools import pairwise

from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont

from . import galley as g
from .common import FONTS, require
from .sheet import INK, PAPER

SLATE = "#737877"  # titles of records and maps, a step lighter than the text
SANS = {"Body": "Sans", "Em": "SansIt", "Ancestor": "Label", g.KIN: "SansIt"}


def register():
    g.register()
    if "SansIt" not in fm.getRegisteredFontNames():
        fm.registerFont(TTFont("SansIt", str(FONTS / "SourceSans3-It.ttf")))


@lru_cache(None)
def table():
    return json.loads((FONTS / "kerning.json").read_text())


def kern(face, a, b):
    return table().get(face, {}).get(a + b, 0) / 1000


def length(text, face, size, track=0.0):
    pairs = sum(kern(face, a, b) for a, b in pairwise(text))
    return fm.stringWidth(text, face, size) + size * (pairs + track * max(0, len(text) - 1))


def kerned(sh, x, base, text, face, size, color=INK, anchor=0, link=None, track=0.0):
    """Draw one line of display type with its pair kerning. Returns the width."""
    wide = length(text, face, size, track)
    x -= anchor * wide
    # A round letter may hang a hair outside the column, so the stems line up.
    sh.rect(max(x, 0) if x > -1.5 else x, base - size, wide - 1.5, size)
    sh.colour(color)
    c = sh.canvas
    t = c.beginText(sh.x + x, PAPER[1] - base)
    t.setFont(face, size)
    # Letter space applies after a glyph, which is where the pair adjustment goes.
    # Neighbors with the same adjustment stay in one string.
    run, space = "", None
    for a, b in zip(text, text[1:] + "\0"):
        now = 0 if b == "\0" else round(size * (kern(face, a, b) + track), 4)
        if space is not None and now != space:
            t.setCharSpace(space)
            t.textOut(run)
            run = ""
        run, space = run + a, now
    t.setCharSpace(space or 0)
    t.textOut(run)
    t.setCharSpace(0)
    c.drawText(t)
    if link:
        sh.link(max(0, x), base - size * 0.88, wide - 1.5, size * 1.13, link)
    return wide


def balanced(text, face, size, width, track=0.0):
    """The fewest lines that fit, with their lengths as even as the words allow."""
    words = text.split(" ")
    n = len(words)

    @lru_cache(None)
    def best(i):
        if i == n:
            return 0, 0.0, ()
        found = None
        for j in range(i + 1, n + 1):
            line = " ".join(words[i:j])
            w = length(line, face, size, track)
            if w > width:
                break
            count, cost, rest = best(j)
            gap = ((width - w) / width) ** 2
            # A single short word at the end reads as a mistake.
            if j == n and i and (j - i == 1 or w < width * 0.3):
                gap += 0.6
            if words[j - 1].lower() in ("a", "an", "the", "of", "and", "in", "at", "to", "by", "for"):
                gap += 0.05
            item = (count + 1, cost + gap, (line, *rest))
            if found is None or item[:2] < found[:2]:
                found = item
        require(found is not None, "Word too long for its measure: " + words[i])
        return found

    return best(0)[2]


class Head:
    """A title of one or more balanced, kerned lines."""

    def __init__(self, text, face, size, lead, width, color=INK, track=0.0):
        self.rows = balanced(text.replace("*", ""), face, size, width, track)
        self.face, self.size, self.lead, self.color, self.track = face, size, lead, color, track
        self.h = lead * len(self.rows)

    def draw(self, sh, x, y, link=None):
        """Y is the top of the first line. Returns the bottom of the last."""
        for row in self.rows:
            kerned(
                sh, x, y + self.size * 0.86, row, self.face, self.size, self.color, 0, link, self.track
            )
            y += self.lead
        return y


WEAK = {"a", "an", "the", "of", "and", "in", "to", "mr.", "mrs.", "st.", "capt.", "dr."}


def broken(tokens, width_at):
    """Total-fit line breaks for ragged type. WIDTH_AT gives the measure of line i.

    Uses the fewest lines a plain setting needs, then evens the right edge.
    """
    n = len(tokens)
    gap = fm.stringWidth(" ", tokens[0].base, tokens[0].size)
    run = [0.0]
    for w in tokens:
        run.append(run[-1] + w.width + gap)

    def wide(i, j):
        return run[j] - run[i] - gap

    limit, i = 0, 0
    while i < n:
        j = i + 1
        while j < n and wide(i, j + 1) <= width_at(limit) + 0.02:
            j += 1
        require(wide(i, j) <= width_at(limit) + 0.05, "Word too long: " + tokens[i].text)
        limit, i = limit + 1, j

    def attempt(total):
        layers = [{0: (0.0, None)}]
        for row in range(total):
            measure, now = width_at(row), {}
            for i, (cost, _) in layers[-1].items():
                for j in range(i + 1, n + 1):
                    w = wide(i, j)
                    if w > measure + 0.02:
                        break
                    if (j == n) != (row == total - 1):
                        continue
                    if j < n:
                        c = 100 * ((0.97 * measure - w) / measure) ** 2
                        c += 1.5 * (tokens[j - 1].text.lower() in WEAK)
                    else:
                        c = 6.0 * (j - i == 1 and total > 1) + 5.0 * (w < 0.25 * measure and total > 1)
                    if j not in now or cost + c < now[j][0]:
                        now[j] = (cost + c, i)
            layers.append(now)
        if n not in layers[-1]:
            return None
        ends = [n]
        for row in range(total, 0, -1):
            ends.append(layers[row][ends[-1]][1])
        return ends[::-1]

    ends = attempt(limit)
    require(ends is not None, "No line breaks")
    return [tokens[a:b] for a, b in pairwise(ends)]


class Free:
    """Paragraphs of small type for flow.Text. The lines are found when needed."""

    def free(self, spans, width, kind, size, lead, *, tone=0.16, sans=True, insets=None, tokens=None):
        """INSETS gives (shift, measure) for each of the first lines, when they differ."""
        if tokens is None:
            tokens = g.words(spans, size, faces=SANS if sans else None)
        insets = insets or []

        def width_at(i):
            return insets[i][1] if i < len(insets) else width

        ask = json.dumps(
            [
                [[w.text, round(w.width, 4), w.person] for w in tokens],
                width,
                size,
                lead,
                tone,
                insets,
                kind,
            ]
        )
        key = "free-" + sha256(ask.encode()).hexdigest()[:20]
        if key not in self.lines:
            rows = [g.Line(row, 0) for row in broken(tokens, width_at)]
            self.lines[key] = rows
            self.stats[key] = {
                "kind": kind,
                "width": width,
                "indent": tokens[0].indent,
                "size": size,
                "lead": lead,
                "tone": tone,
                "free": True,
                "insets": [list(p) for p in insets],
                "words": sum(len(r.text.split()) for r in rows),
                "lines": len(rows),
                "last_words": len(rows[-1].text.split()),
                "ending": round(rows[-1].width / width, 4),
            }
        return key
