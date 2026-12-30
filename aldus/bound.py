"""Put a book together: the cover, the contents, the chapters, the trees and the index."""

from __future__ import annotations

from reportlab import rl_config
from reportlab.pdfgen.canvas import Canvas

from . import cover, directory, folio, setting, trees
from .book import Book
from .common import require, write
from .figures import fine, nib
from .flow import COLS, shade
from .model import Page, Section
from .mono import MonoSheet, finish
from .sheet import INK, MUTED, PAPER, W, editorial

KEY = "Key to the marks"


def key_page(sh, book):
    """The faces and signs of the book, each drawn as it is used."""
    directory.heading(sh, KEY)
    y, deep = 91, 131
    shade(sh, 0, y + 1, W, deep)
    top = y + 19
    sh.text(9, top, "NAMES", "Label", 8.3, MUTED)
    people = list(book.people.values())
    found = [
        (next((p["name"] for p in people if p["kind"] == kind), None), face, meaning)
        for kind, face, meaning in (
            ("line", "Ancestor", "An ancestor"),
            ("other", "Relative", "Another person in the index"),
        )
    ]
    for i, (name, face, meaning) in enumerate(f for f in found if f[0]):
        sh.text(9, top + 17 + 32 * i, name, face, 10.9)
        sh.text(9, top + 29.5 + 32 * i, meaning, "Sans", 10, MUTED)
    at = COLS[1]
    sh.text(at, top, "LINES AND SIGNS", "Label", 8.3, MUTED)
    meanings = (
        "Documented parents",
        "Probable parents",
        "A typed transcription",
        "A passage from a printed source",
        "A source at the foot of the column",
    )
    base = [top + 17 + 17.5 * i for i in range(len(meanings))]
    for line, meaning in zip(base, meanings, strict=True):
        sh.text(at + 38, line, meaning, "Sans", 10.4)
    for i in (0, 1):
        sh.rule(at, base[i] - 3.5, at + 27, width=0.6, color=MUTED, dotted=bool(i))
    nib(sh, at + 11, base[2] + 1)
    fine(sh, at + 6, base[3] - 8.5, 15, 10)
    sh.text(at + 13.5, base[4] - 3, "1", "Label", 7.5, INK, 0.5)
    sh.rule(0, y + deep + 1, W)


