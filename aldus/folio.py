"""Make up the pages of a chapter: two columns of text around floating figures.

Text runs in order and starts at the top of the left column, so the eye always knows
where to go on turning a page. A figure, map or table leaves the text and
goes to the page where it is discussed, or the next. It stands at the foot of a
column, across the foot of the page, or fills the whole left column. A record that
would leave a page mostly bare can have it instead.

A footnote stands on the page with its number. An explanation is set into the column
beside the words it explains, or follows their paragraph. The list of sources stands
across the foot of a chapter, below everything else.

What a page leaves over falls at its foot. Pictures close up to the text above them,
so nothing hangs in the middle of an open page.

One search over the whole chapter chooses the breaks and the places together.
"""

from __future__ import annotations

import itertools
import json
import math
import os
import sys
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from functools import lru_cache, partial
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from . import flow, tables
from .common import require
from .figures import CAPTION, OUT, Figure
from .flow import COL, COLS, LEAD, SIZE, Unit
from .margins import number
from .model import note_url
from .setting import SLATE, Free, Head, kerned, length
from .sheet import DEPTH, END, INK, MUTED, TOP, W, editorial

NOTE = (7.75, 9.75)
ASIDE = (8.0, 10.2)
RULE = 11  # above the notes at the foot of a column
INSET = 11  # an explanation after its paragraph, in from the edge of the column
BESIDE = 98  # width of a note set into the outer edge
INSIDE, REACH = 86, 5  # the same in the inner column, where it reaches into the space between


class Text(Free, flow.Text):
    """The running text with its small type."""


class Piece:
    """A value that draws itself."""

    def __init__(self, render):
        self.render = render


def piece(h, render, **kw):
    return Unit("piece", Piece(render), h, **kw)


def chapter(book, s):
    size = 33.0
    while length(s.title, "Heading", size) > W:
        size -= 0.25
    require(size >= 25.5, "Shorten the chapter title " + s.title)
    strap = 11.6

    def draw(text, sh, x, y, h, card):
        if s.number:
            kerned(sh, 0, y + 9.6, f"CHAPTER {s.number}", "Marker", 8.8, MUTED, track=0.09)
            if book.years[s.key]:
                kerned(sh, W, y + 9.6, book.years[s.key], "Label", 10.6, MUTED, 1)
        kerned(
            sh,
            -0.8,
            y + 44,
            s.title,
            "Heading",
            size,
            INK,
            link=None if s.number else s.note_page or None,
        )
        if s.strap:
            sh.text(0, y + 63, s.strap, "Sans", flow.fitted(s.strap, "Sans", strap, W), MUTED)
        sh.rule(0, y + 74, W, width=0.7, color=INK)

    return piece(78, draw, wide=True, cut=None)


def heading(text, value):
    plain = "".join(s["text"] for s in text.book.spans(value))
    head = Head(plain, "Heading", 17.2, 19.4, COL)

    def draw(text, sh, x, y, h, card):
        head.draw(sh, x - 0.4, y + 1)

    return piece(head.h + 1, draw, gap=17, cut=None)


def captioned(text, title, caption, width):
    return (
        Head(title, "Label", 10.6, 12.9, width, SLATE),
        text.free(text.book.spans(caption), min(width, 330), "caption", *CAPTION) if caption else None,
    )


def chart(text, key):
    data = text.book.data["maps"][key]
    w, h = data["size"]
    head, caption = captioned(text, data["title"], data["caption"], w)

    def draw(text, sh, x, y, deep, card):
        y = head.draw(sh, x, y) + 4
        sh.rect(x, y, w, h)
        text.overlays.append((sh.n, key, sh.x + x, y, w, h))
        card.setdefault("maps", []).append(key)
        text.print(sh, caption, x, y + h + 6)

    return piece(head.h + 4 + h + 6 + text.depth(caption), draw, gap=16, wide=w == W)


def call(text, value):
    plain = "".join(s["text"] for s in text.book.spans(value))
    head = Head(plain, "HeadingIt", 15.5, 19, COL - 16)

    def draw(text, sh, x, y, h, card):
        sh.rule(x + 1, y + 1, x + 1, y + h - 1, width=1.1, color=INK)
        head.draw(sh, x + 14, y + 4)

    return piece(head.h + 6, draw, gap=13)


def verse(rows):
    def draw(text, sh, x, y, h, card):
        for i, row in enumerate(rows):
            sh.text(x + (26 if i % 2 else 12), y + 14 + 17 * i, row, "Em", 11.5)

    return piece(17 * len(rows) + 8, draw, gap=14)


