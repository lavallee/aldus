"""Contents, source notes and an index based on typeset pages."""

from functools import cache
from html import escape

from .common import require
from .flow import COL, COLS, fitted, shade
from .model import Block, Page, Section, note_url, surname
from .sheet import END, INK, MUTED, SEA, TOP, W, editorial, inline, lines


def ranked(book, pid):
    v = book.people[pid]
    return surname(v["name"]), v["name"], pid


def heading(sh, title, sub=""):
    sh.text(0, 75, title, "Heading", 29)
    if sub:
        sh.text(0, 97, sub, "Sans", fitted(sub, "Sans", 10.6, W), MUTED)
    sh.rule(0, 109 if sub else 91, W, width=0.75, color=INK)


def contents(sh, book):
    """One page. A book with too many chapters for full lines has them in two columns."""
    heading(sh, "Contents")
    (columns if two(book) else rows)(sh, book)


def two(book):
    """Whether the contents stand in two columns, which needs parts with dates."""
    return (
        len(book.divisions) > 1
        and all(p.get("years") for p in book.divisions)
        and all(book.groups[s.key] for s in book.parts if s.number)
        and len(book.parts) > 24
    )


def groups(book):
    """The numbered chapters under the name of each part."""
    found = {}
    for s in book.parts:
        if s.number:
            found.setdefault(book.groups[s.key], []).append(s)
    return found


def bands(book):
    """The dates of each part."""
    return {p["title"]: str(p.get("years", "")) for p in book.divisions}


def entries(book):
    """The words of the contents in the order they are drawn, to check the print against."""
    out = ["Contents"]
    out += [v for s in book.before for v in (s.title, book.label(s.start))]
    dated = two(book)
    for name, chapters in groups(book).items():
        out += [name, bands(book)[name]] if dated else [name]
        for s in chapters:
            out += [str(s.number), *([] if dated else [book.years[s.key]])]
            out += [s.title, book.label(s.start)]
    return out + [v for s in book.after for v in (s.title, book.label(s.start))]


def rows(sh, book):
    """One line to a chapter, with its dates."""

    def edge(y, s, pitch):
        sh.centred(W - 5, y, book.label(s.start), "Label", 11.1, INK, 1)
        sh.link(0, y - pitch / 2, W, pitch, s.start)

    y = 108 - 17
    for s in book.before:
        y += 17
        sh.centred(28, y, s.title, "Body", 11.45, INK)
        edge(y, s, 17)
    parts = groups(book)
    taken = 17.5 * len(book.after) + sum(21 for name in parts if name) + 30
    pitch = min(17.5, (END - y - taken) / max(1, sum(map(len, parts.values()))))
    require(pitch >= 14, "Too many chapters for one page of contents. Give the parts their years")
    for name, chapters in parts.items():
        if name:
            y += 17.5
            shade(sh, 0, y - 8, W, 16)
            sh.centred(6, y, name, "Label", 10.7, INK)
            y += 3.5
        for s in chapters:
            y += pitch
            sh.centred(18, y, str(s.number), "Label", 10, MUTED, 1)
            dates = (
                sh.centred(W - 46, y, book.years[s.key], "Sans", 10.25, MUTED, 1)
                if book.years[s.key]
                else 0
            )
            width = sh.centred(28, y, s.title, "Body", 11.45, INK)
            require(28 + width < W - 56 - dates, f"Too long for the contents: {s.title}")
            edge(y, s, pitch)
    y += 14
    sh.rule(0, y, W)
    for s in book.after:
        y += 17
        sh.centred(28, y, s.title, "Body", 11.45, INK)
        edge(y, s, 17)


def columns(sh, book):
    """The dates stand with each part, and the parts divide between the columns."""
    pitch, band = 15.2, 23

    def entry(x, y, title, page, face="Body", number=None):
        if number:
            sh.centred(x + 13, y, str(number), "Label", 9.2, MUTED, 1)
        width = sh.centred(x + (20 if number else 0), y, title, face, 10.4, INK)
        require(width < COL - 42, "Long contents entry for " + title)
        sh.centred(x + COL, y, book.label(page), "Label", 10.4, INK, 1)
        sh.link(x, y - 7.5, COL, 15, page)

    parts = list(groups(book).items())
    deep = [band + pitch * len(chapters) for _, chapters in parts]
    ends = len(book.before) * pitch, len(book.after) * pitch + 6
    cut = min(range(1, len(parts)), key=lambda i: max(ends[0] + sum(deep[:i]), ends[1] + sum(deep[i:])))
    for x, chosen in zip(COLS, (parts[:cut], parts[cut:]), strict=True):
        y = 106
        if not x:
            for s in book.before:
                entry(x, y, s.title, s.start, "Label")
                y += pitch
        for name, chapters in chosen:
            y += 4
            shade(sh, x, y - 8, COL, 16)
            sh.centred(x + 6, y, name, "Label", 10, INK)
            sh.centred(x + COL - 6, y, bands(book)[name], "Sans", 9.2, MUTED, 1)
            y += band - 4
            for s in chapters:
                entry(x, y, s.title, s.start, number=s.number)
                y += pitch
        if x:
            y += 6
            sh.rule(x, y - 9, x + COL)
            for s in book.after:
                y += 4
                entry(x, y, s.title, s.start, "Label")
                y += pitch
        require(y < END + pitch, "The contents run past the page")


