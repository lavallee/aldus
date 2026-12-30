"""Read a book from its folder.

    book.yaml        the title, the cover, the parts and the family trees
    people.yaml      everyone the book names, with their parents where they are known
    records.yaml     the scans, the passages to show from them, and their transcriptions
    tables.yaml      optional tables
    maps.yaml        optional maps, each a one-page PDF
    chapters/*.md    the text, in the order of the file names

The README describes each file. A name in the text is written [[person-id|Name]].
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from PIL import Image

from . import cover, flow, legible, light
from .common import require, sha
from .flow import COL
from .model import Block, Reading, Section
from .mono import negative
from .sheet import W, editorial

NAME = re.compile(r"\[\[([a-z0-9-]+)\|([^\]\n]+)\]\]")
SHOW = ("passage", "view", "page", "broad", "alone")
TURNS = {"left": "counterclockwise", "right": "clockwise", "over": "half_turn"}
SHARP = 120  # pixels per inch, the least a picture may have in print


def load(path, needed=False):
    require(path.is_file() or not needed, f"{path} is missing")
    data = yaml.safe_load(path.read_text(encoding="utf8")) if path.is_file() else {}
    require(data is None or isinstance(data, dict), f"{path.name} should be a list of names and values")
    return data or {}


def fields(where, spec, wanted, optional=()):
    """Catch a missing or misspelled field while the person who wrote it can still tell which."""
    require(isinstance(spec, dict), f"{where} should have named fields")
    lost, odd = set(wanted) - spec.keys(), spec.keys() - {*wanted, *optional}
    require(not lost, f"{where} needs {', '.join(sorted(lost))}")
    require(not odd, f"{where} has an unknown field: {', '.join(sorted(map(str, odd)))}")


def web(where, url):
    require(not url or urlsplit(url).scheme in ("http", "https"), f"{where} needs a full web address")
    return url


def numbers(where, value, n):
    good = (
        isinstance(value, list) and len(value) == n and all(isinstance(v, (int, float)) for v in value)
    )
    require(good, f"{where} should be {n} numbers in brackets")
    return value


def box(where, value, width, height):
    x, y, w, h = map(round, numbers(where, value, 4))
    inside = 0 <= x < x + w <= width and 0 <= y < y + h <= height
    require(inside, f"{where} reaches outside the scan, which is {width} by {height} pixels")
    return [x, y, w, h]


def people(rows):
    """The family, checked. Descent comes only from the parents given here."""
    found = {}
    for pid, spec in rows.items():
        where = f"people.yaml, {pid}"
        fields(where, spec, ("name",), ("detail", "ancestor", "parents", "probable", "facts", "living"))
        require(
            re.fullmatch(r"[a-z0-9-]+", str(pid)), f"{where}: use small letters, digits and hyphens"
        )
        require(
            not spec.get("living"), f"{where} is marked as living. Leave living people out of the book"
        )
        parents = spec.get("parents") or [None, None]
        require(
            isinstance(parents, list) and len(parents) == 2,
            f"{where}: give two parents, father then mother, with null for one who is unknown",
        )
        for parent in parents:
            require(parent is None or parent in rows, f"{where}: no person {parent}")
        found[pid] = {
            "name": spec["name"],
            "detail": spec.get("detail", ""),
            "kind": "line" if spec.get("ancestor") else "other",
            "parents": parents,
            "probable": bool(spec.get("probable")),
            "facts": [str(v) for v in spec.get("facts", [])],
        }

    def climb(pid, below):
        require(pid not in below, f"people.yaml: {pid} is among their own ancestors")
        for parent in found[pid]["parents"]:
            if parent:
                climb(parent, {*below, pid})

    for pid in found:
        climb(pid, set())
    return found


def script(where, spec):
    """The words of a transcription. A form has cells, and its words are read from them."""
    if form := spec.get("form"):
        fields(where + ", form", form, (), ("heads", "rows", "fields", "before", "after"))
        rows = form.get("rows") or form.get("fields")
        require(rows, f"{where}: a form needs rows or fields")
        wide = len(form["heads"]) if form.get("heads") else 2
        require(bool(form.get("heads")) == bool(form.get("rows")), f"{where}: rows need heads")
        require(all(len(r) == wide for r in rows), f"{where}: every row of the form needs {wide} cells")
        clean = {k: v for k, v in form.items() if k not in ("rows", "fields")}
        clean["rows" if form.get("heads") else "fields"] = [[str(v or "") for v in r] for r in rows]
        return {
            "form": clean,
            "script": [" ".join(v for v in r if v) for r in clean.get("rows") or clean["fields"]],
        }
    if copy := spec.get("script"):
        return {"script": [line.strip() for line in str(copy).splitlines() if line.strip()]}
    return {}


class Book(Reading):
    def __init__(self, folder, ebook=False):
        self.folder = folder = Path(folder).resolve()
        self.ebook = ebook  # the electronic edition has the passages marked @ebook as well
        self.work = folder / ".aldus"
        self.spec = spec = load(folder / "book.yaml", needed=True)
        fields(
            "book.yaml",
            spec,
            ("title", "author"),
            ("subtitle", "subject", "cover", "front", "parts", "trees", "file", "language"),
        )
        self.title, self.author = str(spec["title"]), str(spec["author"])
        self.file = spec.get("file") or re.sub(r"[^\w]+", "-", self.title).strip("-")
        self.opening = spec.get("front", 0)
        self.divisions = spec.get("parts") or []
        for i, part in enumerate(self.divisions, 1):
            fields(f"book.yaml, part {i}", part, ("title", "chapters"), ("years", "text"))
            numbers(f"book.yaml, the chapters of part {i}", part["chapters"], 2)
        super().__init__(
            {
                "people": people(load(folder / "people.yaml", needed=True)),
                "documents": {},
                "maps": self.maps(),
                "tables": load(folder / "tables.yaml"),
                "urls": {},
            }
        )
        for key, table in self.data["tables"].items():
            fields(f"tables.yaml, {key}", table, ("title", "columns", "rows"), ("caption", "wide"))
            for column in table["columns"]:
                fields(f"tables.yaml, a column of {key}", column, ("share",), ("title", "align"))
        self.records = load(folder / "records.yaml")
        self.trees = spec.get("trees") or []
        for tree in self.trees:
            fields("book.yaml, trees", tree, ("root", "title"), ("note",))
            require(tree["root"] in self.people, f"book.yaml, trees: no person {tree['root']}")
        self.design = self.titled(spec.get("cover") or {})
        self.years, self.groups = {}, {}
        self.before = self.after = ()  # what the contents list ahead of the chapters and behind them
        self.used = {"tables": [], "maps": []}

    def titled(self, spec):
        fields("book.yaml, cover", spec, (), ("title", "picture", "box", "paper", "strength"))
        title = spec.get("title") or [self.title]
        require(1 <= len(title) <= 2, "book.yaml, cover: the title takes one line or two")
        picture = self.folder / spec["picture"] if spec.get("picture") else None
        require(not picture or picture.is_file(), f"book.yaml, cover: no picture {picture}")
        return cover.Design(
            title=tuple(map(str, title)),
            subtitle=self.spec.get("subtitle") or self.author,
            picture=picture,
            box=tuple(numbers("book.yaml, the box of the cover", spec["box"], 4))
            if "box" in spec
            else (),
            paper=tuple(spec.get("paper", (1, 1, 1))),
            strength=spec.get("strength", 1),
        )

    def maps(self):
        made = {}
        for key, spec in load(self.folder / "maps.yaml").items():
            where = f"maps.yaml, {key}"
            fields(where, spec, ("title", "file", "height"), ("caption", "wide"))
            file = self.folder / spec["file"]
            require(file.is_file() and file.suffix == ".pdf", f"{where}: no PDF at {file}")
            size = (W if spec.get("wide") else COL, float(spec["height"]))
            made[key] = {
                "title": spec["title"],
                "caption": spec.get("caption", ""),
                "file": file,
                "size": size,
            }
        return made

    # The words.
    def spans(self, value):
        """A line of copy in runs, with the people named in it."""
        out, end, text = [], 0, editorial(str(value))
        for m in NAME.finditer(text):
            require(m[1] in self.people, f"No person {m[1]} in people.yaml, named in: {text[:60]}")
            if m.start() > end:
                out.append({"text": text[end : m.start()]})
            out.append({"text": m[2], "id": m[1], "kind": self.people[m[1]]["kind"]})
            end = m.end()
        if end < len(text):
            out.append({"text": text[end:]})
        require("[[" not in "".join(p["text"] for p in out), "A broken name in: " + text[:60])
        return out

    def subjects(self, doc):
        """The people named in the title and captions of a record."""
        texts = [doc["title"], doc.get("intro"), *(f["note"] for f in doc["focus"])]
        return {pid for t in texts if t for pid in self.named(t)}

    def link(self, ref):
        """A source points to a web address, or to a record of this book that has one."""
        if not ref:
            return ""
        if ref not in self.data["urls"]:
            if ref in self.records:
                self.data["urls"][ref] = self.records[ref].get("url", "")
            else:
                self.data["urls"][ref] = web(f"The source {ref!r}", ref)
        return ref if self.data["urls"][ref] else ""

    # The records.
    def record(self, key):
        where = f"records.yaml, {key}"
        require(key in self.records, f"{where} is missing")
        spec = self.records[key]
        fields(
            where,
            spec,
            ("file", "title", "credit"),
            ("url", "hand", "show", "turn", "crop", "width", "caption", "passages")
            + ("script", "form", "levels", "drawing"),
        )
        source = self.folder / spec["file"]
        require(source.is_file(), f"{where}: no file at {source}")
        scan = negative(source, self.work / "gray")
        with Image.open(scan) as im:
            width, height = im.size
        turn = spec.get("turn")
        require(turn is None or turn in TURNS, f"{where}: turn is left, right or over")
        if turn in ("left", "right"):
            width, height = height, width
        show = spec.get("show")
        require(show is None or show in SHOW, f"{where}: show is one of {', '.join(SHOW)}")
        passages = spec.get("passages") or []
        require(
            len(passages) <= 26 and (show != "broad" or len(passages) == 2),
            f"{where}: check the passages",
        )
        # A page of type adds little to the passage quoted from it. A manuscript is shown with its page.
        doc = {
            "title": spec["title"],
            "credit": spec["credit"],
            "url": web(where, spec.get("url", "")),
            "src": str(scan),
            "width": width,
            "height": height,
            "source_sha256": sha(source),
            "image_sha256": sha(scan),
            "hand": bool(spec.get("hand")),
            "show": show or ("view" if spec.get("hand") else "passage"),
            "alone": show == "alone",
            "drawing": bool(spec.get("drawing")),
            "focus": [],
            **({TURNS[turn]: True} if turn else {}),
        }
        if spec.get("caption"):
            doc["intro"] = spec["caption"]
        if "crop" in spec:
            doc["frame"] = box(where + ", crop", spec["crop"], width, height)
        for letter, p in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", passages, strict=False):
            here = f"{where}, passage {letter}"
            fields(here, p, ("box",), ("title", "caption", "script", "form", "line", "exact"))
            doc["focus"].append(
                {
                    "letter": letter,
                    "box": box(here, p["box"], width, height),
                    "title": p.get("title", spec["title"]),
                    "note": p.get("caption", ""),
                    **script(here, p),
                    **{k: p[k] for k in ("line", "exact") if k in p},
                }
            )
        if passages:
            require("script" not in spec and "form" not in spec, f"{where}: transcribe each passage")
        else:
            doc |= script(where, spec)
            wide = spec.get("width", "column")
            measure = {"column": COL, "page": W}.get(wide, wide)
            require(
                isinstance(measure, (int, float)) and 36 <= measure <= W, f"{where}: check the width"
            )
            across = doc["frame"][2] if "frame" in doc else width
            require(
                across * 72 / measure >= SHARP,
                f"{where} is too small to print {measure:.0f} points wide",
            )
            doc["measure"] = measure
        if "levels" in spec:
            low, high = numbers(where + ", levels", spec["levels"], 2)
            require(0 <= low < high <= 255, f"{where}: levels run from 0 to 255")
            doc["levels"] = [int(low), int(high)]
        return doc

    # The chapters.
    def chapter(self, path):
        text = path.read_text(encoding="utf8")
        require(
            len(re.findall(r"^@ebook$", text, re.M)) == len(re.findall(r"^@end$", text, re.M)),
            "Close each @ebook with @end",
        )
        if self.ebook:
            text = re.sub(r"^@(?:ebook|end)$", "", text, flags=re.MULTILINE)
        else:
            text = re.sub(r"^@ebook\n.*?^@end$\n?", "", text, flags=re.DOTALL | re.MULTILINE)
        text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
        section = None
        for raw in re.split(r"\n\s*\n|\n(?=@)", text.strip()):
            block = " ".join(raw.split())
            if not block:
                continue
            try:
                if section is None:
                    section = self.open(block, path)
                else:
                    self.block(section, block)
            except ValueError as err:
                raise ValueError(f"{path.name}, at {block[:50]!r}: {err}") from err
        require(section, f"{path.name} is empty")

    def open(self, block, path):
        op, _, rest = block.partition(" ")
        values = [v.strip() for v in rest.split("|")]
        require(op == "#" and 1 <= len(values) <= 3, "Begin with # Title | Subtitle | Years")
        title, strap, years = (*values, "", "")[:3]
        require(title, "The chapter needs a title")
        key = re.sub(r"^\d+[-_ ]*", "", path.stem) or path.stem
        require(key not in {s.key for s in self.parts}, f"Two chapters are called {key}")
        s = Section(key, title, strap, max(0, len(self.parts) - self.opening + 1))
        self.parts.append(s)
        s.blocks.append(Block("chapter", s))
        self.years[key] = years
        self.groups[key] = next(
            (p["title"] for p in self.divisions if p["chapters"][0] <= s.number <= p["chapters"][1]), ""
        )
        return s

    def block(self, s, block):
        op, _, rest = block.partition(" ")
        values = [v.strip() for v in rest.split("|")]
        add = s.blocks.append
        if op == "##":
            add(Block("heading", rest, usage=self.named(rest)))
        elif op == "@break":
            add(Block("turn", None))
        elif op == "@record":
            key, here = values[0], values[1:] == ["here"]
            require(here or len(values) == 1, "Write @record key, or @record key | here")
            require(key not in self.docs, f"The record {key} is already in the book")
            self.data["documents"][key] = self.record(key) | {"here": here}
            self.docs[key] = 0
            add(Block("plate", key))
        elif op in ("@map", "@table"):
            held = self.used[op[1:] + "s"]
            require(rest in self.data[op[1:] + "s"], f"No {op[1:]} called {rest}")
            require(rest not in held, f"The {op[1:]} {rest} is already in the book")
            held.append(rest)
            add(Block(op[1:], rest))
        elif op == "@date":
            when, _, copy = rest.partition("|")
            require(when.strip() and copy.strip(), "Write @date When | What happened")
            add(Block("event", (copy.strip(), when.strip()), usage=self.named(copy)))
        elif op == "@call":
            add(Block("call", rest, usage=self.named(rest)))
        elif op == "@verse":
            add(Block("verse", values))
        elif op in ("@note", "@aside", "@source"):
            # A note and an aside belong to the words in their first field. A source has a label.
            require(2 <= len(values) <= 3 and all(values[:2]), f"Write {op} First | Text | Link")
            first, copy, ref = (*values, "")[:3]
            n = len(s.notes)
            s.notes[n] = (first if op == "@source" else "", copy, self.link(ref))
            s.places[n] = {
                "@note": ("foot", first),
                "@aside": ("aside", first),
                "@source": ("end", ""),
            }[op]
        else:
            require(not op.startswith(("@", "#")), f"Unknown instruction {op}")
            add(Block("body", (block, ""), usage=self.named(block)))

    def read(self):
        paths = sorted((self.folder / "chapters").glob("*.md"))
        require(paths, f"No chapters in {self.folder / 'chapters'}")
        for path in paths:
            self.chapter(path)
        require(
            0 <= self.opening < len(self.parts), "book.yaml: front counts the sections before chapter 1"
        )
        for s in self.parts:
            flow.passage(s.blocks)
        self.data["maps"] = {k: v for k, v in self.data["maps"].items() if k in self.used["maps"]}
        return self

    def prepare(self):
        """Measure the writing on the scans, then even out their light."""
        documents = self.data["documents"]
        file = self.work / "legibility.json"
        legible.update(documents, file)
        self.light()
        legible.Measures(file).straighten(documents)
        return self

    def light(self):
        rows = {k: d for k, d in self.data["documents"].items() if d["focus"] and "levels" not in d}
        # Printed passages set the ink and the paper of their page. Two records may share a scan.
        printed = {}
        for doc in rows.values():
            if not doc["hand"]:
                boxes = (tuple(map(round, b)) for b in source_regions(doc))
                printed.setdefault(doc["image_sha256"], set()).update(boxes)
        for doc in rows.values():
            places = None if doc["hand"] else printed[doc["image_sha256"]]
            even = light.display(doc["src"], doc["image_sha256"], self.work / "light", printed=places)
            doc["src"] = str(even)
            doc["light"] = light.PRINT if places else light.RECIPE


def source_regions(doc):
    """The rectangles a record shows, in the pixels of its file, before any quarter turn."""
    w, h = doc["width"], doc["height"]
    boxes = [f["box"] for f in doc["focus"]] or [doc.get("frame", (0, 0, w, h))]
    for x, y, a, b in boxes:
        if doc.get("half_turn"):
            yield w - x - a, h - y - b, a, b
        elif doc.get("clockwise"):
            yield y, w - x - a, b, a
        elif doc.get("counterclockwise"):
            yield h - y - b, x, b, a
        else:
            yield x, y, a, b