def pause():
    """A short rule where the subject changes."""

    def draw(text, sh, x, y, h, card):
        sh.rule(x + COL / 2 - 16, y + h / 2, x + COL / 2 + 16, width=0.7, color=INK)

    return piece(8, draw, gap=9, cut=None)


@dataclass
class Float:
    unit: object
    at: int  # index in the text of the line that follows it
    key: str = ""
    solo: bool = False  # one map to a page, so each has its own scale
    outer: bool = False  # legible only at the width of the outer column
    full: float = 0  # depth when it fills a page, if it can
    tail: bool = False  # the sources, last of all
    slot: str | None = None  # the one place it may stand
    here: bool = False  # it has to be on the page that has its place in the text

    def depth(self, outer):
        return getattr(self.unit, "outer", self.unit.h) if outer else self.unit.h


@dataclass
class Note:
    at: int  # the line that carries its number
    key: str
    url: str | None
    copy: list
    line: str = ""
    h: float = 0


@dataclass
class Aside:
    """An explanation, kept with its paragraph until the page is made."""

    key: str
    copy: list
    url: str | None
    source: int  # the first line of its paragraph
    line: int  # the line with the words it explains, counted from there


@dataclass
class Stream:
    head: object
    text: list = field(default_factory=list)
    floats: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def note_copy(label, body):
    if label is None:
        return [{"text": editorial(body)}]
    if isinstance(label, int):
        return [{"text": f"{label} ", "face": "Label"}, {"text": editorial(body)}]
    title = editorial(label)
    end = "" if title.endswith(("?", "!", ".")) else "."
    return [{"text": title + end + " ", "face": "Label"}, {"text": editorial(body)}]


def run(out, text, block):
    """Add a paragraph, line by line. Returns the line of each number and pin in it."""
    start, found, pins = len(out.text), {}, {}
    for u in flow.copy_units(text, block):
        u.source = start
        for w in text.lines[u.value[0]][u.value[1]].words:
            for value, face in w.runs:
                if face == "Sup":
                    found[int(value)] = len(out.text)
                elif face == "Pin":
                    pins[int(value)] = len(out.text) - start
        out.text.append(u)
    return found, pins


def explain(out, text, source, line, note, url):
    """An explanation follows its paragraph, in one piece, unless it can stand beside it."""
    key = text.free(note, COL - INSET, "aside", *ASIDE, tone=0.24)
    out.text[-1].cut = None
    unit = Unit("aside", Aside(key, note, url, source, line), text.depth(key) + 3, gap=6)
    out.text.append(unit)


def sources(out, text, section):
    """The unnumbered notes, in small type that breaks from column to column."""
    listed = [section.notes[i] for i, (kind, _) in section.places.items() if kind == "end"]
    if not listed:
        return
    head = Head("Sources", *("Label", 10.6, 12.9), W, SLATE)
    rows = []
    for label, body, ref in listed:
        key = text.free(note_copy(label, body), COL, "note", *NOTE, tone=0.24)
        last = len(text.lines[key]) - 1
        for i in range(last + 1):
            rows.append((key, i, last, note_url(text.book, ref), label))

    def depth(part):
        return sum(NOTE[1] + 3.5 * (i == last) for _, i, last, *_ in part)

    def deepest(k):
        return max(depth(rows[:k]), depth(rows[k:]))

    # Two level columns. A note may run over, with two lines or more on either side.
    ends = [k for k, (_, i, last, *_) in enumerate(rows, 1) if i == last or 1 <= i <= last - 2]
    k = min(ends, key=deepest)

    def draw(text, sh, x, y, h, card):
        sh.rule(0, y, W, width=0.5, color=MUTED)
        top = head.draw(sh, 0, y + 7) + 2
        for i, part in enumerate((rows[:k], rows[k:])):
            at = top
            for key, line, last, url, label in part:
                text.print(sh, key, COLS[i], at, line, line + 1)
                if not line:
                    card.setdefault("sources", []).append(label)
                    if url:
                        sh.link(COLS[i], at, text.lines[key][0].width, NOTE[1], url)
                at += NOTE[1] + 3.5 * (line == last)

    unit = piece(7 + head.h + 2 + deepest(k), draw, wide=True)
    out.floats.append(Float(unit, len(out.text), "sources", tail=True))


