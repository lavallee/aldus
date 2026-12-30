"""Write a book of this press for an e-reader, as one EPUB 3 file.

Pictures are gray and no wider than the screen of a Kindle Oasis, 1264 pixels. Each
record is cut to the passage its caption describes. A passage that is long and thin,
such as one line of a census, is cut into two or three overlapping pieces set one
under another, so that the writing can be read.
"""

from __future__ import annotations

import html
import io
import re
import zipfile
from hashlib import sha256
from pathlib import Path

import pymupdf
from PIL import Image

from . import legible, margins
from .book import NAME, Book
from .common import require
from .galley import SUP

SCREEN = (1264, 1680)
THIN = 5.2  # wider than this many times its height, a passage is divided
LAP = 0.04
STAMP = "2026-01-01T00:00:00Z"
CSS = """
body{margin:0 .4em;line-height:1.4}
h1{font-size:1.55em;line-height:1.2;margin:1.2em 0 .2em;font-weight:normal;text-align:left}
h2{font-size:1.15em;line-height:1.25;margin:1.6em 0 .5em;text-align:left;page-break-after:avoid}
p{margin:0;text-indent:1.3em}
p.first,p.sub,p.kind,p.part,.notes p,figcaption p{text-indent:0}
p.kind{font-size:.75em;letter-spacing:.08em;margin-top:1.5em}
p.sub{font-size:.85em;margin:0 0 1.6em}
p.part{margin:1.2em 0;font-size:1.05em}
p.table{margin-top:1.6em;text-indent:0;page-break-after:avoid}
p.verse{margin:1em 0 1em 1.3em;text-indent:0;font-style:italic}
p.date{margin:.5em 0 .5em 1.3em;text-indent:-1.3em}
hr{border:0;margin:1em auto}
figure{margin:1.4em 0;page-break-inside:avoid;text-align:center}
figure img{width:100%;height:auto;margin:0 0 .25em}
figcaption{text-align:left;font-size:.8em;line-height:1.35;margin-top:.3em}
figcaption p.credit,.credit{font-size:.9em}
table{width:100%;border-collapse:collapse;font-size:.8em;line-height:1.3;margin:.4em 0}
th,td{text-align:left;vertical-align:top;padding:.3em .5em .3em 0;border-bottom:1px solid #999}
.right{text-align:right}
.notes{margin-top:2em;border-top:1px solid #777;font-size:.8em}
.notes h2{font-size:1em;margin:.8em 0 .4em}
.notes p{margin:.35em 0}
sup{font-size:.7em;line-height:0}
sup a,.notes a.back{text-decoration:none}
.typed{background:#eee;padding:.4em .6em;margin:.4em 0 0}
.typed p{margin:0 0 .15em 1em;text-indent:-1em}
ol{padding-left:1.2em}li{margin:.3em 0}
"""


def jpeg(im):
    im = im.convert("L")
    if im.width > SCREEN[0] or im.height > SCREEN[1]:
        im.thumbnail(SCREEN, Image.LANCZOS)
    held = io.BytesIO()
    im.save(held, "JPEG", quality=82, optimize=True)
    return held.getvalue()


def pieces(im):
    """A thin passage in two or three overlapping parts, the rest as they are."""
    n = 1 if im.width < 700 else min(3, max(1, round(im.width / im.height / THIN)))
    if n == 1:
        return [im]
    step, lap = im.width / n, im.width * LAP
    return [
        im.crop(
            (round(max(0, i * step - lap)), 0, round(min(im.width, (i + 1) * step + lap)), im.height)
        )
        for i in range(n)
    ]


