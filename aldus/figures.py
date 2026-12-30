"""Choose how to show each record from the size of its writing, then draw it.

    leaf     a printed page that can be read whole in one column
    column   a passage that can be read in one column, with a small view of its page
    wide     handwriting that needs the full measure, with its page and caption above
    broad    a map or plan across the page, with two enlargements beneath it
    picture  a drawing, photograph or chart

The record can ask for a form. `show: passage` leaves out the view of the page,
`show: page` prints a page of type whole, `show: broad` is for a map or plan, and
`show: alone` gives the record a page to itself.

A figure in the outer column may reach into the outside margin. It never enters
the gutter, where the book is bound. Its caption keeps to the column.
"""

from __future__ import annotations

from pathlib import Path

from . import galley as g
from . import light
from .common import require
from .flow import COL, Unit
from .legible import HAND, PRINT
from .model import dimensions
from .setting import SANS, SLATE, Head, length
from .sheet import END, MUTED, PAPER, SEAL, TOP, WHITE, W, editorial, inline, lines

OUT = 27  # into the outside margin, leaving 27 points of paper
CAPTION, CREDIT = (8.75, 11.5), (7.7, 9.5)
RUN = " | "  # between the lines of a transcription that runs on
DEEP = 500  # beyond this depth the lines of a transcription run on
TYPED = (8.9, 11.1)  # a transcription, in the face of the text below its handwriting
PANEL = (21, 6, 5)  # around a transcription: at the left, with its sign, at the right, above and below
HEADS = (7.75, 9.2)  # the headings of a transcribed form
BETWEEN = 9  # columns of a transcribed form
TITLE = ("Label", 10.6, 12.9)
SHARP = 145  # pixels per inch, at least
LEAF = 8.3  # line to line on a whole page of print in the outer column, in points
FULL = {True: 8.6, False: 8.6}  # the same when the page of a record fills a page here
TALLEST = 452
LONG = 430
AMPLE = 150  # the depth of handwriting that is large enough at the width of a column
EDGE = "#8C8C8C"
MAT = (5, 4)  # white paper between a passage of old type and the line around it
TOWER = 540  # the most a column of handwriting may take
# The largest a line of writing needs to be. More space goes to the reading.
ENOUGH = {True: 16.5, False: 12.2}


def height(text, key):
    """The depth of a paragraph or of a form set as a table."""
    return key.h if isinstance(key, Grid) else text.depth(key)


def mat(focus):
    """Type needs a line around it here, since our own words are type as well."""
    return (0, 0) if focus["hand"] else MAT


def extent(focus, room):
    """Width for a passage: as wide as it needs, within the room and its resolution."""
    _, _, w, h = focus["box"]
    room -= 2 * mat(focus)[0]
    need = HAND if focus["hand"] else PRINT
    wide = min(room, w * 72 / SHARP, w * ENOUGH[focus["hand"]] / focus["pitch"])
    if focus["hand"]:
        # The measure of a few uneven lines can be far too large. Keep to a column where the scan allows.
        full = min(room, COL, w * 72 / SHARP)
        wide = max(wide, full if full * h / w <= AMPLE else min(full, AMPLE * w / h))
    if wide * h / w > LONG:
        # A long newspaper column can come down in size while it stays readable.
        wide = max(LONG * w / h, w * (need + 0.6) / focus["pitch"])
    return min(wide, room)


def readable(focus, width):
    size = focus["pitch"] * width / focus["box"][2]
    if focus["box"][3] < 1.6 * focus["pitch"] and not focus["hand"]:
        return size >= 6.15  # one line of a directory has no neighbors to crowd it
    return size >= (HAND if focus["hand"] else PRINT)


def form(doc, excerpt):
    focus = doc["focus"]
    w, h = dimensions(doc)
    if not focus:
        return "picture"
    if doc.get("show") == "broad":
        return "broad"
    wide = COL + OUT
    if doc.get("show") == "page":
        return "leaf"
    printed = not excerpt and not any(f["hand"] for f in focus)
    if printed and min(f["pitch"] for f in focus) * wide / w >= LEAF and wide * h / w <= TALLEST:
        return "leaf"
    deep = sum(extent(f, wide) * f["box"][3] / f["box"][2] for f in focus)
    if deep < 560 and (doc.get("drawing") or all(readable(f, extent(f, wide)) for f in focus)):
        return "column"
    if deep < TOWER and all(extent(f, W) <= wide + 2 for f in focus):
        return "column"  # the width of the page would not make it any larger
    return "wide"