def stream(text, section):
    """Separate the running text of a chapter from what floats around it."""
    book = text.book
    head, *blocks = section.blocks
    require(head.kind == "chapter", section.key)
    out = Stream(chapter(book, section))
    out.head.people.update(head.usage)
    marks, copy = number(section)
    asides = {m.n: m for m in marks if m.kind == "aside"}
    where = {}
    for i, b in enumerate(blocks, 1):
        if b.kind in ("body", "event"):
            if i in copy:
                b = replace(b, value=(copy[i], *b.value[1:]))
            source = len(out.text)
            found, pins = run(out, text, b)
            where.update(found)
            for n, line in sorted(pins.items()):
                m = asides.pop(n)
                explain(out, text, source, line, note_copy(None, m.text), note_url(book, m.ref))
            continue
        if b.kind == "heading":
            u = heading(text, b.value)
        elif b.kind == "call":
            u = call(text, b.value)
        elif b.kind == "verse":
            u = verse(b.value)
        elif b.kind == "turn":
            u = pause()
        else:
            if b.kind == "plate":
                key = b.value
                f = Figure(text, key)
                u = f.unit(text)
                full = f.full["h"] if f.full else 0
                side = f.form == "leaf" or f.small()
                given = book.data["documents"][key]
                slot, here = ALONE if given.get("alone") else None, given["here"]
                f = Float(u, len(out.text), key, outer=side, full=full, slot=slot, here=here)
                out.floats.append(f)
            else:
                if b.kind == "map":
                    u = chart(text, b.value)
                elif b.kind == "table":
                    u = tables.unit(text, b.value)
                else:
                    raise ValueError("Unexpected block " + b.kind)
                u.people.update(b.usage)
                out.floats.append(Float(u, len(out.text), b.kind, solo=b.kind == "map"))
            continue
        u.people.update(b.usage)
        out.text.append(u)
    require(not asides, f"Lost an explanation in {section.key}")
    for m in marks:
        if m.kind == "aside":
            continue
        note = note_copy(m.n, m.text)
        key = text.free(note, COL, "note", *NOTE, tone=0.24)
        at = where[m.n]
        out.notes.append(
            Note(
                at,
                key,
                note_url(book, m.ref),
                note,
                str(m.n),
                text.depth(key),
            )
        )
    if section.number:
        sources(out, text, section)
    return out


# The page as a value: where each thing stands.
@dataclass
class Placed:
    unit: object
    x: float
    y: float
    outer: bool = False
    foot: bool = False  # set from the foot of the page upward


@dataclass
class Folio:
    n: int
    placed: list
    columns: list  # per column, [(unit, y)]
    notes: list  # per column, notes at the foot
    room: list  # per column, (top, bottom) of the text area with its notes
    beside: list = field(default_factory=list)  # (explanation, key, y, column)
    last: bool = False

    @property
    def items(self):
        return [p.unit for p in self.placed] + [u for col in self.columns for u, _ in col]

    def __iter__(self):
        yield self


SLOTS = ("right foot", "left foot", "right top", "left top")
# Pictures at the head of the left column take all of it, so no text is lost below them.
PRICE = {"right foot": 0, "left foot": 2, "right top": 9, "left top": 0}
AFTER = 400  # a page of pictures after the text of a chapter has run out
AMID = 110  # the same between two pages of text
SHEET = 300  # every page
LONE = 600
STRAYED = 5000  # a record that has to be on this page and is not
WASTE = 900  # open space in a column of running text
STUB = 3.0  # each line a column falls short of nine
SLACK = 24  # a gap above a picture that the eye still takes for even spacing
SPARE = 70  # the most that pictures should leave open in a left column they fill
WHOLE = ((TOP, END), (TOP, END))
FULL = ("page",)  # one record on a page of its own
ALONE = "page"  # the slot of a record that may stand nowhere else


def clutter(stacks, wide):
    """What it costs a reader to find the text among the pictures on a page."""
    used = [k for k in SLOTS if stacks[k]]
    # Pictures along the foot of both columns read as one band.
    cost = 3.0 * (len(used) > 1)
    # Text caught between two pictures.
    cost += 20 * (bool(stacks["right top"]) and bool(stacks["right foot"]))
    # Pictures at opposite corners make both columns start and stop in midair.
    cost += 16 * (bool(stacks["right top"]) and bool(stacks["left foot"]))
    cost += 14 * (bool(wide["top"]) and bool(wide["foot"]))
    cost += 5 * (bool(wide["top"] or wide["foot"]) and bool(used))
    count = sum(map(len, stacks.values())) + sum(map(len, wide.values()))
    return cost + 10 * max(0, count - 3)


