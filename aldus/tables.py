"""Tables that stand among the text, written in tables.yaml."""

from __future__ import annotations

from . import folio
from .common import require
from .flow import COL
from .sheet import INK, MUTED, RULE, W, lines, paint

SIZE, LEAD, PAD = 8.9, 11.2, 5


def unit(text, key):
    """A table as a floating piece. The widths of its columns are shares of the measure."""
    book = text.book
    spec = book.data["tables"][key]
    width = W if spec.get("wide") else COL
    total = sum(c["share"] for c in spec["columns"])
    columns = [
        (c.get("title", ""), c["share"] / total * width, c.get("align")) for c in spec["columns"]
    ]
    head, caption = folio.captioned(text, spec["title"], spec.get("caption", ""), width)
    rows, usage = [], set()
    for row in spec["rows"]:
        require(len(row) == len(columns), f"A row of the table {key} has {len(row)} cells: {row}")
        cells = []
        for value, (_, wide, align) in zip(map(str, row), columns, strict=True):
            usage.update(book.named(value))
            markup = paint(book.spans(value), book.home) if value else ""
            cells.append(
                lines(markup, wide - 6, "Sans", SIZE, LEAD, align=2 if align == "right" else 0)
            )
        rows.append((max(c[1] for c in cells) + PAD, cells))
    titled = any(c[0] for c in columns)

    def draw(text, sh, x, y, h, card):
        y = head.draw(sh, x, y) + 5
        if titled:
            at = x
            for label, wide, align in columns:
                right = align == "right"
                sh.text(at + (wide - 6 if right else 0), y + 8, label, "Label", 8.4, MUTED, int(right))
                at += wide
            y += 15
        sh.rule(x, y, x + width, width=0.7, color=INK)
        for deep, cells in rows:
            at = x
            for (_, wide, _), cell in zip(columns, cells, strict=True):
                sh.paragraph(cell, at, y + PAD / 2 - 0.5)
                at += wide
            y += deep
            sh.rule(x, y, x + width, width=0.3, color=RULE)
        text.print(sh, caption, x, y + 6)
        card.setdefault("tables", []).append(key)

    deep = head.h + 5 + 15 * titled + sum(r[0] for r in rows) + 6 + text.depth(caption)
    made = folio.piece(deep, draw, gap=16, wide=width == W)
    made.people.update(usage)
    return made