class Epub:
    def __init__(self, book):
        self.book = book
        self.title, self.author = book.title, book.author
        self.uid = "urn:aldus:" + sha256(f"{book.title}|{book.author}".encode()).hexdigest()[:24]
        self.language = book.spec.get("language", "en")
        self.maps = book.data["maps"]
        self.files, self.order, self.nav = {}, [], []

    def words(self, text):
        def name(m):
            person = self.book.people.get(m[1], {})
            label = html.escape(m[2], quote=False)
            return f"<b>{label}</b>" if person.get("kind") == "line" else label

        out, at = [], 0
        for m in NAME.finditer(text):
            out += [html.escape(text[at : m.start()], quote=False), name(m)]
            at = m.end()
        out.append(html.escape(text[at:], quote=False))
        done = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", "".join(out))
        done = re.sub(r"\*([^*]+)\*", r"<i>\1</i>", done)
        require("[[" not in done, "A name was left unmarked: " + text[:60])
        return done

    def page(self, name, title, body):
        self.files[name + ".xhtml"] = (
            '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
            f'xml:lang="{self.language}" lang="{self.language}"><head><title>{html.escape(title)}</title>'
            f'<link rel="stylesheet" type="text/css" href="style.css"/></head><body>{body}</body></html>\n'
        ).encode()
        self.order.append(name)

    def typed(self, script):
        """A transcription line by line, or as a table with the headings of its form."""
        if not isinstance(script, dict):
            return "".join(f"<p>{self.words(row)}</p>" for row in script)

        def lines(rows):
            return "".join(f"<p>{self.words(row)}</p>" for row in rows)

        def row(cells, tag="td"):
            return "<tr>" + "".join(f"<{tag}>{self.words(v)}</{tag}>" for v in cells) + "</tr>"

        if "rows" in script:
            body = row(script["heads"], "th") + "".join(map(row, script["rows"]))
        else:
            body = "".join(
                f"<tr><th>{self.words(a)}</th><td>{self.words(b)}</td></tr>"
                for a, b in script["fields"]
            )
        return f"{lines(script.get('before', ()))}<table>{body}</table>{lines(script.get('after', ()))}"

    def figure(self, stem, images, title, caption, credit="", url="", script=()):
        tags = []
        for i, im in enumerate(images):
            file = f"images/{stem}{'-' + str(i + 1) if len(images) > 1 else ''}.jpg"
            self.files[file] = jpeg(im)
            alt = html.escape(re.sub(r"[*]", "", NAME.sub(r"\2", title)))
            tags.append(f'<img src="{file}" alt="{alt}"/>')
        text = f"<p><b>{self.words(title)}</b></p>"
        if caption:
            text += f"<p>{self.words(caption)}</p>"
        if script:
            text += f'<div class="typed">{self.typed(script)}</div>'
        if credit:
            line = self.words(credit.rstrip(".") + ".")
            line = f'<a href="{html.escape(url)}">{line}</a>' if url else line
            text += f'<p class="credit">{line}</p>'
        return f"<figure>{''.join(tags)}<figcaption>{text}</figcaption></figure>"

    def record(self, key):
        """A record as its passages, each with its own caption, or whole where it has none."""
        doc = self.book.data["documents"][key]
        whole = legible.upright(doc)
        if not doc["focus"]:
            if box := doc.get("frame"):
                whole = whole.crop((box[0], box[1], box[0] + box[2], box[1] + box[3]))
            typed = doc.get("form") or doc.get("script", ())
            return self.figure(
                key, [whole], doc["title"], doc.get("intro", ""), doc["credit"], doc["url"], typed
            )
        out = [f"<p>{self.words(doc['intro'])}</p>"] if doc.get("intro") else []
        for f in doc["focus"]:
            x, y, w, h = f["box"]
            pad = round(0.006 * whole.width)
            area = (
                max(0, x - pad),
                max(0, y - pad),
                min(whole.width, x + w + pad),
                min(whole.height, y + h + pad),
            )
            cut = pieces(whole.crop(area))
            stem = key + ("-" + f["letter"].lower() if len(doc["focus"]) > 1 else "")
            typed = f.get("form") or f.get("script", ())
            out.append(self.figure(stem, cut, f["title"], f["note"], doc["credit"], doc["url"], typed))
        return "".join(out)

    def map(self, key):
        page = self.maps[key]
        pdf = pymupdf.open(page["file"])[0]
        zoom = SCREEN[0] / pdf.rect.width
        pix = pdf.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
        im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        return self.figure("map-" + key, [im], page["title"], page.get("caption", ""))

    def table(self, key):
        spec = self.book.data["tables"][key]
        side = [' class="right"' if c.get("align") == "right" else "" for c in spec["columns"]]

        def row(cells, tag):
            pairs = zip(cells, side, strict=True)
            return (
                "<tr>" + "".join(f"<{tag}{s}>{self.words(str(v))}</{tag}>" for v, s in pairs) + "</tr>"
            )

        titles = [c.get("title", "") for c in spec["columns"]]
        head = row(titles, "th") if any(titles) else ""
        body = "".join(row(r, "td") for r in spec["rows"])
        caption = (
            f'<p class="first credit">{self.words(spec["caption"])}</p>' if spec.get("caption") else ""
        )
        return f'<p class="table"><b>{self.words(spec["title"])}</b></p><table>{head}{body}</table>{caption}'

    def chapter(self, s):
        book, out, fresh = self.book, [], True
        marks, copy = margins.number(s)
        for i, b in enumerate(s.blocks):
            said = self.numbered(copy.get(i, b.value[0])) if b.kind in ("body", "event") else ""
            kind = b.kind
            if kind == "chapter":
                sub = " · ".join(x for x in (self.words(s.strap), book.years[s.key]) if x)
                mark = f'<p class="kind">CHAPTER {s.number}</p>' if s.number else ""
                out.append(f'{mark}<h1>{self.words(s.title)}</h1><p class="sub">{sub}</p>')
                fresh = True
            elif kind == "heading":
                out.append(f"<h2>{self.words(b.value)}</h2>")
                fresh = True
            elif kind == "verse":
                out.append(f'<p class="verse">{"<br/>".join(map(self.words, b.value))}</p>')
                fresh = True
            elif kind == "call":
                out.append(f'<p class="part"><i>{self.words(b.value)}</i></p>')
            elif kind == "turn":
                out.append("<hr/>")
                fresh = True
            elif kind == "plate":
                out.append(self.record(b.value))
            elif kind == "map":
                out.append(self.map(b.value))
            elif kind == "table":
                out.append(self.table(b.value))
            elif kind == "event":
                out.append(f'<p class="date"><b>{self.words(b.value[1])}.</b> {said}</p>')
            elif kind == "body":
                out.append(f"<p{' class=' + chr(34) + 'first' + chr(34) if fresh else ''}>{said}</p>")
                fresh = False
            else:
                raise ValueError(f"Unknown block {kind}")
        out += self.notes(s, marks)
        self.page(s.key, s.title, "".join(out))
        self.nav.append((int(bool(s.number and book.groups[s.key])), s.title, s.key))

    def numbered(self, text):
        """A raised number leads to its note, and the note leads back."""

        def link(m):
            return f'<sup><a epub:type="noteref" id="at{m[1]}" href="#n{m[1]}">{m[1]}</a></sup>'

        return re.sub(SUP[0] + r"(\d+)" + SUP[1], link, self.words(text))

    def notes(self, s, marks):
        def line(copy, ref):
            url = self.book.data["urls"].get(ref, "") if ref else ""
            more = f' <a href="{html.escape(url)}">View the record</a>.' if url else ""
            return self.words(copy) + more

        numbered = [
            f'<p id="n{m.n}" epub:type="footnote"><a class="back" href="#at{m.n}">{m.n}</a>. {line(m.text, m.ref)}</p>'
            for m in marks
        ]
        rest = [s.notes[i] for i, (kind, _) in s.places.items() if kind == "end"]
        listed = [f"<p><b>{self.words(label)}.</b> {line(copy, ref)}</p>" for label, copy, ref in rest]
        for title, rows in (("Notes", numbered), ("Sources", listed)):
            if rows:
                yield f'<section class="notes"><h2>{title}</h2>{"".join(rows)}</section>'

    def cover(self, printed):
        """The title page of the printed book, in gray."""
        with pymupdf.open(printed) as pdf:
            zoom = SCREEN[0] / pdf[0].rect.width
            pix = pdf[0].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
        self.files["images/cover.jpg"] = jpeg(
            Image.frombytes("L", (pix.width, pix.height), pix.samples)
        )
        alt = html.escape(self.title)
        self.page("cover", self.title, f'<figure><img src="images/cover.jpg" alt="{alt}"/></figure>')

    def trees(self):
        """Each tree as a nested list, from the youngest back."""
        people = self.book.people

        def branch(pid):
            p = people[pid]
            up = [k for k in p["parents"] if k]
            facts = "".join(", " + html.escape(f) for f in p["facts"])
            doubt = " (parents probable)" if p["probable"] and up else ""
            more = f"<ul>{''.join(map(branch, up))}</ul>" if up else ""
            return f"<li><b>{html.escape(p['name'])}</b>{facts}{doubt}{more}</li>"

        for i, tree in enumerate(self.book.trees, 1):
            title = html.escape(tree["title"])
            note = "Each person’s parents are listed below them."
            self.page(
                f"tree{i}",
                title,
                f'<h1>{title}</h1><p class="first">{note}</p><ul>{branch(tree["root"])}</ul>',
            )
            self.nav.append((0, tree["title"], f"tree{i}"))

    def part(self, i, part):
        title = html.escape(part["title"])
        years = f'<p class="kind">{html.escape(str(part["years"]))}</p>' if part.get("years") else ""
        text = f'<p class="part">{self.words(part["text"])}</p>' if part.get("text") else ""
        self.page(f"part{i}", part["title"], f"{years}<h1>{title}</h1>{text}")
        self.nav.append((0, part["title"], f"part{i}"))

    def make(self, printed):
        self.cover(printed)
        for s in self.book.parts:
            for i, part in enumerate(self.book.divisions, 1):
                if s.number and part["chapters"][0] == s.number:
                    self.part(i, part)
            self.chapter(s)
        self.trees()
        return self

    def contents(self):
        rows, inside = [], False
        for depth, title, name in self.nav:
            item = f'<a href="{name}.xhtml">{html.escape(NAME.sub(r"\2", title))}</a>'
            if depth and not inside:
                rows[-1] = rows[-1].removesuffix("</li>") + "<ol>"
                inside = True
            elif not depth and inside:
                rows.append("</ol></li>")
                inside = False
            rows.append(f"<li>{item}</li>")
        if inside:
            rows.append("</ol></li>")
        return "".join(rows)

    def save(self, path):
        nav = (
            '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en" '
            'xml:lang="en"><head><title>Contents</title><link rel="stylesheet" type="text/css" href="style.css"/>'
            f'</head><body><nav epub:type="toc" id="toc"><h1>Contents</h1><ol>{self.contents()}</ol></nav></body></html>\n'
        )
        points = "".join(
            f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{html.escape(NAME.sub(r"\2", t))}</text></navLabel>'
            f'<content src="{name}.xhtml"/></navPoint>'
            for i, (_, t, name) in enumerate(self.nav, 1)
        )
        ncx = (
            '<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
            f'<head><meta name="dtb:uid" content="{self.uid}"/></head><docTitle><text>{html.escape(self.title)}</text></docTitle>'
            f"<navMap>{points}</navMap></ncx>\n"
        )
        items = [
            '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
            '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
            '<item id="css" href="style.css" media-type="text/css"/>',
        ]
        for name in self.files:
            if name.endswith(".xhtml"):
                items.append(
                    f'<item id="{name[:-6]}" href="{name}" media-type="application/xhtml+xml"/>'
                )
            else:
                mark = ' properties="cover-image"' if name == "images/cover.jpg" else ""
                items.append(
                    f'<item id="i-{Path(name).stem}" href="{name}" media-type="image/jpeg"{mark}/>'
                )
        spine = '<itemref idref="cover"/><itemref idref="nav"/>'
        spine += "".join(f'<itemref idref="{n}"/>' for n in self.order if n != "cover")
        opf = (
            '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
            f'unique-identifier="uid" xml:lang="en"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:identifier id="uid">{self.uid}</dc:identifier><dc:title>{html.escape(self.title)}</dc:title><dc:language>{self.language}</dc:language>'
            f"<dc:creator>{html.escape(self.author)}</dc:creator>"
            f'<meta property="dcterms:modified">{STAMP}</meta><meta name="cover" content="i-cover"/></metadata>'
            f'<manifest>{"".join(items)}</manifest><spine toc="ncx">{spine}</spine></package>\n'
        )
        container = (
            '<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
            "</rootfiles></container>\n"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as z:

            def put(name, data, how=zipfile.ZIP_DEFLATED):
                info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                info.compress_type = how
                z.writestr(info, data)

            put("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
            put("META-INF/container.xml", container)
            put("OEBPS/content.opf", opf)
            put("OEBPS/nav.xhtml", nav)
            put("OEBPS/toc.ncx", ncx)
            put("OEBPS/style.css", CSS)
            for name, data in self.files.items():
                put(
                    "OEBPS/" + name,
                    data,
                    zipfile.ZIP_STORED if name.endswith(".jpg") else zipfile.ZIP_DEFLATED,
                )
        return path


def write_book(folder, printed):
    book = Book(folder, ebook=True).read().prepare()
    return Epub(book).make(printed).save(printed.with_suffix(".epub"))