class Maker:
    def __init__(self, s, start):
        self.s, self.start = s, start
        self.T, self.F, self.N = s.text, s.floats, s.notes
        self.n = len(self.T)
        self.base = [0.0]
        for u in self.T:
            self.base.append(self.base[-1] + u.h + u.gap)
        self.legal = [i + 1 for i, u in enumerate(self.T) if u.cut is not None]
        self.note_at = [x.at for x in self.N]
        # The lines of a paragraph still to come after each break.
        self.rest = [0] * (self.n + 1)
        for i in range(self.n - 1, 0, -1):
            self.rest[i] = 0 if self.T[i].gap else self.rest[i + 1] + 1

    def hanging(self, k, turn):
        """The price of a break that leaves a line or two for the next column or page."""
        left = self.rest[k]
        if not 0 < left < 4:
            return 0
        return (200 if left < 3 else 70) if turn else (50 if left < 3 else 15)

    def depth(self, a, b):
        return self.base[b] - self.base[a] - self.T[a].gap if b > a else 0.0

    def furthest(self, a, room):
        """Index in LEGAL of the last break that fits from A, or None."""
        if a >= self.n or room < 2 * LEAD:
            return None
        i = bisect_right(self.base, room + self.base[a] + self.T[a].gap + 0.01) - 1
        j = bisect_right(self.legal, i) - 1
        return j if j >= 0 and self.legal[j] > a else None

    def noted(self, a, b):
        return self.N[bisect_right(self.note_at, a - 1) : bisect_right(self.note_at, b - 1)]

    @lru_cache(None)  # noqa: B019 - a Maker lives for one chapter
    def arrangements(self, c, d, odd, first):
        """Ways to stand floats C to D on a page, with the room left in each column."""
        out = []
        floats = self.F[c:d]
        if any(f.slot == ALONE for f in floats):
            return out
        top = TOP + (self.s.head.h + 13 if first else 0)
        outer = "right" if odd else "left"
        choices = [
            ("foot",)
            if f.tail
            else (f.slot,)
            if f.slot
            else ("foot", "top")
            if f.unit.wide
            else [s for s in SLOTS if s.startswith(outer)]
            if f.outer
            else SLOTS
            for f in floats
        ]
        for places in itertools.product(*choices):
            y0, y1, cost = top, END, 0.0
            stacks = {k: [] for k in SLOTS}
            wide = {"top": [], "foot": []}
            for f, p in zip(floats, places, strict=True):
                if f.tail:
                    y1 -= f.unit.h + 20
                else:
                    (wide if f.unit.wide else stacks)[p].append(f)
            for f in wide["top"]:
                y0 += f.unit.h + 16
                cost += 40 if first else 24
            for f in wide["foot"]:
                y1 -= f.unit.h + 16
            if y1 - y0 < -16.01:
                continue
            cost += clutter(stacks, wide)
            # Two pictures side by side read from left to right.
            for end in ("top", "foot"):
                one, two = stacks["left " + end], stacks["right " + end]
                cost += 30 * bool(one and two and one[0].at > two[0].at)
            cols = [[y0, y1], [y0, y1]]
            for slot in SLOTS:
                side, end = slot.split()
                col = cols[side == "right"]
                for f in stacks[slot]:
                    h = f.depth(side == outer) + 15
                    cost += PRICE[slot]
                    if end == "top":
                        col[0] += h
                    else:
                        col[1] -= h
            if any(b - a < -15.01 for a, b in cols):
                continue
            bare = 0
            if stacks["left top"]:
                if first or stacks["left foot"]:
                    continue
                # A left column that opens with a picture holds pictures and nothing else.
                # They have to fill it when text follows in the other column.
                bare = max(0, cols[0][1] - cols[0][0])
                cols[0][1] = cols[0][0]
            # Same place twice in another order adds nothing.
            out.append((cost, places, tuple(map(tuple, cols)), bare))
        out.sort(key=lambda x: x[0])
        return out

    def fills(self, a, cols):
        """Text from A in the two columns, with the notes it brings."""
        closed = cols[0][1] <= cols[0][0]  # by pictures
        r = [max(0.0, y1 - y0) for y0, y1 in cols]
        j = self.furthest(a, r[0])
        k = self.legal[j] if j is not None else a
        e = self.furthest(k, r[1])
        if e is None:
            e = j
        if e is None:
            return
        found = 0
        while e >= 0 and self.legal[e] > a and found < 4:
            b = self.legal[e]
            e -= 1
            notes = self.noted(a, b)
            best = None
            for share in range(len(notes) + 1):
                # The first SHARE notes stand under the left column.
                under = [
                    sum(x.h + 3 for x in part) + (RULE if part else 0)
                    for part in (notes[:share], notes[share:])
                ]
                room = [r[i] - under[i] for i in (0, 1)]
                if min(room) < 0:
                    continue
                split = self.split(a, b, room, b == self.n)
                if split is None:
                    continue
                k, slack = split
                if k == a and not closed:
                    continue  # the text goes on at the head of the left column
                cost = 0.0
                for i in (0, 1):
                    waste = max(0, slack[i] - 9) / DEPTH
                    cost += (
                        (260 if b == self.n else WASTE) * waste * waste * (1 if b < self.n else 0.25)
                    )
                if k > a and k < b:
                    cost += self.T[k - 1].cut * 0.8 + self.hanging(k, False)
                for d in (self.depth(a, k), self.depth(k, b)):
                    # A few lines alone in a column look dropped there.
                    if d:
                        cost += (
                            STUB * max(0, 9 - d / LEAD) + 40 * (d < 3.5 * LEAD) + 150 * (d < 1.5 * LEAD)
                        )
                # A footnote belongs under the column with its number.
                cost += 7 * sum((x.at < k) != (i < share) for i, x in enumerate(notes))
                # and never at the head of a column without text.
                cost += 400 * (share > 0 and k == a) + 400 * (share < len(notes) and k == b)
                if b < self.n:
                    cost += self.T[b - 1].cut * 0.9 + self.hanging(b, True)
                    left = self.depth(a, b) / LEAD
                    cost += 25 * max(0, 8 - left) + 350 * (left < 6)
                elif a:
                    # The last page of a chapter should not open for a stray paragraph.
                    left = self.depth(a, b) / LEAD
                    cost += 26 * max(0, 12 - left) + 350 * (left < 6)
                if best is None or cost < best[0]:
                    best = (cost, k, share)
            if best:
                found += 1
                yield best[0], b, best[1], best[2]

    def split(self, a, b, room, last):
        """The break between the columns: level on the last page, full on the others."""
        if room[0] < 2 * LEAD:
            d = self.depth(a, b)
            return (a, [room[0], room[1] - d]) if d <= room[1] + 0.01 else None
        d = self.depth(a, b)
        if room[1] < 2 * LEAD:
            return (b, [room[0] - d, room[1]]) if d <= room[0] + 0.01 else None
        j = self.furthest(a, room[0])
        if j is None:
            return None
        best = None
        while j >= 0 and self.legal[j] > a:
            k = min(self.legal[j], b)
            j -= 1
            left, right = self.depth(a, k), self.depth(k, b)
            if right > room[1] + 0.01:
                break
            slack = [room[0] - left, room[1] - right]
            if last:
                # Level columns are pleasant. An unbroken paragraph matters more.
                score = abs(left - right) if right else left * 0.6
                score += 9 * self.T[k - 1].cut if k < b else 0
            else:
                score = max(slack) + self.T[k - 1].cut * 0.8
            if best is None or score < best[0]:
                best = (score, k, slack)
            elif not last:
                break
        return best and best[1:]

    def options(self, a, c, odd, first):
        limit = min(len(self.F), c + 5)
        for d in range(c, limit + 1):
            if d > c and self.F[d - 1].at > min(self.n, a + 130):
                break
            floats = self.F[c:d]
            f = floats[0] if d == c + 1 and not first else None
            if f and f.full and f.at <= a:
                lag = 14 + 1.3 * (a - f.at) if f.at < a else 0
                yield lag + (AFTER if a == self.n else -34), a, d, (FULL, WHOLE, a, 0)
            if sum(f.solo for f in floats) > 1:
                break
            lag = 0.0
            for f in floats:
                if f.at < a:
                    lag += 14 + 1.3 * (a - f.at)
            tried = 0
            for cost, places, cols, bare in self.arrangements(c, d, odd, first):
                if tried >= 14 and a < self.n:
                    break
                tried += 1
                if a < self.n:
                    for price, b, k, share in self.fills(a, cols):
                        if floats and floats[-1].at > b:
                            continue
                        if bare > SPARE:
                            # The end of a chapter closes up below them.
                            price += 60 if b == self.n else 150 + 2600 * bare / DEPTH
                        yield cost + lag + price, b, d, (places, cols, k, share)
                raised = not any(p.endswith("foot") for p in places)
                if floats and not first and (raised or a == self.n):
                    # A page of figures between two pages of text.
                    blank = (bare + sum(max(0, y1 - y0) for y0, y1 in cols)) / (2 * DEPTH)
                    # Pictures down one side leave the other side empty.
                    left = cols[0][1] - cols[0][0] + bare
                    cost += 40 * (left > cols[1][1] - cols[1][0] + 60)
                    cost += 130 * abs(cols[0][1] - cols[0][0] - cols[1][1] + cols[1][0]) / DEPTH
                    if all(f.tail for f in floats):
                        cost += LONE  # a list of sources alone on a page
                    if floats[-1].at <= a and (blank < 0.2 or a == self.n):
                        yield (
                            cost + lag + (AFTER if a == self.n else AMID) + 420 * blank * blank,
                            a,
                            d,
                            (places, cols, a, 0),
                        )

    def make(self):
        @lru_cache(None)
        def best(a, c, odd, first):
            if a == self.n and c == len(self.F):
                return 0.0, None
            found = (math.inf, None)
            # Figures should never trail the text by more than about a page.
            late = sum(1 for f in self.F[c:] if f.at < a - 95)
            for cost, b, d, plan in self.options(a, c, odd, first):
                rest = best(b, d, not odd, False)[0]
                strayed = sum(1 for f in self.F[d:] if f.here and f.at < b)
                total = SHEET + 40 * late + STRAYED * strayed + cost + rest
                if total < found[0]:
                    found = (total, (b, d, plan))
            return found

        a, c, odd, first = 0, 0, bool(self.start % 2), True
        score = best(a, c, odd, first)[0]
        require(score < math.inf, "No layout for this chapter")
        steps = []
        while not (a == self.n and c == len(self.F)):
            b, d, plan = best(a, c, odd, first)[1]
            steps.append((b, d, plan))
            a, c, odd, first = b, d, not odd, False
        return score, steps

    def pages(self, steps):
        a, c = 0, 0
        for n, (b, d, plan) in enumerate(steps, self.start):
            yield self.page(n, a, b, c, d, plan, n == self.start)
            a, c = b, d

    def page(self, n, a, b, c, d, plan, first):
        places, _, k, share = plan
        placed = []
        top, foot = TOP, END
        if first:
            placed.append(Placed(self.s.head, 0, TOP))
            top += self.s.head.h + 13
        outer = "right" if n % 2 else "left"
        floats = list(zip(self.F[c:d], places, strict=True))
        if tuple(places) == FULL:
            f = self.F[c]
            placed.append(Placed(f.unit, 0, TOP, "page"))
            return Folio(n, placed, [[], []], [[], []], list(WHOLE), last=b == self.n)
        for f, p in floats:
            if f.unit.wide and p == "top":
                placed.append(Placed(f.unit, 0, top))
                top += f.unit.h + 16
        for f, p in reversed(floats):  # so that they read downward
            if f.unit.wide and p == "foot":
                foot -= f.unit.h
                placed.append(Placed(f.unit, 0, foot, foot=True))
                foot -= 20 if f.tail else 16
        ends = [[top, foot], [top, foot]]
        for f, p in [x for x in floats if x[1].endswith(" top")] + [
            x for x in reversed(floats) if x[1].endswith(" foot")
        ]:
            side, end = p.split()
            i = int(side == "right")
            h = f.depth(side == outer)
            if end == "top":
                placed.append(Placed(f.unit, COLS[i], ends[i][0], side == outer))
                ends[i][0] += h + 15
            else:
                ends[i][1] -= h
                placed.append(Placed(f.unit, COLS[i], ends[i][1], side == outer, True))
                ends[i][1] -= 15
        columns = [self.T[a:k], self.T[k:b]]
        notes = self.noted(a, b)
        return Folio(
            n,
            placed,
            columns,
            [notes[:share], notes[share:]],
            [(e[0], max(e)) for e in ends],
            last=b == self.n,
        )