def tag(sh, x, y, letter):
    """The letter of a passage, small enough to sit on its outline."""
    c = sh.canvas
    sh.colour(WHITE)
    c.circle(sh.x + x, PAPER[1] - y, 6.6, stroke=0, fill=1)
    sh.colour(SEAL)
    c.circle(sh.x + x, PAPER[1] - y, 5.7, stroke=0, fill=1)
    sh.centred(x, y, letter, "Marker", 8, WHITE, 0.5)


def outline(sh, doc, focus, x, y, w, letter=True, floor=0.0):
    """Mark a passage on its page, following the slope of the writing."""
    left, top, width, _ = doc.get("frame", (0, 0, *dimensions(doc)))
    r = w / width
    ax, ay, bw, bh = focus["box"]
    x0, y0, bw, bh = x + (ax - left) * r - 1.5, y + (ay - top) * r - 1.5, bw * r + 3, bh * r + 3
    c = sh.canvas
    c.saveState()
    cx, cy = sh.x + x0 + bw / 2, PAPER[1] - y0 - bh / 2
    c.translate(cx, cy)
    c.rotate(focus.get("turn", 0))
    for ink, pen in ((WHITE, 2.2), (SEAL, 0.95)):
        sh.stroke(ink, pen)
        c.rect(-bw / 2, -bh / 2, bw, bh, stroke=1, fill=0)
    c.restoreState()
    if letter:
        tag(sh, max(x0, floor), y0, focus["letter"])


def fine(sh, x, y, w, h, tint=True):
    """The line around old type, on the tint its paper has in the picture."""
    if tint:
        c = sh.canvas
        c.saveState()
        c.setFillGray(light.TINT)
        c.rect(sh.x + x, PAPER[1] - y - h, w, h, stroke=0, fill=1)
        c.restoreState()
    sh.framed(x + 0.2, y + 0.2, w - 0.4, h - 0.4, EDGE, 0.4)


def hairline(sh, doc, x, y, w, h):
    """On cleaned paper a page of type has no edge of its own. Give it a hairline."""
    if doc.get("light") == light.PRINT:
        fine(sh, x, y, w, h, tint=False)


def nib(sh, x, y):
    """The sign of a transcription, a pen nib twelve points long with its point at the lower left."""
    c = sh.canvas
    c.saveState()
    c.translate(sh.x + x, PAPER[1] - y)
    c.rotate(-42)
    c.scale(1.2, 1.2)
    sh.colour(SLATE)
    p = c.beginPath()
    p.moveTo(0, 0)
    p.curveTo(-0.6, 2.0, -2.5, 3.6, -2.5, 5.6)
    p.lineTo(-1.6, 7.6)
    p.lineTo(1.6, 7.6)
    p.lineTo(2.5, 5.6)
    p.curveTo(2.5, 3.6, 0.6, 2.0, 0, 0)
    c.drawPath(p, stroke=0, fill=1)
    c.rect(-1.6, 8.3, 3.2, 1.7, stroke=0, fill=1)
    sh.stroke(WHITE, 0.55)
    c.line(0, 0.8, 0, 4.4)
    sh.colour(WHITE)
    c.circle(0, 4.7, 0.75, stroke=0, fill=1)
    c.restoreState()


def panel(sh, x, y, width, h):
    """The ground of a transcription. Gray keeps the typed words apart from the text."""
    c = sh.canvas
    c.saveState()
    c.setFillGray(0.93)
    c.rect(sh.x + x, PAPER[1] - y - h, width, h, stroke=0, fill=1)
    c.restoreState()
    nib(sh, x + 5, y + PANEL[2] + 9.4)


