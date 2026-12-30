"""Print in black ink alone. Text stays text, and each scan keeps its own pixels."""

from __future__ import annotations

import os
from hashlib import sha256

import pikepdf
from PIL import Image, ImageOps
from reportlab.lib.colors import HexColor

from .common import command, require, sha
from .sheet import INK, MUTED, PAPER, RULE, SEA, SEAL, WHITE, Sheet

BLACK = "#000000"
TONES = {INK: 0, BLACK: 0, SEA: 0.13, SEAL: 0.04, MUTED: 0.22, RULE: 0.56, WHITE: 1}
RGB = {tuple(round(a, 4) for a in HexColor(k).rgb()): g for k, g in TONES.items()}


def tone(components):
    r, g, b = [float(c) for c in components]
    key = tuple(round(a, 4) for a in (r, g, b))
    return RGB.get(key, round(0.299 * r + 0.587 * g + 0.114 * b, 5))


def press_ink(stream):
    """The drawing commands of a page or a map, with every color as a gray."""
    ops = []
    for args, op in pikepdf.parse_content_stream(stream):
        name = str(op)
        if name in ("rg", "RG"):
            ops.append(([tone(args)], pikepdf.Operator("g" if name == "rg" else "G")))
        elif name in ("k", "K"):
            c, m, y, k = (float(v) for v in args)
            rgb = [(1 - v) * (1 - k) for v in (c, m, y)]
            ops.append(([tone(rgb)], pikepdf.Operator("g" if name == "k" else "G")))
        else:
            ops.append((args, op))
    return pikepdf.unparse_content_stream(ops)


def drawings(form):
    """The drawing and every drawing and mask inside it, each once."""
    seen, waiting = {}, [form]
    while waiting:
        x = waiting.pop()
        if x.objgen in seen or x.get("/Subtype") != "/Form":
            continue
        seen[x.objgen] = x
        held = x.get("/Resources", {})
        waiting += held.get("/XObject", {}).values()
        masks = [s.get("/SMask") for s in held.get("/ExtGState", {}).values()]
        waiting += [m.G for m in masks if isinstance(m, pikepdf.Dictionary)]
    return list(seen.values())


def press_form(form):
    for x in drawings(form):
        x.write(press_ink(x))
        # Even gray ink in a transparency group can reach the color plates, unless the group is gray.
        if "/Group" in x:
            x.Group = pikepdf.Dictionary(x.Group)
            x.Group.CS = pikepdf.Name.DeviceGray


class MonoSheet(Sheet):
    def colour(self, c):
        self.canvas.setFillGray(TONES.get(c, tone(HexColor(c).rgb())))

    def stroke(self, c, width):
        self.canvas.setStrokeGray(TONES.get(c, tone(HexColor(c).rgb())))
        self.canvas.setLineWidth(width)

    def centred(self, x, y, value, font, size, color=SEA, anchor=0, link=None):
        if font == "Ancestor" and color == INK:
            font = "Relative"
        return super().centred(x, y, value, font, size, color, anchor, link)


def negative(source, folder):
    """A gray copy of a scan. A JPEG keeps its luminance without a second lossy compression."""
    folder.mkdir(exist_ok=True, parents=True)
    out = folder / (sha(source) + ".jpg")
    if out.is_file():
        return out
    part = out.with_suffix(f".{os.getpid()}")
    with Image.open(source) as photo:
        turned = photo.getexif().get(0x0112, 1) != 1
        plain = photo.format == "JPEG" and photo.mode in ("L", "RGB") and not turned
        if not plain:
            # Other formats, and photographs that rely on a rotation flag, are written out upright.
            upright = ImageOps.exif_transpose(photo)
            if "A" in upright.getbands() or "transparency" in upright.info:
                paper = Image.new("RGBA", upright.size, "white")
                upright = Image.alpha_composite(paper, upright.convert("RGBA"))
            if upright.mode.startswith("I"):  # sixteen bits to a sample
                upright = upright.point(lambda v: v / 256)
            upright.convert("L").save(part, "JPEG", quality=95, subsampling=0)
        flags = ["-grayscale"] if photo.mode == "RGB" else []
    if plain:
        command("jpegtran", "-copy", "none", *flags, "-outfile", part, source)
    part.replace(out)
    return out


def place_map(page, source, box):
    """Put a drawn map on its page without rasterizing it. Return its resource name."""
    held = [k for k in page.get("/Resources", {}).get("/XObject", {}) if k.startswith("/Locator")]
    name = "/Locator" + (str(len(held) + 1) if held else "")
    form = source.as_form_xobject()
    ref = page.add_resource(form, pikepdf.Name.XObject, pikepdf.Name(name), replace_existing=False)
    draw = page.calc_form_xobject_placement(form, ref, box, allow_expand=True)
    page.contents_add(b"q\n", prepend=True)
    page.contents_add(b"Q\n" + draw)
    page.contents_coalesce()
    return name


def set_levels(pdf, levels):
    """Set the range of gray in which a scan is shown. LEVELS is keyed by the digest of the scan.

    PDF applies /Decode as it shows the picture, so the bytes of the scan stay as they were.
    """
    needed = set(levels)
    for image in pdf.objects:
        if not isinstance(image, pikepdf.Stream) or image.get("/Subtype") != "/Image":
            continue
        digest = sha256(image.read_raw_bytes()).hexdigest()
        if digest in levels:
            low, high = levels[digest]
            image.Decode = pikepdf.Array(
                [round(-low / (high - low), 6), round((255 - low) / (high - low), 6)]
            )
            needed.discard(digest)
    require(not needed, "A scan with its own levels is not in the book")


def finish(work, dest, overlays, maps, levels, color=()):
    """Place the maps and leave only black ink. COLOR lists the pages that keep their own inks."""
    with pikepdf.open(work) as doc:
        for n, key, x, y, w, h in overlays:
            box = pikepdf.Rectangle(x, PAPER[1] - y - h, x + w, PAPER[1] - y)
            with pikepdf.open(maps[key]["file"]) as plate:
                name = place_map(doc.pages[n - 1], plate.pages[0], box)
            form = doc.pages[n - 1].Resources.XObject[name]
            press_form(form)
            doc.pages[n - 1].obj.Group = pikepdf.Dictionary(
                Type=pikepdf.Name.Group, S=pikepdf.Name.Transparency, CS=pikepdf.Name.DeviceGray
            )
        for n, p in enumerate(doc.pages, 1):
            if n not in color:
                p.Contents = doc.make_stream(press_ink(p))
        set_levels(doc, levels)
        doc.Root.PageLayout = pikepdf.Name.TwoPageRight
        doc.Root.ViewerPreferences = pikepdf.Dictionary(
            Duplex=pikepdf.Name.DuplexFlipLongEdge,
            PrintScaling=pikepdf.Name("/None"),
            DisplayDocTitle=True,
        )
        for key in ("/CreationDate", "/ModDate", "/Creator"):
            if key in doc.docinfo:
                del doc.docinfo[key]
        doc.save(dest, deterministic_id=True, linearize=True)