def feather(units, top, bottom, last):
    """Positions down a column. A little spare depth goes between paragraphs."""
    fixed = sum(u.h + (u.gap if i else 0) for i, u in enumerate(units))
    joints = [i for i, u in enumerate(units) if i and u.gap]
    spare = bottom - top - fixed
    extra = min(3.2, spare / len(joints)) if joints and 0 < spare < 30 and not last else 0
    out, y = [], top
    for i, u in enumerate(units):
        if i:
            y += u.gap + (extra if u.gap else 0)
        out.append((u, y))
        y += u.h
    return out, y


def foot(notes):
    return sum(x.h + 3 for x in notes) + (RULE if notes else 0)


def finish(text, page):
    """Fix the text positions, moving explanations up beside their passages."""
    for i in (0, 1):
        units = page.columns[i]
        top, bottom = page.room[i]
        units = beside(text, page, i, units, top, bottom)
        page.columns[i], end = feather(units, top, bottom - foot(page.notes[i]), page.last)
        full = units or page.notes[i]
        require(
            not full or end <= bottom - foot(page.notes[i]) + 0.1, f"Column {i} too deep on {page.n}"
        )
    settle(page)
    # An inset hangs on its paragraph, so take its height from the final position.
    where = {id(u): y for col in page.columns for u, y in col}
    page.beside = [(note, key, where[id(u)] + 2, i) for note, key, u, i in page.beside]
    return page


