"""Family trees, drawn from the parents given in people.yaml. The youngest stands at the left."""

from __future__ import annotations

from . import directory
from .common import require
from .sheet import END, MUTED, W, inline, lines

MOST = 5  # generations on one page
DOUBT = "A dotted line marks parents who are probable."


def levels(book, root):
    """Each generation as a list of places, with None for someone unknown."""
    rows = [[root]]
    while len(rows) < MOST:
        row = [p for k in rows[-1] for p in (book.people[k]["parents"] if k else (None, None))]
        if not any(row):
            break
        rows.append(row)
    return rows


def members(book, root):
    return {k for row in levels(book, root) for k in row if k}


def draw(sh, book, tree):
    rows = levels(book, tree["root"])
    require(len(rows) > 1, f"{tree['root']} has no parents in people.yaml to draw a tree from")
    directory.heading(sh, tree["title"], tree.get("note", ""))
    n = len(rows)
    # Five generations need all the width. Fewer stand further apart.
    spots = (0, 74, 168, 268, 372) if n == MOST else tuple(i * W / n for i in range(n))
    size, detail = (9.8, 7.7) if n == MOST else (11.2, 8.8)
    top, depth = 122, min(590, 74 * 2 ** (n - 1))
    where = {
        (g, i): top + depth * (i + 0.5) / len(row)
        for g, row in enumerate(rows)
        for i, k in enumerate(row)
        if k
    }
    doubt = False
    for (g, i), y in where.items():
        k = rows[g][i]
        person = book.people[k]
        wide = (spots[g + 1] if g + 1 < n else W) - spots[g] - 12
        face = "Ancestor" if person["kind"] == "line" else "Relative"
        markup = f'<font name="{face}">{inline(person["name"])}</font>'
        if home := book.home.get(k):
            markup = f'<link href="#p{home}">{markup}</link>'
        for fact in person["facts"]:
            markup += f'<br/><font name="Sans" size="{detail}" color="{MUTED}">{inline(fact)}</font>'
        cell = lines(markup, wide, "Body", size, size + 1)
        sh.paragraph(cell, spots[g], y - cell[1] / 2)
        ends = [where[g + 1, 2 * i + j] for j in (0, 1) if (g + 1, 2 * i + j) in where]
        if ends:
            at, dotted = spots[g + 1] - 7, person["probable"]
            doubt |= dotted
            for end in ends:
                sh.rule(at, end, spots[g + 1] - 3, width=0.6, color=MUTED, dotted=dotted)
            sh.rule(at, min(*ends, y), at, max(*ends, y), width=0.6, color=MUTED, dotted=dotted)
    if doubt:
        sh.text(0, END - 2, DOUBT, "SansIt", 8.75, MUTED)
