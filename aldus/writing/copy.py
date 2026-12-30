"""A chapter as a reader meets it: numbered paragraphs, with the markup taken off."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import yaml

from ..book import NAME, load
from ..common import require

END = re.compile(r"(?<=[.!?])[”’)]*\s+(?=[“‘(]*[A-Z0-9])")
SHORT = re.compile(r"\b(?:Mr|Mrs|Dr|St|No|Jr|Sr|Rev|Capt|c|p|pp|[A-Z])\.$")
OP = re.compile(r"\n\s*\n|\n(?=@)")
QUOTED = re.compile(r"“([^”]+)”")


@dataclass
class Paragraph:
    n: int
    text: str
    people: list = field(default_factory=list)  # (id, printed name), in order
    kind: str = "text"  # or caption, transcription, table, note, aside


@dataclass
class Copy:
    key: str
    title: str
    paragraphs: list
    heads: dict  # paragraph number -> the heading above it

    @property
    def text(self):
        return [p for p in self.paragraphs if p.kind == "text"]

    def page(self, last=None, notes=False):
        """The chapter from its start to paragraph LAST, and nothing after it."""
        out = [f"# {self.title}"]
        for p in self.paragraphs:
            if last and p.n > last:
                break
            if p.kind == "note" and not notes:
                continue
            if p.n in self.heads:
                out.append("## " + self.heads[p.n])
            out.append(f"({p.n}) " + ("" if p.kind == "text" else f"[{p.kind}] ") + p.text)
        return "\n\n".join(out)

    def find(self, words, kinds=("text",)):
        """The first paragraph with these words, or None."""
        want = plain(words)
        return next((p.n for p in self.paragraphs if p.kind in kinds and want in plain(p.text)), None)


@dataclass
class Source:
    key: str
    title: str
    made: str  # when, and by whom: how near this source stands to the event
    text: str  # its exact words
    notes: str  # yours


def plain(s):
    s = NAME.sub(r"\2", str(s)).replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s.replace("*", "")).strip().lower()


def sentences(text):
    out = []
    for piece in END.split(text):
        if out and SHORT.search(out[-1]):
            out[-1] += " " + piece
        else:
            out.append(piece)
    return [s for s in out if s.strip()]


def chapters(folder):
    paths = sorted((folder / "chapters").glob("*.md"))
    require(paths, f"No chapters in {folder / 'chapters'}")
    return paths


def named(folder, name, new=False):
    """A chapter by its file name, or by the part of it after the number. NEW may not exist yet."""
    for path in chapters(folder):
        if name in (path.stem, path.name, re.sub(r"^\d+[-_ ]*", "", path.stem)):
            return path
    if new and re.fullmatch(r"[\w-]+(\.md)?", name):
        return folder / "chapters" / (name.removesuffix(".md") + ".md")
    raise ValueError(f"No chapter called {name} in {folder / 'chapters'}")


def parse(folder, path, raw=None):
    records, tables = load(folder / "records.yaml"), load(folder / "tables.yaml")
    raw = path.read_text(encoding="utf8") if raw is None else raw
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.DOTALL)
    copy, head = Copy(path.stem, path.stem, [], {}), None

    def add(text, kind="text"):
        nonlocal head
        p = Paragraph(len(copy.paragraphs) + 1, NAME.sub(r"\2", text), NAME.findall(text), kind)
        copy.paragraphs.append(p)
        if head:
            copy.heads[p.n], head = head, None

    for block in OP.split(raw.strip()):
        block = " ".join(block.split())
        op, _, rest = block.partition(" ")
        cells = [v.strip() for v in rest.split("|")]
        if op == "#":
            copy.title = ". ".join(v for v in cells if v)
        elif op == "##":
            head = rest
        elif op == "@record" and (rest := rest.partition("|")[0].strip()) in records:
            r = records[rest]
            words = [r["title"], r.get("caption"), *(p.get("caption") for p in r.get("passages") or [])]
            add(" / ".join(str(w) for w in words if w), "caption")
            for part in (r, *(r.get("passages") or [])):
                if part.get("script"):
                    add(" ".join(str(part["script"]).split()), "transcription")
        elif op == "@table" and rest in tables:
            t = tables[rest]
            rows = "; ".join(", ".join(str(v) for v in row) for row in t["rows"])
            add(f"{t['title']}: {rows}", "table")
        elif op == "@date":
            add(rest.replace("|", ":", 1))
        elif op in ("@call", "@verse"):
            add(rest)
        elif op in ("@note", "@aside") and len(cells) > 1:
            add(cells[1], op[1:])
        elif block and not op.startswith("@"):
            add(block)
    return copy


def sources(folder):
    """The evidence: one file each in sources/, with a short head in YAML and then the words."""
    found = {}
    for path in sorted((folder / "sources").glob("*.md")):
        part = re.match(r"---\n(.*?)\n---\n(.*)", path.read_text(encoding="utf8"), re.DOTALL)
        require(part, f"{path.name}: begin with a head between two lines of ---")
        head = yaml.safe_load(part[1]) or {}
        require(head.get("title"), f"{path.name}: the head needs a title")
        text, _, notes = part[2].partition("\n## Notes\n")
        require(text.strip() or notes.strip(), f"{path.name} has no words in it")
        made = str(head.get("made", ""))
        found[path.stem] = Source(path.stem, str(head["title"]), made, text.strip(), notes.strip())
    return found


def shown(rows):
    """The sources as a reader or a writer is given them."""
    out = []
    for s in rows:
        out.append(f'<source id="{s.key}" title="{s.title}" made="{s.made}">\n{s.text}')
        out.append((f"\n[The author’s notes]\n{s.notes}\n" if s.notes else "") + "</source>")
    return "\n".join(out)