def settle(page):
    """Close up a page from the top, so that what it leaves over falls at its foot."""
    low, moved = [], []
    for i in (0, 1):
        top, bottom = page.room[i]
        col, notes = page.columns[i], page.notes[i]
        end = max((y + u.h for u, y in col), default=top - 15)
        if notes:
            end += 14 + foot(notes)
        pics = [p for p in page.placed if p.foot and not p.unit.wide and p.x == COLS[i]]
        if pics:
            bottom = min(p.y for p in pics) - 15
        gap = bottom - end
        if pics and gap > 0 and (page.last or gap > SLACK or not (col or notes)):
            for p in pics:
                p.y -= gap
            moved.append(pics)
            page.room[i] = (top, end)
        elif notes and page.last and gap > 0:
            page.room[i] = (top, end)
        low.append(page.room[i][1] if notes else end)
    if len(moved) == 2:
        # Pictures that begin at nearly the same height begin at the same height.
        starts = [min(p.y for p in pics) for pics in moved]
        drop = abs(starts[0] - starts[1])
        lower = moved[starts[0] > starts[1]]
        floor = min([p.y - 18 for p in page.placed if p.foot and p.unit.wide], default=END)
        if drop < 64 and max(p.y + deepness(p) for p in lower) + drop <= floor:
            for p in lower:
                p.y += drop
    low += [p.y + deepness(p) for p in page.placed if not p.unit.wide]
    wide = sorted((p for p in page.placed if p.foot and p.unit.wide), key=lambda p: p.y)
    if wide:
        gap = wide[0].y - 18 - max(low)
        if gap > 0 and (page.last or gap > SLACK):
            for p in wide:
                p.y -= gap


