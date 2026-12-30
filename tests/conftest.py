"""A small book made of drawn pages, which uses every kind of record and block."""

import shutil
from pathlib import Path

import pytest
import yaml
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from aldus.cli import STARTER, main

FONT = Path(__file__).parents[1] / "aldus/fonts/SourceSerif4SmText-Regular.ttf"
LINES = (
    "In the year 1831 on the ninth day of May",
    "Amos Hale of this parish, farmer, and",
    "Lydia Marsh, spinster, of the same,",
    "were married in this church by banns",
    "in the presence of John Marsh and",
    "Ruth Marsh, who signed with a mark.",
)
FIRST, SECOND = [180, 190, 1300, 190], [180, 730, 1300, 190]


def scan(path, turn=0):
    im = Image.new("RGB", (1700, 2200), "#e9e2d0")
    draw, font = ImageDraw.Draw(im), ImageFont.truetype(str(FONT), 58)
    for i in range(18):
        draw.text((200, 200 + i * 90), LINES[i % 6], fill="#2b2622", font=font)
    im.rotate(turn, expand=True).save(path, quality=88, dpi=(200, 200))


def chart(path, font):
    pdfmetrics.registerFont(TTFont("Test", str(FONT)))
    c = Canvas(str(path), pagesize=(200, 120), initialFontName=font)
    c.line(10, 10, 190, 110)
    c.drawString(20, 90, "Low Farm")
    c.save()


def passages(*boxes):
    return [
        {"box": b, "title": f"Entry {i}", "caption": "A caption.", "script": "\n".join(LINES[:2])}
        for i, b in enumerate(boxes, 1)
    ]


@pytest.fixture
def hale(tmp_path):
    folder = tmp_path / "hale"
    shutil.copytree(STARTER, folder)
    return folder


@pytest.fixture(scope="session")
def full(tmp_path_factory):
    """The whole book, built and checked once."""
    folder = tmp_path_factory.mktemp("books") / "full"
    shutil.copytree(STARTER, folder)
    (folder / "scans").mkdir()
    for name, turn in (("page", 0), ("left", 90), ("over", 180), ("right", -90)):
        scan(folder / f"scans/{name}.jpg", turn)
    common = {"title": "A register", "credit": "Drawn for a test"}
    records = {
        "printed": {"file": "scans/page.jpg", "passages": passages(FIRST)},
        "pair": {"file": "scans/page.jpg", "passages": passages(FIRST, SECOND), "show": "broad"},
        "written": {"file": "scans/page.jpg", "hand": True, "passages": passages(FIRST)},
        "leaf": {"file": "scans/page.jpg", "hand": True, "show": "page", "passages": passages(FIRST)},
        "alone": {"file": "scans/page.jpg", "hand": True, "show": "alone", "passages": passages(FIRST)},
        "whole": {"file": "scans/page.jpg", "caption": "The page.", "script": LINES[0]},
        "right": {"file": "scans/left.jpg", "turn": "right", "passages": passages(FIRST)},
        "over": {"file": "scans/over.jpg", "turn": "over", "passages": passages(FIRST)},
        "left": {"file": "scans/right.jpg", "turn": "left", "passages": passages(FIRST)},
    }
    save(folder / "records.yaml", {k: common | v for k, v in records.items()})
    chart(folder / "farm.pdf", "Test")
    save(folder / "maps.yaml", {"farm": {"title": "The farm", "file": "farm.pdf", "height": 110}})
    table = {
        "title": "Rents",
        "columns": [{"share": 1, "title": "Year"}, {"share": 1, "title": "Rent", "align": "right"}],
        "rows": [["1830", "£40"], ["1851", "£55"]],
    }
    save(folder / "tables.yaml", {"rents": table})
    prose = "The farm lay above the river, and the lane to it was dry in every season but one. " * 5
    text = ["# The records | One of each kind | 1831", prose, "@map farm", "@table rents"]
    text += [
        "@verse The lane is long | the gate is low",
        "@date May 1831 | They were married.",
        "@break",
    ]
    for key in records:
        text += [prose, f"@record {key}"]
    text += ["@ebook\nOnly the electronic edition has this.\n@end", prose]
    (folder / "chapters/02-records.md").write_text("\n\n".join(text))
    book = yaml.safe_load((folder / "book.yaml").read_text())
    book["parts"][0]["chapters"] = [1, 2]
    save(folder / "book.yaml", book)
    assert main(["build", str(folder)]) == 0
    return folder


def save(path, data):
    path.write_text(yaml.safe_dump(data, allow_unicode=True))