class Grid:
    """A handwritten form set as a table, or one entry of it as a list with labels."""

    def __init__(self, text, form, width):
        self.text, self.width = text, width
        rows = form.get("rows") or form["fields"]
        self.heads = form.get("heads")
        self.pairs = not self.heads
        n = len(rows[0])
        if self.pairs:
            label = max(self.wide(r[0], True) for r in rows)
            word = max(self.word(r[1]) for r in rows)
            name, longest = label, max(self.word(r[0], True) for r in rows)
            found = None
            for halves in (1, 2) if width > COL and len(rows) > 3 else (1,):
                inner = (width - 18 * (halves - 1)) / halves
                label = min(name, max(longest, 0.42 * inner))  # a long label turns over
                sizes = [label, inner - label - BETWEEN]
                if sizes[1] >= word:
                    deep = sum(self.depths(rows, sizes)) / halves
                    if halves == 2:
                        deep = max(deep, max(self.depths(rows, sizes))) + 1
                    found = min(found or (deep, halves, sizes), (deep, halves, sizes))
            self.halves, self.sizes = found[1:] if found else (1, [0, 0])
        else:
            self.halves = 1
            room = width - BETWEEN * (n - 1)
            full = [max(self.wide(r[i]) for r in rows) for i in range(n)]
            full = [max(a, self.wide(h, True)) for a, h in zip(full, self.heads, strict=True)]
            least = [
                max(self.word(self.heads[i], True), *(self.word(r[i]) for r in rows)) for i in range(n)
            ]
            self.sizes = self.share(full, least, room)
        self.fits = min(self.sizes) > 0
        if not self.fits:
            self.h = 0
            return
        self.lines = [self.cell(v, width) for v in form.get("before", ())]
        self.after = [self.cell(v, width) for v in form.get("after", ())]
        self.top = [self.cell(h, w, True) for h, w in zip(self.heads or (), self.sizes, strict=False)]
        self.rows = [
            [
                self.cell(v, w, self.pairs and i == 0)
                for i, (v, w) in enumerate(zip(r, self.sizes, strict=True))
            ]
            for r in rows
        ]
        self.deep = [max(map(self.depth, r)) + (1.2 if self.pairs else 0) for r in self.rows]
        self.split = len(self.rows)
        if self.halves == 2:
            total = sum(self.deep)
            self.split = min(
                range(1, len(self.rows)),
                key=lambda k: max(sum(self.deep[:k]), total - sum(self.deep[:k])),
            )
        body = max(sum(self.deep[: self.split]), sum(self.deep[self.split :]))
        self.head = max(map(self.depth, self.top)) + 4 if self.top else 0
        self.lead = sum(map(self.depth, self.lines)) + (4 if self.lines else 0)
        self.tail = sum(map(self.depth, self.after)) + (4 if self.after else 0)
        self.h = self.lead + self.head + body + self.tail

    def depths(self, rows, sizes):
        cells = [[self.cell(r[0], sizes[0], True), self.cell(r[1], sizes[1])] for r in rows]
        return [max(map(self.depth, r)) + 1.2 for r in cells]

    def wide(self, copy, head=False):
        return length(copy, "Sans", HEADS[0]) + 0.6 if head else length(copy, "Body", TYPED[0]) + 0.6

    def word(self, copy, head=False):
        """The longest piece that a line cannot break, such as New York or January 15."""
        if not copy:
            return 0
        tokens = g.words([{"text": copy}], (HEADS if head else TYPED)[0], faces=SANS if head else None)
        return max(t.width for t in tokens) + 0.1

    def cell(self, copy, width, head=False):
        if not copy:
            return None
        size, lead = HEADS if head else TYPED
        return self.text.free(
            [{"text": copy}], width, "script", size, lead, tone=77 / 255 if head else 0, sans=head
        )

    def depth(self, key):
        return self.text.depth(key) if key else 0

    @staticmethod
    def share(full, least, room):
        """Give each column what it needs, then let the longest cells turn over."""
        if sum(full) <= room:
            return full
        if sum(least) > room:
            return [0] * len(full)
        sizes = list(full)
        while sum(sizes) > room + 0.01:
            loose = [i for i in range(len(sizes)) if sizes[i] > least[i] + 0.01]
            widest = max(sizes[i] for i in loose)
            group = [i for i in loose if sizes[i] > widest - 0.01]
            under = max([sizes[i] for i in loose if sizes[i] <= widest - 0.01], default=0)
            step = min(
                widest - under, (sum(sizes) - room) / len(group), *(sizes[i] - least[i] for i in group)
            )
            for i in group:
                sizes[i] -= max(step, 0.01)
        return sizes

    def draw(self, sh, x, y):
        for key in self.lines:
            y = self.text.print(sh, key, x, y)
        y += 4 if self.lines else 0
        at = x
        for key, wide in zip(self.top, self.sizes, strict=False):
            if key:
                self.text.print(sh, key, at, y + self.head - 4 - self.depth(key))
            at += wide + BETWEEN
        y += self.head
        if self.head:
            sh.rule(x, y - 2, min(x + self.width, at - BETWEEN), width=0.4, color=MUTED)
        ends = []
        for half in range(self.halves):
            part = slice(self.split) if half == 0 else slice(self.split, None)
            top, left = y, x + half * (sum(self.sizes) + BETWEEN + 18)
            for row, deep in zip(self.rows[part], self.deep[part], strict=True):
                at = left
                for i, (key, wide) in enumerate(zip(row, self.sizes, strict=True)):
                    if key:
                        self.text.print(sh, key, at, top + (0.9 if self.pairs and not i else 0))
                    at += wide + BETWEEN
                top += deep
            ends.append(top)
        y = max(ends) + (4 if self.after else 0)
        for key in self.after:
            y = self.text.print(sh, key, x, y)
        return y