def deepness(p):
    return (
        END - TOP if p.outer == "page" else getattr(p.unit, "outer", p.unit.h) if p.outer else p.unit.h
    )


def beside(text, page, i, units, top, bottom):
    """Set explanations into the edge of the column while the text still fits."""
    wide = BESIDE if i == (1 if page.n % 2 else 0) else INSIDE
    units, free_from = list(units), 0
    room = bottom - top - foot(page.notes[i])
    for block in [u for u in units if u.kind == "aside"]:
        a = block.value
        key = text.free(a.copy, wide, "aside", *ASIDE, tone=0.24)
        deep = text.depth(key)
        if deep > 150:
            continue
        rest = [u for u in units if u is not block]
        rows = [
            j
            for j, u in enumerate(rest)
            if u.kind == "line" and u.source == a.source and u.value[1] >= a.line
        ]
        # It starts on the line after the words it explains, or else level with them.
        for j in (rows[1:2] + rows[:1]) if rows else ():
            if j < free_from:
                continue
            made = wrap(text, rest, j, deep + 5, wide - (OUT if wide == BESIDE else REACH) + 10)
            if made is None:
                continue
            fresh, stop, start, gone = made
            used = sum(u.h + (u.gap if n else 0) for n, u in enumerate(fresh))
            if used > room + 0.01:
                continue
            units, free_from = fresh, stop
            text.again |= gone
            page.beside.append((a, key, start, i))
            break
    return units


def wrap(text, units, j, deep, cut):
    """Break the text again from line J, around an inset of the given depth."""
    out, y, k = units[:j], 0.0, j
    start, gone = None, set()
    while y < deep:
        if k >= len(units) or units[k].kind != "line":
            return None
        key, first, meta = units[k].value
        rows = text.lines[key][first:]
        end = k + len(rows)
        if (
            meta
            or (first and k > j)
            or text.stats[key].get("free")
            or end > len(units)
            or units[end - 1].value[:1] != (key,)
        ):
            return None
        tokens = [w for r in rows for w in r.words]
        if k > j:
            y += units[k].gap
        narrow = max(0, math.ceil((deep - y) / LEAD - 0.15))
        insets = [[cut, COL - cut]] * narrow
        fresh = text.free(None, COL, "body", SIZE, LEAD, tone=0, insets=insets, tokens=tokens)
        lines = len(text.lines[fresh])
        gone |= {(key, first + n) for n in range(len(rows))}
        for n in range(lines):
            old = units[k + min(n, len(rows) - 1)]
            u = Unit("line", (fresh, n, None), LEAD, gap=units[k].gap if n == 0 else 0, people=set())
            if n == 0:
                u.people = set().union(*(x.people for x in units[k:end]))
            u.source = old.source
            out.append(u)
            start = start or u
        y += lines * LEAD
        k = end
    stop = len(out)
    return out + units[k:], stop, start, gone