class Volume:
    def __init__(self, book):
        self.book = book
        self.text = folio.Text(book)
        self.pages, self.cards = [], []
        self.streams = {}

    # The order of the pages.
    def add(self, p):
        r, s = self.book, p.section
        p.n = len(self.pages) + 1
        if p.type == "layout":
            page = p.content
            if s.number and not s.note_page and (any(page.notes) or page.beside):
                s.note_page = p.n
            for unit in page.items:
                p.entries.update(unit.people)
                for k in unit.keys:
                    r.docs[k] = r.docs[k] or p.n
        for k in p.entries:
            r.uses[k].append(p.n)
        self.pages.append(p)
        if p.type != "blank":
            s.start = s.start or p.n
            s.stop = p.n
        return p

    def turn(self, section, right):
        """Leave a page blank where the next one must open on the other side."""
        if (len(self.pages) % 2 == 0) != right:
            self.add(Page("blank", section, None))

    def chapter(self, s):
        for page in folio.compose(self.text, self.streams[s.key], len(self.pages) + 1):
            self.add(Page("layout", s, page))

    def organize(self):
        r = self.book
        self.streams = {s.key: folio.stream(self.text, s) for s in r.parts}
        # Solve all the chapters at once, for either side of the opening.
        shapes = [folio.outline(s, odd) for s in self.streams.values() for odd in (True, False)]
        folio.ahead(shapes, r.work / "pages")
        title = Section("title", r.title)
        self.add(Page("title", title, None))
        self.turn(title, right=True)
        r.toc = Section("contents", "Contents")
        r.contents = self.add(Page("contents", r.toc, None)).n
        for s in r.parts[: r.opening]:
            self.chapter(s)
        marks = Section("key", KEY)
        self.add(Page("key", marks, None))
        self.turn(marks, right=True)
        r.front = len(self.pages)  # the first chapter opens on page 1
        for s in r.parts[r.opening :]:
            self.chapter(s)
        after = []
        if r.trees:
            s = Section("trees", "Family trees" if len(r.trees) > 1 else "Family tree")
            for tree in r.trees:
                self.add(Page("tree", s, tree, entries=trees.members(r, tree["root"])))
            after.append(s)
        for made in (directory.notes, directory.listing):
            s = made(r, len(self.pages) + 1)
            for p in s.pages:
                self.add(p)
            if s.pages:
                after.append(s)
        lost = [k for k, n in r.docs.items() if not n]
        require(not lost, "These records found no page: " + ", ".join(lost))
        r.before, r.after = (*r.parts[: r.opening], marks), tuple(after)
        return self

    def sections(self):
        return [*self.book.parts, *self.book.before[-1:], *self.book.after]

    # The pages themselves.
    def draw(self, sh, p, card):
        if p.type == "title":
            cover.draw(sh, self.book, card, self.book.design)
        elif p.type == "contents":
            directory.contents(sh, self.book)
        elif p.type == "key":
            key_page(sh, self.book)
        elif p.type == "tree":
            trees.draw(sh, self.book, p.content)
        elif p.type in ("notes", "index"):
            directory.render(sh, p, self.book)
        else:
            folio.draw(self.text, sh, p.content, card)

    def footing(self, p):
        """The title at the foot of a page and the page it leads to."""
        s = p.section
        if p.type == "contents":
            return self.book.title, 1
        back = s.note_page if s.start == p.n and not s.number else None
        return s.title, back or s.start

    def outline(self, c, p):
        """Bookmark the first page of each part and section."""
        s, r = p.section, self.book
        if p.n != s.start or p.type == "blank":
            return
        part = next((q for q in r.divisions if s.number and q["chapters"][0] == s.number), None)
        if part:
            c.addOutlineEntry(part["title"], f"p{p.n}", level=0, closed=True)
        c.addOutlineEntry(
            s.title, f"p{p.n}", level=int(bool(s.number and r.groups[s.key])), closed=True
        )

    def show(self, file):
        r = self.book
        c = Canvas(str(file), pagesize=PAPER, invariant=True, initialFontName="Body", pageCompression=1)
        c.setTitle(r.title)
        c.setAuthor(r.author)
        c.setSubject(r.spec.get("subject", ""))
        c.addPageLabel(0, "ROMAN_LOWER", 1)
        c.addPageLabel(r.front, "ARABIC", 1)
        for p in self.pages:
            card = {"n": p.n, "type": p.type, "section": p.section.key, "people": sorted(p.entries)}
            try:
                c.bookmarkPage(f"p{p.n}", fit="Fit")
                self.outline(c, p)
                sh = MonoSheet(c, p.n)
                if p.type != "blank":
                    self.draw(sh, p, card)
                    if p.type != "title":
                        title, target = self.footing(p)
                        sh.footer(editorial(title), target, r.contents, r.label(p.n))
                c.showPage()
            except Exception as err:
                err.add_note(f"Page {p.n}, {p.type}, in {p.section.title}")
                raise
            self.cards.append(card)
        c.save()

    def report(self):
        r = self.book
        prose = self.text.summary()  # which also drops the settings that were only tried
        return {
            "title": r.title,
            "front": r.front,
            "prose": prose,
            "pages": self.cards,
            "locations": self.text.locations,
            "settings": self.text.stats,
            "maps": self.text.overlays,
            "documents": r.docs,
            "levels": levels(r),
        }

    def render(self, path):
        work = path.parent / "layout.pdf"
        previous = rl_config.useA85
        try:
            rl_config.useA85 = 0
            self.show(work)
        finally:
            rl_config.useA85 = previous
        info = self.report()
        write(path.parent / "positions.json", info)
        finish(work, path, self.text.overlays, self.book.data["maps"], info["levels"], color=(1,))
        work.unlink()  # as large as the book itself
        return info


def levels(book):
    """The range of gray given for a scan in records.yaml, by the digest of the scan."""
    found = {}
    for key, doc in book.data["documents"].items():
        digest = doc["image_sha256"]
        given = doc.get("levels")
        shared = found.setdefault(digest, given)
        require(shared == given, f"Give the same levels to every record on the scan of {key}")
    return {k: v for k, v in found.items() if v}


def edition(folder):
    """The book in FOLDER, with every page made up."""
    setting.register()
    return Volume(Book(folder).read().prepare()).organize()
