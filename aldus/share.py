"""Write a smaller PDF of a finished book, for reading on a screen and passing around.

The print PDF keeps every scan whole and at full size, even where the page shows
two lines of it. Here each scan is reduced to the resolution at which the page
shows it, and the parts that no page shows are left blank. The type, the links
and the layout do not change.
"""

from __future__ import annotations

import io
from math import hypot

import pikepdf
from PIL import Image

from .common import require

SMALL = 60_000  # bytes; an image under this size is left alone


def times(m, n):
    a, b, c, d, e, f = m
    g, h, i, j, k, p = n
    return (
        a * g + b * i,
        a * h + b * j,
        c * g + d * i,
        c * h + d * j,
        e * g + f * i + k,
        e * h + f * j + p,
    )


def corners(box, m):
    a, b, c, d, e, f = m
    x0, y0, x1, y1 = box
    points = [(a * x + c * y + e, b * x + d * y + f) for x in (x0, x1) for y in (y0, y1)]
    xs, ys = zip(*points, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def meet(p, q):
    return max(p[0], q[0]), max(p[1], q[1]), min(p[2], q[2]), min(p[3], q[3])


def inverse(m):
    a, b, c, d, e, f = m
    n = a * d - b * c
    return d / n, -b / n, -c / n, a / n, (c * f - d * e) / n, (b * e - a * f) / n


def shown(content, matrix, clip, seen):
    """Note each image drawn: its scale in points, and the part inside the clipping box."""
    stack, path = [], None
    for op in pikepdf.parse_content_stream(content):
        name = str(op.operator)
        if name == "q":
            stack.append((matrix, clip))
        elif name == "Q":
            matrix, clip = stack.pop()
        elif name == "cm":
            matrix = times([float(x) for x in op.operands], matrix)
        elif name == "re":
            x, y, w, h = (float(v) for v in op.operands)
            path = corners((x, y, x + w, y + h), matrix)
        elif name in ("W", "W*") and path:
            clip = meet(clip, path)
        elif name in ("m", "l", "c"):
            path = None
        elif name == "Do":
            item = content.Resources.XObject[str(op.operands[0])]
            if item.Subtype == "/Form":
                inner = times([float(x) for x in item.get("/Matrix", [1, 0, 0, 1, 0, 0])], matrix)
                shown(item, inner, clip, seen)
                continue
            part = meet(clip, corners((0, 0, 1, 1), matrix))
            if part[0] < part[2] and part[1] < part[3]:
                size = hypot(*matrix[:2]), hypot(*matrix[2:4])
                view = corners(part, inverse(matrix))
                seen.setdefault(item.objgen, (item, []))[1].append((size, view))


def reduced(item, uses, dpi):
    """The image at the size it is shown, blank wherever no page shows it."""
    raw = item.read_raw_bytes()
    if len(raw) < SMALL or "/SMask" in item or "/DCTDecode" not in str(item.Filter):
        return None
    with Image.open(io.BytesIO(raw)) as im:
        if im.mode not in ("L", "RGB"):
            return None
        w, h = im.size
        wide, high = (max(size[k] for size, _ in uses) * dpi / 72 for k in (0, 1))
        scale = min(1, max(wide / w, high / h))
        to = max(1, round(w * scale)), max(1, round(h * scale))
        small = im.resize(to, Image.LANCZOS)
    page = Image.new(small.mode, to, "white")
    for _, (x0, y0, x1, y1) in uses:
        box = [x0 * to[0] - 8, (1 - y1) * to[1] - 8, x1 * to[0] + 8, (1 - y0) * to[1] + 8]
        box = [round(min(max(v, 0), to[k % 2])) for k, v in enumerate(box)]
        page.paste(small.crop(box), box[:2])
    held = io.BytesIO()
    page.save(held, "JPEG", quality=85, subsampling=0, optimize=True)
    return (held.getvalue(), *to) if held.tell() < len(raw) else None


def share(source, file, dpi=220):
    require(source.is_file(), "Build the book first")
    with pikepdf.open(source) as pdf:
        seen = {}
        for page in pdf.pages:
            shown(page, (1, 0, 0, 1, 0, 0), tuple(float(v) for v in page.mediabox), seen)
        for item, uses in seen.values():
            made = reduced(item, uses, dpi)
            if made:
                data, item.Width, item.Height = made
                item.write(data, filter=pikepdf.Name.DCTDecode)
        pdf.save(file, object_stream_mode=pikepdf.ObjectStreamMode.generate, linearize=True)
        pages = len(pdf.pages)
    return {"file": str(file), "pages": pages, "megabytes": round(file.stat().st_size / 1e6)}