def draw(text, sh, page, card):
    sh.outset = OUT
    left = page.n % 2 == 0
    for p in page.placed:
        value = p.unit.value
        if isinstance(value, Figure):
            if p.outer == "page":
                value.fill(text, sh, card)
                continue
            h = p.unit.outer if p.outer else p.unit.h
            value.render(text, sh, p.x, p.y, h, card, outer=p.outer)
        else:
            value.render(text, sh, p.x, p.y, p.unit.h, card)
    low = max([END if p.outer == "page" else p.y + deepness(p) for p in page.placed], default=TOP)
    for i, col in enumerate(page.columns):
        for u, y in col:
            if u.kind == "line":
                shift = 0
                key, n, meta = u.value
                insets = text.stats[key].get("insets") or ()
                if n < len(insets) and left:
                    shift = insets[n][0]
                if meta or not insets:
                    flow.draw(text, sh, u, COLS[i], y)
                else:
                    text.print(sh, key, COLS[i] + shift, y, n, n + 1)
            elif u.kind == "aside":
                sh.rule(COLS[i] + 1.5, y + 2, COLS[i] + 1.5, y + u.h - 2, width=0.6, color=MUTED)
                explanation(text, sh, u.value, u.value.key, COLS[i] + INSET, y + 1, COL - INSET, card)
            else:
                u.value.render(text, sh, COLS[i], y, u.h, card)
            low = max(low, y + u.h)
        if page.notes[i]:
            y = page.room[i][1] - foot(page.notes[i])
            sh.rule(COLS[i], y + 5, COLS[i] + 44, width=0.5, color=MUTED)
            y += RULE
            for note in page.notes[i]:
                y = shown(text, sh, note, note.key, COLS[i], y, COL, card) + 3
    for note, key, y, i in page.beside:
        # A thin rule stands between the explanation and the text around it.
        if i == (0 if left else 1):
            x, wide = (-OUT if left else W + OUT - BESIDE), BESIDE
            edge = x + wide + 4 if left else x - 6
        else:
            x, wide = (COLS[1] - REACH if left else COL + REACH - INSIDE), INSIDE
            edge = x + wide + 4 if left else x - 6
        end = explanation(text, sh, note, key, x, y, wide, card)
        sh.rule(edge, y + 2, edge, end, width=0.6, color=MUTED)
    card["bottom"] = round(low, 2)
    card["beside"] = len(page.beside)


def explanation(text, sh, a, key, x, y, width, card):
    if a.url:
        sh.link(x, y, width, text.depth(key), a.url)
    card["asides"] = card.get("asides", 0) + 1
    return text.print(sh, key, x, y)


def shown(text, sh, note, key, x, y, width, card):
    if note.url:
        label = text.lines[key][0]
        sh.link(x, y, min(width, label.width), NOTE[1], note.url)
    card.setdefault("notes", []).append(note.line)
    return text.print(sh, key, x, y)


# The search needs only sizes, so it can run away from the book and be kept.
def outline(s, odd):
    return (
        round(s.head.h, 3),
        tuple((round(u.h, 3), u.gap, u.cut) for u in s.text),
        tuple(
            (
                *(f.at, f.solo, f.outer, round(f.full, 3), f.unit.wide, f.tail, f.slot, f.here),
                *(round(f.depth(False), 3), round(f.depth(True), 3)),
            )
            for f in s.floats
        ),
        tuple((x.at, round(x.h, 3)) for x in s.notes),
        bool(odd),
    )


def solve(shape, folder):
    """The best sequence of pages for an outline, from the store when it is there."""
    code = Path(__file__).read_bytes()
    key = sha256(code + repr(shape).encode()).hexdigest()[:24]
    path = folder / (key + ".json")
    if path.is_file():
        score, steps = json.loads(path.read_text())
    else:
        head, rows, floats, notes, odd = shape
        blank = Stream(SimpleNamespace(h=head))
        blank.text = [SimpleNamespace(h=h, gap=gap, cut=cut) for h, gap, cut in rows]
        blank.floats = [
            Float(SimpleNamespace(h=h, outer=o, wide=wide), at, "", solo, side, full, tail, slot, here)
            for at, solo, side, full, wide, tail, slot, here, h, o in floats
        ]
        blank.notes = [Note(at, "", None, [], "", h) for at, h in notes]
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(max(limit, 6000))
        score, steps = Maker(blank, 1 if odd else 2).make()
        sys.setrecursionlimit(limit)
        folder.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        part.write_text(json.dumps([score, steps]))
        part.replace(path)
    return score, [(b, d, tuple(plan)) for b, d, plan in steps]


def ahead(shapes, folder):
    """Solve many outlines at once. Later calls find them in the store."""
    with ProcessPoolExecutor(min(10, os.cpu_count() or 1)) as pool:
        return list(pool.map(partial(solve, folder=folder), sorted(shapes, key=lambda s: -len(s[1]))))


def compose(text, s, start):
    _, steps = solve(outline(s, start % 2), text.book.work / "pages")
    return [finish(text, page) for page in Maker(s, start).pages(steps)]
