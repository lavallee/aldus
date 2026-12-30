"""The title page: a picture under a title in Fell type, inside a double rule.

It follows the plan of a seventeenth-century title page, in red and black, and is
the one page of the book that prints in color.
"""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont

from . import setting
from .common import FONTS, require, sha
from .sheet import PAPER

FRAME = (-18, 34, 504, 716)
DPI = 300
RED, BLACK, SOFT = (0.60, 0.13, 0.10), (0.10, 0.085, 0.075), (0.32, 0.28, 0.25)
FACES = {
    "Pica": "IMFELLDoublePica-Regular.ttf",
    "PicaIt": "IMFELLDoublePica-Italic.ttf",
}
MEASURE = 452  # both lines of the title are set to this width


@dataclass(frozen=True)
class Design:
    title: tuple  # one or two lines, the first in red
    subtitle: str
    picture: Path | None = None
    box: tuple = ()  # the part of the picture to use: left, top, width and height in pixels
    paper: tuple = (1, 1, 1)  # the color of its paper, which becomes white
    strength: float = 1  # of its colors


def placed(design, w, h):
    """The width and height of a picture of W by H pixels, as large as the frame allows."""
    room = FRAME[1] + FRAME[3] - 84 - top(design)
    wide = min(MEASURE, room * w / h)
    return wide, wide * h / w


def top(design):
    return 212 if len(design.title) == 2 else 132


@lru_cache(None)
def art(design, folder):
    """The picture as it prints, kept by its scan and its settings."""
    made = f"cover-1 {sha(design.picture)} {design.box} {design.paper} {design.strength}"
    file = folder / (sha256(made.encode()).hexdigest()[:16] + ".jpg")
    if file.exists():
        return file
    folder.mkdir(parents=True, exist_ok=True)
    with Image.open(design.picture) as scan:
        whole = ImageOps.exif_transpose(scan).convert("RGB")
    x, y, w, h = design.box or (0, 0, *whole.size)
    require(
        0 <= x < x + w <= whole.width and 0 <= y < y + h <= whole.height, "Check the box of the cover"
    )
    part = whole.crop((x, y, x + w, y + h))
    wide = round(placed(design, w, h)[0] / 72 * DPI)
    if wide < w:
        part = part.resize((wide, round(wide * h / w)), Image.Resampling.LANCZOS)
    tone = np.asarray(part, dtype=float) / 255
    tone = np.clip(tone / np.array(design.paper), 0, 1)
    gray = tone.mean(axis=2, keepdims=True)
    tone = np.clip(gray + (tone - gray) * design.strength, 0, 1)
    Image.fromarray(np.uint8(tone * 255 + 0.5)).save(file, quality=93, subsampling=0, dpi=(DPI, DPI))
    return file


def line(sh, x, y, text, face, size, color, *, track=0.0, link=None, middle=True):
    """Kerned type in color. The sheets of the book draw in gray only."""
    c = sh.canvas
    wide = setting.length(text, face, size, track)
    x -= wide / 2 if middle else 0
    c.setFillColorRGB(*color)
    at = c.beginText(sh.x + x, PAPER[1] - y)
    at.setFont(face, size)
    for a, b in zip(text, text[1:] + "\0"):
        at.setCharSpace(0 if b == "\0" else size * (setting.kern(face, a, b) + track))
        at.textOut(a)
    at.setCharSpace(0)
    c.drawText(at)
    if link:
        sh.link(x, y - size * 0.8, wide, size, link)
    return wide


def draw(sh, book, card, design):
    for name, file in FACES.items():
        if name not in fm.getRegisteredFontNames():
            fm.registerFont(TTFont(name, str(FONTS / file)))
    c = sh.canvas
    x, y, w, h = FRAME
    mid = x + w / 2

    def box(x, y, w, h, pen, color=BLACK):
        c.setStrokeColorRGB(*color)
        c.setLineWidth(pen)
        c.rect(sh.x + x, PAPER[1] - y - h, w, h, stroke=1, fill=0)

    box(x, y, w, h, 2.2)
    box(x + 5, y + 5, w - 10, h - 10, 0.6)
    base = 0
    for text, floor, color in zip(design.title, (112, 192), (RED, BLACK), strict=False):
        size = min(58, MEASURE / setting.length(text, "Pica", 1, 0.03))
        line(sh, mid, floor, text, "Pica", size, color, track=0.03, link=book.contents)
        base = floor
    size = min(26, MEASURE / setting.length(design.subtitle, "PicaIt", 1))
    if not design.picture:
        c.setStrokeColorRGB(*BLACK)
        c.setLineWidth(0.6)
        c.line(sh.x + mid - 60, PAPER[1] - base - 40, sh.x + mid + 60, PAPER[1] - base - 40)
        line(sh, mid, base + 80, design.subtitle, "PicaIt", size, BLACK)
        return
    file = art(design, book.work / "cover")
    with Image.open(file) as picture:
        pw, ph = placed(design, *picture.size)
    px, py = mid - pw / 2, top(design)
    c.drawImage(str(file), sh.x + px, PAPER[1] - py - ph, pw, ph)
    box(px, py, pw, ph, 0.6)
    line(sh, mid, (py + ph + y + h - 5) / 2 + 7, design.subtitle, "PicaIt", size, BLACK)
    card["cover"] = [px, py, pw, ph]