class Figure:
    """One record. The page maker asks for its depth on either side of the page."""

    def __init__(self, text, key):
        book = text.book
        self.key = key
        self.doc = doc = book.data["documents"][key]
        excerpt = doc.get("show") == "passage"
        self.people = book.subjects(doc)
        self.form = form(doc, excerpt)
        inner = COL - PANEL[0] - PANEL[1]
        if self.form == "column" and any(
            not Grid(text, f["form"], inner).fits for f in doc["focus"] if f.get("form")
        ):
            self.form = "wide"  # the table of its cells needs the width of the page
        self.wide = self.form in ("wide", "broad") or (self.form == "picture" and doc["measure"] == W)
        self.measure = W if self.wide else COL
        self.page = self.form in ("leaf", "broad") or (self.form in ("wide", "column") and not excerpt)
        self.narrow = False  # too little room for the table of a form
        self.several = len(doc["focus"]) > 1
        self.width = doc.get("measure")  # of a picture, in points
        self.aspect = dimensions(doc)[1] / dimensions(doc)[0]
        self.full = self.filling(text) if doc["focus"] or doc.get("alone") else None
        require(self.full or not doc.get("alone"), f"{key} does not fit a page of its own")
        self.run = self.aside = self.level = False
        self.compose(text)
        tables = any(f.get("form") for f in doc["focus"])
        if (
            self.form == "column"
            and self.height(text, False) > TOWER
            and (self.page and doc["focus"][0]["hand"] or tables)
        ):
            # Writing that would take a whole column reads better across the page.
            self.form, self.wide, self.measure = "wide", True, W
            self.compose(text)
        small = self.form == "picture" and not self.wide and self.width == COL
        if small and doc.get("form") and self.height(text, False) > 1.8 * COL:
            # The table stands beside the picture.
            self.aside = self.wide = True
            self.measure = W
            self.compose(text)
        if self.beside and tables:
            # A long table is shorter across the page than beside a tall record.
            deep = self.height(text, False)
            self.level = True
            self.compose(text)
            if self.height(text, False) > deep - 24:
                self.level = False
                self.compose(text)
        if self.wide and self.height(text, False) > DEEP:
            self.run = True
            self.compose(text)

    def small(self):
        """Writing that needs the extra width of the outer column to be read."""

        def least(f):
            single = f["box"][3] < 1.6 * f["pitch"]  # a line of a directory or a newspaper
            return HAND - 0.6 if f["hand"] else 6.2 if single else PRINT

        return self.form == "column" and any(
            f["pitch"] * extent(f, COL) / f["box"][2] < least(f) for f in self.doc["focus"]
        )

    def filling(self, text):
        """The record as large as a page allows, when its writing is then clear."""
        doc, (w, h) = self.doc, dimensions(self.doc)
        self.side, self.several = W, len(doc["focus"]) > 1
        page, self.page = self.page, True
        captions, self.page = self.notes(text, 300, True), page
        if self.narrow:
            self.narrow = False
            return None
        credit = lines(inline(editorial(doc["credit"])), 300, "Sans", *CREDIT, MUTED)
        head = Head(editorial(doc["title"]), *TITLE, W, SLATE)
        rows = [height(text, k) for _, k in captions]
        words = sum(rows) + 3 * len(rows) + 1 + credit[1]
        words += sum(2 * PANEL[2] + 3 for letter, _ in captions if letter == "script")
        width = min(W, (END - TOP - head.h - 4 - 7 - words) * w / h)
        clear = all(f["pitch"] * width / w >= FULL[f["hand"]] for f in doc["focus"])
        # Two facing pages of a register come out too small here. Their passages are enlarged.
        if not clear or w > h or w * 72 / width < 100 or width < 300:
            return None
        return {
            "width": width,
            "captions": captions,
            "credit": credit,
            "head": head,
            "h": head.h + 4 + width * h / w + 7 + words,
        }

    def typed(self, text, focus, width):
        """A transcription, line for line, or run on where the lines are too long."""
        script = focus.get("script")
        if not script:
            return [], 1

        width -= PANEL[0] + PANEL[1]
        if focus.get("form"):
            return [Grid(text, focus["form"], width)], 0

        def line(copy, width=width):
            return text.free([{"text": copy}], width, "script", *TYPED, tone=0, sans=False)

        rows = [line(row) for row in script]
        if width > COL and len(rows) > 3:
            # Short lines stand in two columns, read down the left and then the right.
            single = all(len(text.lines[k]) == 1 for k in rows)
            if single and all(text.lines[k][0].width <= (width - 18) / 2 for k in rows):
                return [line(row, (width - 18) / 2) for row in script], 2
        if self.run and len(rows) > 3:
            return [line(RUN.join(script))], 1
        if all(len(text.lines[k]) == 1 for k in rows):
            return rows, 1
        # Lines that turn over once are still easier to follow than a paragraph.
        run = line(RUN.join(script))
        return ([run] if text.depth(run) < sum(map(text.depth, rows)) - TYPED[1] else rows), 1

    def script(self, text, focus, width):
        """The depth a transcription adds below its passage."""
        rows, columns = self.typed(text, focus, width)
        if not rows:
            return 0
        if not columns:
            return rows[0].h + 2 * PANEL[2] + 8
        deep = (len(rows) + 1) // 2 * TYPED[1] if columns == 2 else sum(map(text.depth, rows))
        return deep + 2 * PANEL[2] + 8

    def notes(self, text, width, scripts=False):
        """The introduction and captions, one paragraph per lettered passage.

        Where a page is shown whole, the transcriptions follow the captions.
        """
        book, out = text.book, []

        def typed(place):
            script, form = place["script"], place.get("form")
            if form:
                grid = Grid(text, form, width - PANEL[0] - PANEL[1])
                self.narrow |= not grid.fits
                out.append(("script", grid))
                return
            copy, inner = [{"text": RUN.join(script)}], width - PANEL[0] - PANEL[1]
            out.append(("script", text.free(copy, inner, "script", *TYPED, tone=0, sans=False)))

        if self.doc.get("intro"):
            out.append((None, text.free(book.spans(self.doc["intro"]), width, "caption", *CAPTION)))
        if scripts and self.doc.get("script"):
            typed(self.doc)
        for f in self.doc["focus"]:
            spans = []
            title = editorial(f["title"]).rstrip(".")
            # A single passage under its own name does not need it twice.
            if self.several or (self.page and title != editorial(self.doc["title"]).rstrip(".")):
                end = "" if title[-1] in "?!”" else "."
                spans.append({"text": title + end + " ", "face": "Label"})
            if f["note"]:
                spans.extend(book.spans(f["note"]))
            if spans:
                inset = 15 if self.several else 0
                key = text.free(spans, width - inset, "caption", *CAPTION)
                out.append((f["letter"] if self.several else None, key))
            if scripts and f.get("script"):
                typed(f)
        return out

    def compose(self, text):
        doc = self.doc
        title = editorial(doc["title"])
        self.side = COL if self.aside else self.measure
        self.beside = False
        if self.form == "wide" and self.page and not self.level and self.abreast(text, title):
            return
        if self.form == "wide" and self.page:
            # The page stands beside its captions and grows to match them.
            self.thumb = 66 if self.aspect > 1 else 96
            for _ in range(6):
                self.side = W + OUT - self.thumb - 16
                self.block(text, title)
                want = self.head.h + 4 + self.depth(text)
                deep = self.thumb * self.aspect
                limit = 150 if self.aspect > 1 else 250
                if deep >= want or self.thumb >= limit:
                    break
                self.thumb = min(limit, max(self.thumb + 8, want / self.aspect))
        elif self.form == "column" and self.page:
            self.thumb = min(62, 96 / self.aspect)
            self.side = COL - self.thumb - 10
            self.block(text, title)
        else:
            self.thumb = 0
            self.block(text, title)

    def abreast(self, text, title):
        """Try the page at one side, with its passages and captions down the other.

        This needs writing that stays clear in about four fifths of the measure.
        """
        thumb, best = (69 if self.aspect > 1 else 107), None
        while thumb <= (168 if self.aspect > 1 else 236):
            side = W + OUT - thumb - 16
            sizes = [f["pitch"] * extent(f, side) / f["box"][2] for f in self.doc["focus"]]
            tables = [
                Grid(text, f["form"], side - PANEL[0] - PANEL[1])
                for f in self.doc["focus"]
                if f.get("form")
            ]
            if not all(t.fits for t in tables):
                break
            as_wide = all(extent(f, side) >= 0.95 * extent(f, W) for f in self.doc["focus"])
            # Where every passage is as wide as it would be alone, nothing is lost beside the page.
            if not as_wide and any(
                z < (13.0 if f["hand"] else PRINT + 0.8)
                for z, f in zip(sizes, self.doc["focus"], strict=True)
            ):
                break
            self.thumb, self.side = thumb, side
            self.block(text, title)
            deep = self.head.h + 4 + self.stack(text)
            best = thumb
            if thumb * self.aspect >= deep - 6:
                break
            thumb += 6
        self.beside = best is not None
        return self.beside

    def stack(self, text):
        """Depth of each passage over its own caption, then the credit."""
        cuts = self.cuts(self.side)
        return (
            cuts
            + self.scripts(text, self.side)
            + 6 * len(self.doc["focus"])
            + self.depth(text)
            + 4 * self.several
            + 2 * bool(self.doc.get("intro"))
        )

    def scripts(self, text, width):
        return sum(self.script(text, f, width) for f in self.doc["focus"])

    def block(self, text, title):
        self.head = Head(title, *TITLE, self.side if self.form == "wide" else self.measure, SLATE)
        self.captions = self.notes(text, self.side, self.form in ("leaf", "picture", "broad"))
        require(not self.narrow, f"The form of {self.key} is too wide for its place")
        self.credit = lines(inline(editorial(self.doc["credit"])), self.side, "Sans", *CREDIT, MUTED)

    def depth(self, text):
        rows = [height(text, k) for _, k in self.captions]
        pads = sum(2 * PANEL[2] + 3 for letter, _ in self.captions if letter == "script")
        return sum(rows) + pads + 3 * max(0, len(rows) - 1) + (4 if rows else 0) + self.credit[1]

    def strips(self, room):
        return [extent(f, room) for f in self.doc["focus"]]

    def cuts(self, room):
        """The depth of the passages, each with the line around it."""
        return sum(
            w * f["box"][3] / f["box"][2] + 2 * mat(f)[1]
            for f, w in zip(self.doc["focus"], self.strips(room), strict=True)
        )

    def height(self, text, outer):
        room = COL + (OUT if outer else 0)
        notes = self.depth(text)
        top = self.head.h + 4
        if self.aside:
            return top + max(COL * self.aspect, notes)
        if self.form == "picture":
            w = W if self.wide else self.picture_width(outer)
            return top + w * self.aspect + 6 + notes
        if self.form == "leaf":
            return top + room * self.aspect + 6 + notes
        shapes = [f["box"][3] / f["box"][2] for f in self.doc["focus"]]
        if self.form == "column":
            cuts = self.cuts(room) + self.scripts(text, COL)
            return top + cuts + 5 * len(shapes) + 1 + max(notes, self.thumb * self.aspect)
        if self.form == "broad":
            deep = max((COL - 2 * MAT[0]) * s for s in shapes) + 2 * MAT[1]
            return top + W * self.aspect + 8 + deep + 6 + notes
        cuts = self.cuts(W) + 6 * (len(shapes) - 1) + self.scripts(text, W)
        if self.beside:
            return max(self.thumb * self.aspect, top + self.stack(text))
        if self.page:
            return max(self.thumb * self.aspect, top + notes) + 8 + cuts
        return top + cuts + 6 + notes

    def picture_width(self, outer):
        if self.width >= COL and outer:
            return min(COL + OUT, dimensions(self.doc)[0] * 72 / SHARP)
        return self.width

    def unit(self, text):
        unit = Unit(
            "figure",
            self,
            self.height(text, False),
            16,
            self.wide,
            people=self.people,
            keys=(self.key,),
        )
        unit.outer = self.height(text, True)
        return unit

    def fill(self, text, sh, card):
        """Draw the record on a page of its own, against the outer edge of the text."""
        full, doc, y = self.full, self.doc, TOP
        width, left = full["width"], sh.n % 2 == 0
        x = 0 if left else W - width
        item = {"key": self.key, "part": "figure", "form": "page", "details": [], "measure": W}
        card.setdefault("art", []).append(item)
        y = full["head"].draw(sh, x, y) + 4
        crop = (doc["frame"], doc["width"], doc["height"]) if "frame" in doc else None
        turns = {k: doc.get(k, False) for k in ("clockwise", "counterclockwise", "half_turn")}
        deep = width * self.aspect
        sh.picture(Path(doc["src"]), x, y, width, deep, crop, **turns)
        hairline(sh, doc, x, y, width, deep)
        sh.link(x, y, width, deep, doc.get("url"))
        item["overview"] = [round(v, 3) for v in (x, y, width, deep)]
        item["marked"] = [{"letter": f["letter"], "box": f["box"]} for f in doc["focus"]]
        for f in doc["focus"]:
            outline(sh, doc, f, x, y, width, self.several, x - 12)
        y += deep + 7
        for letter, key in full["captions"]:
            if letter == "script":
                y = self.reading(text, sh, key, x, y, 300) + 3
                continue
            if letter:
                sh.text(x, y + 8.6, letter, "Marker", 8.75, SEAL)
            y = text.print(sh, key, x + (15 if letter else 0), y) + 3
        if doc.get("url"):
            sh.link(x, y + 1, 300, full["credit"][1], doc["url"])
        sh.paragraph(full["credit"], x, y + 1)

    def reading(self, text, sh, key, x, y, width):
        """A transcription among the captions of a page shown whole."""
        deep = height(text, key) + 2 * PANEL[2]
        panel(sh, x, y + 1, width, deep)
        if isinstance(key, Grid):
            key.draw(sh, x + PANEL[0], y + 1 + PANEL[2])
        else:
            text.print(sh, key, x + PANEL[0], y + 1 + PANEL[2])
        return y + deep + 3

    # Drawing. LEFT is true when the outside margin is on the left.
    def render(self, text, sh, x, y, h, card, *, outer=False):
        doc, src = self.doc, Path(self.doc["src"])
        left = sh.n % 2 == 0
        item = {
            "key": self.key,
            "part": "figure",
            "form": self.form,
            "overview": [],
            "details": [],
            "measure": self.measure,
            "loose": self.form == "broad" or bool(doc.get("drawing")),  # lettering, not reading
        }
        card.setdefault("art", []).append(item)
        start = y
        room = COL + (OUT if outer else 0)

        def across(width):
            """Images start at the outer edge of an outside column, or flush with the text."""
            return x + COL - width if outer and left and width > COL else x

        def whole(at, top, width, letters=True, marks=True):
            crop = (doc["frame"], doc["width"], doc["height"]) if "frame" in doc else None
            sh.picture(
                src,
                at,
                top,
                width,
                width * self.aspect,
                crop,
                **{k: doc.get(k, False) for k in ("clockwise", "counterclockwise", "half_turn")},
            )
            hairline(sh, doc, at, top, width, width * self.aspect)
            sh.link(at, top, width, width * self.aspect, doc.get("url"))
            item["overview"] = [round(v, 3) for v in (at, top, width, width * self.aspect)]
            if marks:
                edge = -OUT + 7 if left else -99
                for f in doc["focus"]:
                    outline(sh, doc, f, at, top, width, letters and self.several, edge)

        def cut(focus, at, top, width):
            aside, above = mat(focus)
            tinted = doc.get("light") == light.PRINT
            if above:
                deep = width * focus["box"][3] / focus["box"][2]
                fine(sh, at, top, width + 2 * aside, deep + 2 * above, tinted)
            at, top = at + aside, top + above
            bottom = sh.detail(src, doc, focus, at, top, width)
            item["details"].append(
                {
                    "letter": focus["letter"],
                    "box": focus["box"],
                    "region": [round(v, 3) for v in (at, top, width, bottom - top)],
                    "ppi": round(focus["box"][2] * 72 / width, 1),
                    "pitch": round(focus["pitch"] * width / focus["box"][2], 1),
                    "hand": focus["hand"],
                }
            )
            return bottom + above

        def typed(focus, at, top, width):
            rows, columns = self.typed(text, focus, width)
            if not rows:
                return top
            panel(sh, at, top - 1, width, self.script(text, focus, width) - 8)
            start = top = top - 1 + PANEL[2]
            at += PANEL[0]
            if not columns:
                card.setdefault("scripts", []).append([self.key, focus["letter"]])
                return rows[0].draw(sh, at, top) + PANEL[2] + 8
            inner = width - PANEL[0] - PANEL[1]
            left = (len(rows) + 1) // 2 if columns == 2 else len(rows)
            for key in rows[:left]:
                top = text.print(sh, key, at, top)
            for key in rows[left:]:
                start = text.print(sh, key, at + (inner + 18) / 2, start)
            card.setdefault("scripts", []).append([self.key, focus["letter"]])
            return top + PANEL[2] + 8

        def words(at, top):
            for letter, key in self.captions:
                if letter == "script":
                    top = self.reading(text, sh, key, at, top, self.side) + 3
                    continue
                if letter:
                    sh.text(at, top + 8.6, letter, "Marker", 8.75, SEAL)
                top = text.print(sh, key, at + (15 if letter else 0), top) + 3
            top += 1 if self.captions else 0
            if doc.get("url"):
                sh.link(at, top, self.side, self.credit[1], doc["url"])
            return sh.paragraph(self.credit, at, top)

        if self.beside:
            deep = self.thumb * self.aspect
            edge = -OUT if left else W + OUT - self.thumb
            at = self.thumb - OUT + 16 if left else 0
            whole(edge, y, self.thumb)
            y = self.head.draw(sh, at, y) + 4
            captions = list(self.captions)
            if doc.get("intro"):
                y = text.print(sh, captions.pop(0)[1], at, y) + 5
            for f in doc["focus"]:
                w = extent(f, self.side)
                y = typed(f, at, cut(f, at, y, w) + 5, self.side)
                if captions:
                    letter, key = captions.pop(0)
                    if letter:
                        sh.text(at, y + 8.6, letter, "Marker", 8.75, SEAL)
                    y = text.print(sh, key, at + (15 if letter else 0), y) + 4
            if doc.get("url"):
                sh.link(at, y, self.side, self.credit[1], doc["url"])
            y = max(sh.paragraph(self.credit, at, y), start + deep)
        elif self.form == "wide" and self.page:
            deep = self.thumb * self.aspect
            edge = -OUT if left else W + OUT - self.thumb
            at = self.thumb - OUT + 16 if left else 0
            whole(edge, y, self.thumb)
            below = self.head.draw(sh, at, y)
            words(at, below + 4)
            y = max(y + deep, start + self.head.h + 4 + self.depth(text)) + 8
            for f, w in zip(doc["focus"], self.strips(W), strict=True):
                if self.several:
                    tag(sh, -11 if left else W + 11, y + 8, f["letter"])
                y = typed(f, 0, cut(f, 0, y, w) + 6, W)
            y -= 6
        else:
            y = self.head.draw(sh, x, y) + 4
            if self.aside:
                whole(0, y, COL)
                y = max(words(W - COL, y), y + COL * self.aspect)
            elif self.form == "picture":
                w = W if self.wide else self.picture_width(outer)
                whole(across(w), y, w)
                y = words(x, y + w * self.aspect + 6)
            elif self.form == "leaf":
                whole(across(room), y, room)
                item["marked"] = [{"letter": f["letter"], "box": f["box"]} for f in doc["focus"]]
                y = words(x, y + room * self.aspect + 6)
            elif self.form == "column":
                for f, w in zip(doc["focus"], self.strips(room), strict=True):
                    y = typed(f, x, cut(f, across(w + 2 * mat(f)[0]), y, w) + 5, COL)
                y += 1
                if self.page:
                    whole(x, y, self.thumb, letters=False)
                    y = max(words(x + self.thumb + 10, y - 1) + 1, y + self.thumb * self.aspect)
                else:
                    y = words(x, y)
            elif self.form == "broad":
                whole(0, y, W)
                y += W * self.aspect + 8
                ends = []
                for i, f in enumerate(doc["focus"]):
                    tag(
                        sh,
                        (-11, W + 11)[i] if left == (i == 0) else i * (W - COL) + 9,
                        y + 8,
                        f["letter"],
                    )
                    ends.append(cut(f, i * (W - COL), y, COL - 2 * MAT[0]))
                y = words(x, max(ends) + 6)
            else:
                for f, w in zip(doc["focus"], self.strips(W), strict=True):
                    if self.several:
                        tag(sh, -11 if left else W + 11, y + 8, f["letter"])
                    y = typed(f, 0, cut(f, 0, y, w) + 6, W)
                y = words(x, y)
        require(y <= start + h + 0.6, f"Long figure {self.key} by {y - start - h:.1f}")
