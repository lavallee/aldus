"""Measure the writing on a scan, so the layout can tell what a reader can read.

Every selected passage gets two numbers. PITCH is the distance between lines of
writing, in source pixels. TILT is the angle of those lines, in degrees, where a
positive number means that they climb to the right. With the pitch we know the
printed size of the writing at any width, and with the tilt we can level a cut.

The measures are kept and keyed to the scan and the rectangle. A record can give
its own pitch, as `line`, where a few lines or ruled columns give a false rhythm.
Nothing here alters an image.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise

import numpy as np
from PIL import Image

from .common import require

# Points from line to line on the printed page. Print stays readable at about
# the size of a footnote. Old handwriting spends half of its pitch on loops.
PRINT, HAND = 7.4, 11.5
LIMIT = 4.5  # the largest tilt we level


def key(doc, passage):
    turn = "cw" if doc.get("clockwise") else "ccw" if doc.get("counterclockwise") else ""
    turn = "half" if doc.get("half_turn") else turn
    given = f"@{passage['line']}" if passage.get("line") else ""
    return f"{doc['image_sha256'][:16]}{turn}{given}:" + ",".join(map(str, passage["box"]))


def upright(doc):
    im = Image.open(doc["src"]).convert("L")
    if doc.get("half_turn"):
        im = im.transpose(Image.Transpose.ROTATE_180)
    if doc.get("clockwise"):
        im = im.transpose(Image.Transpose.ROTATE_270)
    if doc.get("counterclockwise"):
        im = im.transpose(Image.Transpose.ROTATE_90)
    return im


def flatten(a, size):
    """Divide out the lamp and the stain, so only strokes remain."""
    h, w = a.shape
    small = Image.fromarray(a.astype("uint8")).resize(
        (max(2, w // size), max(2, h // size)), Image.Resampling.BOX
    )
    # The paper is lighter than the average of paper and ink around it.
    paper = np.asarray(small.resize((w, h), Image.Resampling.BICUBIC), float)
    return np.clip(paper - a, 0, None) / np.maximum(paper, 20)


def profile(ink, degrees):
    """Darkness of each row after turning, using a shear for these small angles."""
    h, w = ink.shape
    parts = 24
    edges = np.linspace(0, w, parts + 1).astype(int)
    total = np.zeros(h)
    slope = np.tan(np.radians(degrees))
    for a, b in pairwise(edges):
        shift = round(((a + b) / 2 - w / 2) * slope)
        total += np.roll(ink[:, a:b].sum(axis=1), shift)
    return total


def sharpness(row):
    d = np.diff(row)
    return float((d * d).sum() / max(1e-9, (row.sum() ** 2)))


def lines(im, box):
    x, y, w, h = map(int, box)
    crop = im.crop((x, y, x + w, y + h))
    scale = min(1, 1100 / w)
    if scale < 1:
        crop = crop.resize((round(w * scale), max(8, round(h * scale))), Image.Resampling.LANCZOS)
    a = np.asarray(crop, float)
    ink = flatten(a, max(12, round(a.shape[1] / 40)))
    ink[ink < 0.12] = 0
    angles = np.arange(-LIMIT, LIMIT + 0.01, 0.25)
    scores = [sharpness(profile(ink, t)) for t in angles]
    best = float(angles[int(np.argmax(scores))])
    fine = np.arange(best - 0.25, best + 0.26, 0.05)
    tilt = float(fine[int(np.argmax([sharpness(profile(ink, t)) for t in fine]))])
    gain = max(scores) / max(1e-12, scores[len(scores) // 2])
    row = profile(ink, tilt)
    row = row - row.mean()
    n = len(row)
    auto = np.correlate(row, row, "full")[n - 1 :]
    auto = auto / max(auto[0], 1e-9) * n / np.maximum(n - np.arange(n), n * 0.25)
    pitch, strength = None, 0.0
    for k in range(9, int(n * 0.72)):
        if auto[k] > auto[k - 1] and auto[k] >= auto[k + 1] and auto[k] > 0.16:
            # The first clear peak. A stronger one near twice the distance is two lines.
            if pitch is None or auto[k] > strength * 1.45:
                pitch, strength = k, float(auto[k])
            if k > 2.4 * pitch:
                break
    return {
        "pitch": round(pitch / scale, 1) if pitch else None,
        "strength": round(strength, 2),
        "tilt": round(tilt, 2),
        "gain": round(gain, 2),
    }


class Measures:
    def __init__(self, path):
        self.rows = json.loads(path.read_text()) if path.is_file() else {}

    def straighten(self, docs):
        """Level every selection and end it between two lines of writing."""
        for doc in docs.values():
            for f in doc["focus"]:
                row = self.rows.get(key(doc, f))
                require(row, "Measure the writing first")
                f["pitch"], f["hand"] = row["pitch"], doc["hand"]
                f.setdefault("turn", row["tilt"] if abs(row["tilt"]) >= 0.2 else 0.0)
                if f.pop("exact", False):
                    continue
                x, y, w, h = f["box"]
                a, b = row["snap"]
                top = max(0, y + a)
                f["box"] = [x, top, w, min(doc["height"], y + h + b) - top]


def whole_lines(im, box, pitch, tilt):
    """Move the top and bottom of a level cut to the white space between lines.

    Only a sliver of a line moves in or out, never half of the distance to the next.
    """
    x, y, w, h = map(int, box)
    reach = round(0.46 * pitch)
    if h < 1.5 * pitch or reach < 4:
        return [0, 0]
    pad = reach + round(w * abs(np.sin(np.radians(tilt)))) + 2
    crop = im.crop((x, y - pad, x + w, y + h + pad))
    if y - pad < 0 or y + h + pad > im.height:
        # PIL fills with black outside the scan. Use paper there.
        paper = Image.new("L", crop.size, 245)
        top = max(0, pad - y)
        paper.paste(im.crop((x, max(0, y - pad), x + w, min(im.height, y + h + pad))), (0, top))
        crop = paper
    ink = flatten(np.asarray(crop, float), max(12, round(w / 40)))
    ink[ink < 0.12] = 0
    row = profile(ink, tilt)
    size = max(3, round(pitch * 0.12))
    row = np.convolve(row, np.ones(size) / size, "same")
    full = np.percentile(row[pad : pad + h], 90) or 1

    def settle(edge, better):
        moves = np.arange(-reach, reach + 1)
        cost = row[edge + moves] / full + 0.25 * np.abs(moves) / pitch + 0.08 * (moves * better < 0)
        return int(moves[int(np.argmin(cost))])

    return [settle(pad, -1), settle(pad + h, 1)]


def inspect(item):
    name, doc = item
    im = upright(doc)
    out = {}
    first = None
    for f in doc["focus"]:
        x, y, w, h = f["box"]
        row = lines(im, f["box"])
        if not row["pitch"] or row["strength"] < 0.3:
            # A line or two gives no rhythm. Read the lines above and below as well.
            more = max(0, int(1.6 * h))
            tall = [x, max(0, y - more), w, min(im.height, y + h + more) - max(0, y - more)]
            wide = lines(im, tall)
            if wide["pitch"] and wide["strength"] > row["strength"]:
                row = row | {k: wide[k] for k in ("pitch", "strength")}
        if not row["pitch"]:
            row["pitch"] = first or round(h / max(1, round(h / (w * 0.045))), 1)
            row["strength"] = 0.0
        if f.get("line"):
            row |= {"pitch": float(f["line"]), "strength": 1.0}
        first = first or row["pitch"]
        # A weak rhythm is no evidence that the leaf was crooked.
        sure = row["gain"] >= 1.18 and abs(row["tilt"]) < LIMIT
        out[key(doc, f)] = {
            "name": name,
            "letter": f["letter"],
            "pitch": row["pitch"],
            "strength": row["strength"],
            "tilt": row["tilt"] if sure else 0.0,
        }
        now = out[key(doc, f)]
        now["snap"] = whole_lines(im, f["box"], now["pitch"], now["tilt"])
    return out


def update(documents, file):
    """Measure the passages that have no measure yet and drop those no longer shown.

    The scans must already be the gray copies.
    """
    fields = ("src", "focus", "clockwise", "counterclockwise", "half_turn", "image_sha256")
    held = {} if not file.is_file() else json.loads(file.read_text())
    rows, items = {}, []
    for name, doc in documents.items():
        keys = [key(doc, f) for f in doc["focus"]]
        if all(k in held for k in keys):
            rows.update({k: held[k] for k in keys})
        else:
            items.append((name, {f: doc[f] for f in fields if f in doc}))
    if items:
        with ProcessPoolExecutor(min(10, os.cpu_count() or 1)) as pool:
            for found in pool.map(inspect, items, chunksize=4):
                rows.update(found)
    text = "{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n"
    if not file.is_file() or file.read_text() != text:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    return len(items)
