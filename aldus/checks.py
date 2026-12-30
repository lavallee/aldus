"""Read a finished PDF back and compare it with the book it was made from.

The layout says what should be on each page. These checks look at what is there: every
line of text, note, transcription, scan and link, the margins, and the ink.
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from hashlib import sha256
from math import ceil
from pathlib import Path
from urllib.parse import urlsplit

import pikepdf
import pymupdf

from . import cover, directory
from .book import source_regions
from .common import command, require, sha
from .figures import OUT, SHARP
from .flow import SIZE
from .galley import RISE, SMALL
from .legible import HAND, PRINT
from .margins import number
from .mono import drawings, press_ink
from .sheet import END, INSIDE, OUTSIDE, PAPER, TOP, W, offset

COLOR = (1,)  # the title page. Everything after it prints in black
PAINT = {"rg", "RG", "k", "K", "cs", "CS", "sc", "SC", "scn", "SCN", "sh"}


def blank(pix, bounds):
    fraction, most = pix.color_topusage(clip=bounds)
    return fraction == 1 and most == b"\xff"


def ink(file, pages, empty):
    """Ghostscript separates the plates. Only the title page may use color."""

    def measure(first):
        span = (f"-dFirstPage={first}", f"-dLastPage={min(pages, first + step - 1)}")
        return command("gs", "-dSAFER", "-sDEVICE=inkcov", "-q", *span, "-o", "-", file).splitlines()

    step = ceil(pages / 4)
    with ThreadPoolExecutor(4) as pool:
        result = [line for part in pool.map(measure, range(1, pages + 1, step)) for line in part]
    require(len(result) == pages, "Ghostscript did not read every page")
    for n, line in enumerate(result, 1):
        cyan, magenta, yellow, black = (float(v) for v in line.split()[:4])
        require((black > 0) == (n not in empty), f"Check the ink on page {n}")
        require(
            (n in COLOR) == (cyan + magenta + yellow > 0), f"Unexpected color, or none, on page {n}"
        )
    return pages - len(COLOR) - len(empty)


def structure(pdf, pages):
    # pikepdf 10 leaves sys.stderr pointing at a buffer here, and later messages would be lost.
    with redirect_stderr(sys.stderr):
        faults = pdf.check_pdf_syntax()
    require(len(pdf.pages) == pages and not faults, f"The PDF is damaged: {faults}")
    prefs = pdf.Root.ViewerPreferences
    require(
        str(prefs.PrintScaling) == "/None" and str(prefs.Duplex) == "/DuplexFlipLongEdge",
        "The PDF should ask for actual size and long-edge duplex",
    )


def neutral(stream, n):
    colored = any(str(op) in PAINT for _, op in pikepdf.parse_content_stream(stream))
    group = stream.get("/Group", {}).get("/CS", "/DeviceGray")
    require(not colored and group == "/DeviceGray", f"Color on page {n}")


def geometry(p, n, empty):
    """White margins, measured on the rendered page."""
    require(not p.rotation and tuple(p.rect) == (0, 0, *PAPER), f"Page {n} is not US Letter")
    x = offset(n)
    left, right = (x, x + W + OUT) if n % 2 else (x - OUT, x + W)
    top = 45
    if n == 1:
        left, top, right = x + cover.FRAME[0], cover.FRAME[1] - 2, x + cover.FRAME[0] + cover.FRAME[2]
    pix = p.get_pixmap(colorspace=pymupdf.csGRAY, annots=False)
    wide, high = PAPER
    edges = (0, 0, left - 2, high), (right + 2, 0, wide, high), (0, 0, wide, top), (0, 758, wide, high)
    require(all(blank(pix, edge) for edge in edges), f"Something reaches into the margin of page {n}")
    require(
        blank(pix, (x, 45, x + W, END)) == empty, f"Page {n} is blank" if not empty else f"Ink on {n}"
    )


def readable(shown, typed):
    """Every enlarged passage has to be readable at the size it is printed."""
    if shown["key"] in typed or shown["ppi"] <= SHARP + 0.5:
        return shown["pitch"] >= 5.4  # typed below, or as large as the scan allows
    size = HAND - 0.6 if shown["hand"] else PRINT
    if not shown["hand"] and shown["region"][3] < 1.6 * shown["pitch"]:
        size = 6.2  # a single line has no neighbors to crowd it
    elif shown["hand"] and shown["region"][2] >= W - 0.1:
        size = 8.4  # small writing already as wide as the page allows
    return shown["pitch"] >= size - 0.05


def regions(card, maps, typed):
    """The pictures of a page keep to its frame and clear of each other, and can be read."""
    n, seen = card["n"], []
    low, high = (0, W + OUT) if n % 2 else (-OUT, W)

    def add(x, y, w, h):
        inside = x >= low - 0.01 and x + w <= high + 0.01 and y >= TOP - 0.01 and y + h <= END + 0.6
        require(inside, f"A picture runs out of page {n}")
        for a, b, c, d in seen:
            clear = max(x, a) >= min(x + w, c) - 0.05 or max(y, b) >= min(y + h, d) - 0.05
            require(clear, f"Pictures overlap on page {n}")
        seen.append((x, y, x + w, y + h))

    for _, _, x, y, w, h in maps:
        add(x - offset(n), y, w, h)
    for item in card.get("art", ()):
        if item["overview"]:
            add(*item["overview"])
        for d in item["details"]:
            add(*d["region"])
            shown = d | {"key": (item["key"], d["letter"])}
            require(
                item["loose"] or readable(shown, typed),
                f"Passage {d['letter']} of {item['key']} is too small to read on page {n}. "
                "Choose a narrower box, or give a transcription",
            )


def type_on(page, n, locations):
    """Compare each line that was set with the letters and positions in the PDF."""
    rows, sizes, left = defaultdict(list), {row[-1] for row in locations}, offset(n)
    for block in page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block["lines"]:
            for span in line["spans"]:
                x, y, r, b = span["bbox"]
                inside = x >= left - OUT - 1 and r <= left + W + OUT + 1 and y >= 32 and b <= 759
                require(inside, f"Type outside the frame of page {n}")
                s = "".join(c["c"] for c in span["chars"])
                bad = [u for u in ("\ufffd", "\x00", "[[", "]]") if u in s]
                require(not bad, f"A missing letter or loose markup on page {n}: {s}")
                size, drop = span["size"], 0
                if abs(size - SIZE * SMALL) < 0.01 and s.strip().isdigit():
                    size, drop = SIZE, SIZE * RISE  # a note number belongs to the line below it
                if any(abs(size - v) < 0.01 for v in sizes):
                    for c in span["chars"]:
                        cx, cy = c["origin"][0], c["origin"][1] + drop
                        rows[round(cy)].append((cx - left, cy, c["c"], c["bbox"][2] - left, size))
    for x, y, width, wanted, size in locations:
        found = sorted(
            a
            for j in range(round(y) - 1, round(y) + 2)
            for a in rows[j]
            if abs(a[1] - y) < 0.06 and abs(a[4] - size) < 0.01 and x - 0.1 <= a[0] < x + width + 0.1
        )
        text = "".join(a[2] for a in found).replace("\xa0", " ")
        require(text == wanted.replace("\xa0", " "), f"Page {n} should read {wanted!r}, not {text!r}")
        require(found[-1][3] <= x + width + 0.1, f"A line runs over on page {n}: {wanted!r}")


def squeeze(text):
    return "".join(text.split())


def destinations(page, n, total):
    local, web = set(), set()
    for link in page.get_links():
        if link["kind"] == pymupdf.LINK_GOTO:
            require(0 <= link.get("page", -1) < total, f"A link on page {n} leads nowhere")
            local.add(link["page"] + 1)
        else:
            address = urlsplit(link.get("uri", ""))
            good = address.scheme in ("http", "https") and address.hostname and "." in address.hostname
            require(good, f"Check the web address on page {n}: {link.get('uri')}")
            web.add(link["uri"])
    return local, web


def notes(book, cards, doc):
    """A number in the text and its note share a page, and every source is listed."""
    totals = Counter(notes=0, explanations=0, sources=0)
    for s in book.parts:
        every, _ = number(s)
        marks = [m for m in every if m.kind == "foot"]
        asides = [squeeze(m.text.replace("*", "")) for m in every if m.kind == "aside"]
        seen, listed, explained = [], Counter(), 0
        for n in range(s.start, s.stop + 1):
            page, card = doc[n - 1], cards[n - 1]
            raised = sorted(
                int(span["text"])
                for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]
                for line in block["lines"]
                for span in line["spans"]
                if abs(span["size"] - SIZE * SMALL) < 0.02 and span["text"].strip().isdigit()
            )
            text = squeeze(page.get_text())
            for i in raised:
                require(0 < i <= len(marks), f"Unknown note {i} on page {n}")
                copy = squeeze(marks[i - 1].text.replace("*", ""))
                require(str(i) + copy in text, f"Note {i} is not on page {n}")
            require(len(card.get("notes", ())) == len(raised), f"A note without its number on page {n}")
            require(
                sum(a in text for a in asides) == card.get("asides", 0), f"Explanations on page {n}"
            )
            explained += card.get("asides", 0)
            seen += raised
            listed.update(card.get("sources", ()))
        ends = Counter(s.notes[i][0] for i, (kind, _) in s.places.items() if kind == "end")
        require(
            seen == list(range(1, len(marks) + 1)), f"The notes of {s.title} are out of order: {seen}"
        )
        require(explained == len(asides), f"An explanation is missing from {s.title}")
        if s.number:
            require(listed == ends, f"A source is missing from {s.title}")
        else:
            back = squeeze("".join(doc[p.n - 1].get_text() for p in listed_pages(book)))
            for i, (kind, _) in s.places.items():
                if kind == "end":
                    require(
                        squeeze(s.notes[i][1].replace("*", "")) in back,
                        f"A source of {s.title} is lost",
                    )
        totals.update(notes=len(marks), explanations=len(asides), sources=sum(ends.values()))
    return totals


def listed_pages(book):
    return next((s.pages for s in book.after if s.key == "notes"), [])


def cells(place):
    """A transcription line by line, or cell by cell where it is set as a table."""
    form = place.get("form")
    if not form:
        return place["script"]
    rows = [*form.get("rows", ()), *form.get("fields", ())]
    parts = [*form.get("before", ()), *form.get("heads", ()), *(v for r in rows for v in r)]
    return [v for v in (*parts, *form.get("after", ())) if v]


def transcriptions(book, cards, doc):
    """Every transcription is printed whole, on the page with its record."""
    count = 0
    for key, record in book.data["documents"].items():
        text = squeeze(doc[book.docs[key] - 1].get_text())
        for place in (record, *record["focus"]):
            if "script" in place:
                whole = all(squeeze(row) in text for row in cells(place))
                require(whole, f"The transcription of {key} is not whole on page {book.docs[key]}")
                count += 1
    return count


def scans(book, file, report):
    """Each picture is the scan it should be, unchanged, in gray, with nothing missing."""
    records, cards = book.data["documents"], report["pages"]
    digests = defaultdict(set)
    for key, d in records.items():
        digests[sha(Path(d["src"]))].add(key)
    if book.design.picture:
        digests[sha(cover.art(book.design, book.work / "cover"))].add("cover")
    typed = {(k, f["letter"]) for k, d in records.items() for f in d["focus"] if "script" in f}
    maps, plates = defaultdict(list), {}
    for item in report["maps"]:
        maps[item[0]].append(item)
    for key, spec in book.data["maps"].items():
        with pikepdf.open(spec["file"]) as pdf:
            require(len(pdf.pages) == 1, f"The map {key} should be a PDF of one page")
            plates[key] = press_ink(pdf.pages[0])
    require(
        Counter(m[1] for m in report["maps"]) == Counter(list(plates)), "A map is missing or repeated"
    )
    boxes, whole = defaultdict(list), Counter()
    with pikepdf.open(file) as pdf:
        structure(pdf, len(cards))
        for page, card in zip(pdf.pages, cards, strict=True):
            n = card["n"]
            if n not in COLOR:
                neutral(page, n)
            regions(card, maps[n], typed)
            wanted = {a["key"] for a in card.get("art", ())} | ({"cover"} if "cover" in card else set())
            for a in card.get("art", ()):
                whole[a["key"]] += bool(a["overview"])
                boxes[a["key"]] += [f["box"] for f in (*a["details"], *a.get("marked", ()))]
            got, drawn = set(), []
            for name, obj in page.Resources.get("/XObject", {}).items():
                if name.startswith("/Locator"):
                    key = maps[n][int(name[len("/Locator") :] or 1) - 1][1]
                    require(obj.read_bytes() == plates[key], f"The map {key} changed on page {n}")
                    for drawing in drawings(obj):
                        neutral(drawing, n)
                    drawn.append(key)
                    continue
                space = "/DeviceRGB" if n in COLOR else "/DeviceGray"
                require(obj.Subtype == "/Image" and obj.ColorSpace == space, f"A picture on page {n}")
                digest = sha256(obj.read_raw_bytes()).hexdigest()
                found = digests[digest] & wanted
                require(found, f"An unexpected picture on page {n}")
                got |= found
                record = records.get(min(found))
                levels = record and report["levels"].get(record["image_sha256"])
                require(("/Decode" in obj) == bool(levels), f"The range of gray changed on page {n}")
            require(got == wanted, f"Pictures missing from page {n}: {wanted - got}")
            require(sorted(drawn) == sorted(m[1] for m in maps[n]), f"A map is missing from page {n}")
    for key, d in records.items():
        list(source_regions(d))
        require(
            boxes[key] == [f["box"] for f in d["focus"]], f"A passage of {key} is missing or repeated"
        )
        require(whole[key] <= 1 and (whole[key] or boxes[key]), f"The record {key} is not shown once")
    return {"records": len(records), "passages": sum(map(len, boxes.values())), "maps": len(plates)}


def pages(volume, file, report):
    book, cards = volume.book, report["pages"]
    lines = defaultdict(list)
    for n, key, i, x, y, row in report["locations"]:
        style = report["settings"][key]
        insets = style.get("insets") or ()
        wide = insets[i][1] if i < len(insets) else style["width"]
        lines[n].append((x, y, wide - (style["indent"] if i == 0 else 0), row, style["size"]))
    links, web = {}, set()
    with pymupdf.open(file) as doc:
        require(doc.metadata["title"] == book.title, "The PDF has another title")
        wanted = " ".join(directory.entries(book)).split()
        found = doc[book.contents - 1].get_text().split()[: len(wanted)]
        wrong = next((pair for pair in zip(wanted, found, strict=False) if pair[0] != pair[1]), None)
        require(found == wanted, f"The contents do not match the chapters: {wrong}")
        marks = {(title, n) for _, title, n in doc.get_toc()}
        require({(s.title, s.start) for s in volume.sections()} <= marks, "A section has no bookmark")
        fonts = set()
        for n, p in enumerate(doc, 1):
            card = cards[n - 1]
            empty = card["type"] == "blank"
            geometry(p, n, empty)
            type_on(p, n, lines[n])
            links[n], addresses = destinations(p, n, len(doc))
            web |= addresses
            fonts |= {font[0] for font in p.get_fonts()}
            require(p.get_label() == book.label(n), f"The label of page {n}")
            if n > 1 and not empty:
                foot = p.get_text(clip=pymupdf.Rect(0, 726, *PAPER)).split("\n")
                require(book.label(n) in foot, f"No page number on page {n}")
                require(n == book.contents or book.contents in links[n], f"No way back from page {n}")
        loose = sorted({doc.extract_font(f)[0] for f in fonts if not doc.extract_font(f)[3]})
        require(not loose, f"Not embedded: {', '.join(loose)}. Embed the fonts of every map")
        for n, key, x, y, w, h in report["maps"]:
            with pymupdf.open(book.data["maps"][key]["file"]) as plate:
                lettering = Counter(squeeze(plate[0].get_text()))
            shown = Counter(squeeze(doc[n - 1].get_text(clip=pymupdf.Rect(x, y, x + w, y + h))))
            require(not lettering - shown, f"Lettering is lost on the map {key}")
        totals = notes(book, cards, doc) | {"transcriptions": transcriptions(book, cards, doc)}
    for s in (*book.before, *book.parts, *book.after):
        require(s.start in links[book.contents], f"The contents do not lead to {s.title}")
    for s in book.parts:
        inside = s.start <= s.note_page <= s.stop if s.number else s.note_page in links[s.start]
        require(not s.note_page or inside, f"The notes of {s.title} cannot be reached")
    require(book.uses.keys() == book.home.keys(), "The index is not complete")
    require(
        book.parts[book.opening].start == book.front + 1 and book.front % 2 == 0,
        "Chapter 1 opens right",
    )
    return dict(
        totals,
        lines=len(report["locations"]),
        people=len(book.uses),
        web_links=len(web),
        page_links=sum(map(len, links.values())),
    )


def verify(volume, file, report):
    """Check everything. The first fault stops the build with its page."""
    count = len(report["pages"])
    empty = {p["n"] for p in report["pages"] if p["type"] == "blank"}
    with ThreadPoolExecutor(1) as beside:
        plates = beside.submit(ink, file, count, empty)  # a separate program
        found = scans(volume.book, file, report) | pages(volume, file, report)
        found["black_only_pages"] = plates.result()
    return {
        "pages": count,
        "sheets": ceil(count / 2),
        "inside_margin": INSIDE,
        "outside_margin": OUTSIDE,
        **found,
    }
