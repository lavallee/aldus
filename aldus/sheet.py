"""A portrait Letter sheet, turned on the long edge. All measures are in points.

The layout uses coordinates measured down from the top of the sheet, and across
from the start of the live area on the current side. Only this module translates
them to PDF user space. A detail clips a second use of the same image XObject.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from html import escape
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph

from .common import FONTS, require, sha

PAPER = (612, 792)
INSIDE, OUTSIDE = 90, 54
W = PAPER[0] - INSIDE - OUTSIDE
TOP, END = 50, 718
DEPTH = END - TOP
INK, SEA = "#191818", "#205358"
MUTED, RULE, SEAL, WHITE = "#4e5150", "#a1b1ad", "#874424", "#ffffff"

FACES = {
    "Body": "Serif4SmText-Regular",
    "Ancestor": "Serif4SmText-Bold",
    "Em": "Serif4SmText-It",
    "Heading": "Serif4Display-Regular",
    "HeadingIt": "Serif4Display-It",
    "Small": "Serif4Caption-Regular",
    "SmallIt": "Serif4Caption-It",
    "Label": "Sans3-Semibold",
    "Marker": "Sans3-Bold",
    "Sans": "Sans3-Regular",
}


def fonts():
    for key, file in FACES.items():
        if key not in fm.getRegisteredFontNames():
            fm.registerFont(TTFont(key, str(FONTS / f"Source{file}.ttf")))
            fm.registerFontFamily(key, normal=key, bold="Ancestor", italic="Em", boldItalic="Ancestor")


def cap(font, size):
    return fm.getFont(font).face.capHeight * size / 1000


def offset(n):
    require(isinstance(n, int) and n > 0, "The title starts on the first right-hand page")
    return INSIDE if n % 2 else OUTSIDE


def editorial(s):
    return re.sub(r"\s*·\s*", ", ", s).replace(" ,", ",").strip()


def inline(s):
    s = escape(s, quote=False)
    s = re.sub(r"\*([^*\n]+)\*", r'<font name="Em">\1</font>', s)
    return s


def paint(spans, home=None):
    result = []
    for part in spans:
        if isinstance(part, str):
            result.append(inline(part))
            continue
        name = inline(part["text"])
        if "id" in part:
            face = "Ancestor" if part["kind"] == "line" else "Relative"
            label = f'<font name="{face}">{name}</font>'
            if home is not None and (dest := home.get(part["id"])):
                label = f'<link href="#p{dest}">{label}</link>'
            result.append(label)
        else:
            result.append(name)
    return "".join(result)


def lines(markup, width=W, font="Body", size=13.8, lead=20.3, color=INK, align=0):
    style = ParagraphStyle(
        font,
        fontName=font,
        fontSize=size,
        leading=lead,
        textColor=HexColor(color),
        alignment=align,
        allowOrphans=False,
        allowWidows=False,
        splitLongWords=False,
        spaceShrinkage=0,
    )
    p = Paragraph(markup, style=style)
    _, h = p.wrap(width, 10000)
    # ReportLab allows an unbreakable name to hang beyond the frame.
    for row in p.blPara.lines:
        remaining = row[0] if isinstance(row, tuple) else row.extraSpace
        require(
            remaining >= -0.55, f"Single word exceeds measure by {-remaining:.2f}pt in {markup[:112]}"
        )
    return p, h


@dataclass(frozen=True)
class JPEG:
    """ReportLab keys a filename by str() and opens it via the path protocol.

    Base the resource name on the image, independent of the staging directory.
    Leave JPEGs compressed even when a detail reuses a large scan.
    """

    path: Path

    def __fspath__(self):
        return str(self.path)

    def __str__(self):
        return sha(self.path)


@dataclass
class Sheet:
    canvas: object
    n: int
    outset: float = 0  # how far a picture may reach into the outside margin

    @property
    def x(self):
        return offset(self.n)

    def colour(self, c):
        self.canvas.setFillColor(HexColor(c))

    def stroke(self, c, width):
        self.canvas.setStrokeColor(HexColor(c))
        self.canvas.setLineWidth(width)

    def rect(self, x, y, w, h):
        left, right = (0, self.outset) if self.n % 2 else (self.outset, 0)
        require(
            min(x + left, W + right - x - w) >= -0.11 and min(y, PAPER[1] - y - h) >= -0.11,
            f"Margin error on {self.n}, {(x, y, w, h)}",
        )
        return (self.x + x, PAPER[1] - y - h, self.x + x + w, PAPER[1] - y)

    def link(self, x, y, w, h, to):
        if not to:
            return
        box = self.rect(x, y, w, h)
        if isinstance(to, str) and to.startswith(("https://", "http://")):
            self.canvas.linkURL(to, box, relative=0, thickness=0)
        elif to != self.n:
            self.canvas.linkRect("", f"p{to}", box, relative=0, thickness=0)

    def text(self, x, base, value, font="Body", size=13.8, color=INK, anchor=0, link=None):
        width = fm.stringWidth(value, font, size)
        left = x - anchor * width
        self.rect(left, base - size, width, size)
        self.colour(color)
        self.canvas.setFont(font, size)
        self.canvas.drawString(self.x + left, PAPER[1] - base, value)
        if link:
            self.link(left, base - size * 0.88, width, size * 1.13, link)
        return width

    def centred(self, x, y, value, font, size, color=SEA, anchor=0, link=None):
        return self.text(x, y + cap(font, size) * 0.5, value, font, size, color, anchor, link)

    def paragraph(self, para, x, y):
        p, h = para
        self.rect(x, y, p.width, h)
        p.drawOn(self.canvas, self.x + x, PAPER[1] - y - h)
        return y + h

    def rule(self, x, y, xx, yy=None, width=0.5, color=RULE, dotted=False):
        yy = y if yy is None else yy
        self.rect(min(x, xx), min(y, yy), abs(xx - x), abs(yy - y))
        self.stroke(color, width)
        if dotted:
            self.canvas.setDash(2.1, 2.1)
        self.canvas.line(self.x + x, PAPER[1] - y, self.x + xx, PAPER[1] - yy)
        if dotted:
            self.canvas.setDash()

    def framed(self, x, y, w, h, color=SEAL, line=1.05):
        start, bottom, *_ = self.rect(x, y, w, h)
        self.stroke(color, line)
        self.canvas.rect(start, bottom, w, h, stroke=1, fill=0)

    def picture(
        self,
        file,
        x,
        y,
        w,
        h,
        crop=None,
        *,
        clockwise=False,
        counterclockwise=False,
        half_turn=False,
        detail_clockwise=0,
        level=False,
    ):
        c = self.canvas
        left, bottom, *_ = self.rect(x, y, w, h)
        require(w > 0 and h > 0 and Path(file).is_file(), str(file))
        if detail_clockwise:
            require(crop and abs(detail_clockwise) <= 5, "Check the angle of the excerpt")
        if crop:
            box, iw, ih = crop
            ax, ay, bw, bh = box
            r = w / bw
            require(abs(h - bh * r) < 0.1, "Mismatched crop")
            if detail_clockwise:
                # Project the four corners back onto the unturned source.
                angle = math.radians(abs(detail_clockwise))
                a, b = math.cos(angle), math.sin(angle)
                # A measured cut may run off the scan at a corner, onto white paper.
                require(
                    level
                    or a * bw + b * bh <= bw + 2 * min(ax, iw - ax - bw)
                    and b * bw + a * bh <= bh + 2 * min(ay, ih - ay - bh),
                    "Turned excerpt outside the original",
                )
            c.saveState()
            path = c.beginPath()
            path.rect(left, bottom, w, h)
            c.clipPath(path, stroke=0, fill=0)
            if detail_clockwise:
                # Level printed lines inside a fixed window. Rotate the same
                # image stream about the selected centre, without resampling.
                cx, cy = left + w / 2, bottom + h / 2
                c.translate(cx, cy)
                c.rotate(-detail_clockwise)
                c.translate(-cx, -cy)
            left -= ax * r
            bottom -= (ih - ay - bh) * r
            w, h = iw * r, ih * r
        require(
            sum(map(bool, (clockwise, counterclockwise, half_turn))) <= 1, "Specify only one rotation"
        )
        if half_turn:
            c.saveState()
            c.transform(-1, 0, 0, -1, left + w, bottom + h)
            c.drawImage(JPEG(Path(file)), 0, 0, w, h)
            c.restoreState()
        elif clockwise or counterclockwise:
            # Keep the archive bytes. Both the full image and the crop refer
            # to the same XObject and use coordinates on the upright page.
            c.saveState()
            if clockwise:
                c.transform(0, -1, 1, 0, left, bottom + h)
            else:
                c.transform(0, 1, -1, 0, left + w, bottom)
            c.drawImage(JPEG(Path(file)), 0, 0, h, w)
            c.restoreState()
        else:
            c.drawImage(JPEG(Path(file)), left, bottom, w, h)
        if crop:
            c.restoreState()

    def detail(self, file, p, focus, x, y, w):
        box = focus["box"]
        h = w * box[3] / box[2]
        crop = (box, p["width"], p["height"])
        angle = focus.get("turn", 0)
        self.picture(
            file,
            x,
            y,
            w,
            h,
            crop,
            clockwise=p.get("clockwise", False),
            counterclockwise=p.get("counterclockwise", False),
            half_turn=p.get("half_turn", False),
            detail_clockwise=angle,
            level="turn" in focus,
        )
        return y + h

    def footer(self, title, chapter, contents, label=None):
        # Folios always face the free edge. The title links back to its chapter.
        right = self.n % 2
        self.centred(
            W if right else 0,
            745,
            label or str(self.n),
            "Label",
            12.4,
            INK,
            1 if right else 0,
            contents,
        )
        self.centred(0 if right else W, 745, title, "SmallIt", 10.3, MUTED, 0 if right else 1, chapter)
