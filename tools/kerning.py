"""Read the kerning of the display faces into aldus/fonts/kerning.json.

ReportLab sets each letter at its full advance. The faces carry pair adjustments
that it never reads. Run this again after changing a font:

    uv run --with uharfbuzz python tools/kerning.py

Values are in thousandths of an em. Only pairs that change are kept.
"""

import json
import string
from pathlib import Path

import uharfbuzz as hb

FONTS = Path(__file__).parents[1] / "aldus/fonts"
FACES = {
    "Heading": "SourceSerif4Display-Regular",
    "HeadingIt": "SourceSerif4Display-It",
    "Label": "SourceSans3-Semibold",
    "Marker": "SourceSans3-Bold",
    "Pica": "IMFELLDoublePica-Regular",
    "PicaIt": "IMFELLDoublePica-Italic",
}
LETTERS = string.ascii_letters + string.digits + " .,;:?!’‘“”–—-()&"


def pairs(path):
    face = hb.Face(hb.Blob.from_file_path(str(path)))
    font = hb.Font(face)
    size = face.upem

    def advance(text, kern):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf, {"kern": kern, "liga": False, "clig": False, "calt": False})
        return [p.x_advance for p in buf.glyph_positions]

    out = {}
    for a in LETTERS:
        for b in LETTERS:
            change = sum(advance(a + b, True)) - sum(advance(a + b, False))
            if value := round(change * 1000 / size):
                out[a + b] = value
    return out


if __name__ == "__main__":
    data = {name: pairs(FONTS / (file + ".ttf")) for name, file in FACES.items()}
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    (FONTS / "kerning.json").write_text(text + "\n")
    print({k: len(v) for k, v in data.items()})