def backmatter(section, blocks, offset):
    """Balance the last opening as well as the first, using whole entries.

    Only the first page needs the instructions. On the following leaves the
    running heads show either the chapters or the surname range. Work in pairs
    of columns so an odd final column can share its contents with its neighbor.
    """

    @cache
    def fit(start, first, right):
        depth = END - (121 if first else 77)
        if start == len(blocks):
            return (int(right), int(right), ()) if right else (0, 0, ())
        total = 0
        best = None
        for j in range(start, len(blocks)):
            b = blocks[j]
            total += b.height
            if total > depth + 0.01:
                break
            if b.keep:
                continue
            tail = fit(j + 1, first and not right, not right)
            if not tail:
                continue
            n, penalty, splits = tail
            option = 1 + n, penalty + ((depth - total) / depth) ** 2, (j + 1, *splits)
            if best is None or option < best:
                best = option
        return best

    if not blocks:
        return section
    solution = fit(0, True, False)
    require(solution is not None and solution[2], "Check the size of entries in " + section.title)
    ends = solution[2]
    columns = [blocks[i:j] for i, j in zip((0, *ends), ends)]
    if len(columns) % 2:
        columns.append([])
    for j in range(0, len(columns), 2):
        p = Page(section.key, section, columns[j : j + 2], n=offset + j // 2)
        section.pages.append(p)
    return section


def notes(book, start):
    """The notes to the opening sections. Each chapter carries its own."""
    s = Section("notes", "General sources")
    blocks = []
    for sec in book.parts:
        if sec.number or not any(kind == "end" for kind, _ in sec.places.values()):
            continue
        heading = lines(inline(sec.title), COL - 40, "Heading", 14.5, 16)
        blocks.append(Block("source", (sec, heading), keep=True, height=heading[1] + 10))
        for i, (title, body, ref) in sec.notes.items():
            if sec.places[i][0] != "end":
                continue
            text = inline(editorial(body))
            ending = "" if title.endswith(("?", "!", ".")) else "."
            label = f'<font name="Label" color="{SEA}">{inline(editorial(title))}{ending} </font>'
            href = note_url(book, ref)
            if href:
                label = f'<link href="{escape(href)}">{label}</link>'
            para = lines(label + text, COL, "Sans", 8.6, 10.9)
            blocks.append(Block("note", (sec, para), height=para[1] + 4))
    backmatter(s, blocks, start)
    for page in s.pages:
        for col in page.content:
            for b in col:
                if b.kind == "source":
                    b.value[0].note_page = page.n
    return s


def ranges(numbers, turn=None):
    """Runs of pages. A run stops at TURN, where roman numbers give way to arabic."""
    out = []
    for n in sorted(set(numbers)):
        if out and n == out[-1][1] + 1 and n != turn:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def listing(book, start):
    section = Section("index", "Index of people")
    blocks = []
    for k in sorted(book.uses, key=lambda pid: ranked(book, pid)):
        p = book.people[k]
        face = "Ancestor" if p["kind"] == "line" else "Relative"
        name = f'<font name="{face}">{inline(p["name"])}</font>'
        detail = editorial(p["detail"])
        if detail:
            name += f' <font name="Sans" size="9" color="{MUTED}">{inline(detail)}</font>'
        refs = []
        for first, last in ranges(book.uses[k], book.front + 1):
            val = book.label(first) + (f"–{book.label(last)}" if first != last else "")
            refs.append(f'<link href="#p{first}">{val}</link>')
        para = lines(name + " &nbsp;" + ", ".join(refs), COL, "Sans", 9.75, 12)
        blocks.append(Block("name", (k, para), height=para[1] + 3.6))
    backmatter(section, blocks, start)
    for page in section.pages:
        for col in page.content:
            for b in col:
                k = b.value[0]
                book.home[k] = page.n
    return section


def render(sh, page, book):
    index = page.type == "index"
    if index:
        intro = "People are listed by the last word of the name printed here."
    else:
        intro = "The notes for each chapter stand on the pages they concern. A linked label opens the source online."
    first = page is page.section.pages[0]
    if first:
        heading(sh, page.section.title, intro)
    else:
        left = page.content[0][0].value[0]
        right = (page.content[1] or page.content[0])[-1].value[0]
        if index:
            titles = [surname(book.people[pid]["name"]).title() for pid in (left, right)]
        else:
            titles = [sec.title for sec in (left, right)]
        for j, label in enumerate(titles):
            if j and titles[0] == titles[1]:
                continue
            sh.centred(W * j, 57, label, "HeadingIt", fitted(label, "HeadingIt", 13.8, COL), INK, j)
            if not index:
                sh.link(COLS[j], TOP, COL, 16, (left, right)[j].start)
        sh.rule(0, 67, W, width=0.55, color=INK)
    for x, col in zip(COLS, page.content, strict=True):
        y = 121 if first else 77
        for b in col:
            if b.kind in ("name", "note"):
                sh.paragraph(b.value[1], x, y)
            else:
                s, t = b.value
                sh.paragraph(t, x, y + 5)
                sh.text(x + COL, y + 18, book.label(s.start), "Label", 10.2, MUTED, 1)
                sh.link(x, y, COL, b.height, s.start)
            y += b.height
        require(y <= END + 0.1, f"End matter overrun {page.n}")
