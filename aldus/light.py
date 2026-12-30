"""Even out the light on a photographed page. A display copy only.

A microfilm frame is darker toward one side, and the ink fades as the lamp does.
A single black point and white point cannot serve both ends of a line. Divide the
scan by the brightness of the bare paper nearby, then deepen the strokes a little.
Each copy has the same dimensions as its scan, so every rectangle still applies.
The original file is never written to.
"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

RECIPE = "even-light-4"
PRINT = "even-print-2"
TINT = 0.955  # the paper of a printed page, an even gray lighter than any panel
FLOOR = 74  # paper darker than this is film border, binding or table


def paper(gray, cell):
    """Brightness of the page itself, passing over the writing."""
    w, h = gray.size
    small = gray.resize((max(8, w // 6), max(8, h // 6)), Image.Resampling.BOX)
    n = max(3, cell // 6 | 1)
    # Lift past the strokes, then settle back so the page edge stays put.
    small = small.filter(ImageFilter.MedianFilter(3))
    for _ in range(max(1, n // 8)):
        small = small.filter(ImageFilter.MaxFilter(9))
    for _ in range(max(1, n // 8)):
        small = small.filter(ImageFilter.MinFilter(9))
    small = small.filter(ImageFilter.GaussianBlur(n / 2))
    return np.asarray(small.resize((w, h), Image.Resampling.BILINEAR), np.float32)


def even(gray, pitch=70):
    a = np.asarray(gray, np.float32)
    base = paper(gray, int(pitch * 1.3))
    r = a / np.maximum(base, FLOOR)
    r = np.clip(r, 0, 1.02)
    # A pale hand never gets near black. Find its darkest two percent on the leaf
    # and carry them down to where a sound hand sits, keeping the paper as it is.
    leaf = r[base > FLOOR + 30]
    if leaf.size:
        ink = float(np.percentile(leaf[:: max(1, leaf.size // 400_000)], 2.2))
        if ink > 0.55:
            r = np.clip(1 - (1 - r) * min(2.6, 0.5 / max(0.05, 1 - ink)), 0, 1.02)
    # Ink sits near .45 to .75 of the paper. Open the paper and deepen the ink.
    knots = np.array([0, 0.35, 0.52, 0.68, 0.79, 0.88, 1.02])
    tones = np.array([0, 16, 58, 128, 200, 238, 251])
    out = np.interp(r, knots, tones)
    # Outside the leaf keep the darkness of the film.
    dark = np.clip((base - 40) / (FLOOR - 40), 0, 1)
    out = out * dark + np.minimum(a, 60) * (1 - dark)
    return Image.fromarray(out.astype("uint8"), "L")


def clear(gray, boxes, pitch=70, around=300):
    """Print on even, lightly tinted paper. The passages in BOXES set the ink and the paper.

    Old type is unevenly inked and its paper has browned, so both are measured on
    the scan. A small modern face loses weight when it is reduced. Paper with little
    texture marks such a book, and its strokes are deepened more.
    """
    a = np.asarray(gray, np.float32)
    base = paper(gray, int(pitch * 1.3))
    r = np.clip(a / np.maximum(base, FLOOR), 0, 1.1)
    near = np.zeros(r.shape, bool)
    for x, y, w, h in (map(int, b) for b in boxes):
        near[max(0, y - around) : y + h + around, max(0, x - around) : x + w + around] = True
    leaf = r[near & (base > FLOOR + 30)]
    if not leaf.size:
        raise ValueError("No paper around the passage")
    leaf = leaf[:: max(1, leaf.size // 600_000)]
    counts, edges = np.histogram(leaf, 220, (0, 1.1))
    counts = np.convolve(counts, np.ones(5) / 5, "same")
    sheet = float(edges[60 + counts[60:].argmax()]) + 0.0025
    above = leaf[leaf > sheet]
    texture = float(np.sqrt(((above - sheet) ** 2).mean())) if above.size else 0.03
    strokes = leaf[leaf <= (np.percentile(leaf, 0.3) + sheet) / 2]
    ink = float(np.percentile(strokes, 40))
    white = max(ink + 0.12, sheet - max(0.02, 1.2 * texture))
    tone = np.clip((r - ink) / (white - ink), 0, 1)
    out = 10 + (255 * TINT - 10) * tone ** float(np.interp(texture, (0.014, 0.036), (1.9, 1.2)))
    dark = np.clip((base - 40) / (FLOOR - 40), 0, 1)
    out = out * dark + np.minimum(a, 60) * (1 - dark)
    return Image.fromarray(out.astype("uint8"), "L")


def display(source, digest, folder: Path, pitch=70, printed=None):
    """PRINTED lists the passages of a page of type. Without it the page is a manuscript."""
    folder.mkdir(parents=True, exist_ok=True)
    recipe = RECIPE
    if printed is not None:
        places = sorted(tuple(map(int, b)) for b in printed)
        recipe = f"{PRINT}-{sha256(repr(places).encode()).hexdigest()[:8]}"
    out = folder / f"{digest}-{recipe}.jpg"
    if not out.is_file():
        with Image.open(source) as im:
            gray = im.convert("L")
            made = even(gray, pitch) if printed is None else clear(gray, places, pitch)
        part = out.with_suffix(".part")
        made.save(part, "JPEG", quality=88, subsampling=0, optimize=True)
        part.replace(out)
    return out
