"""Cover aus Thumbnail oder Bilddatei: schwarze Ränder entfernen, quadratisch zuschneiden."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from .errors import AppError


def make_cover(src: str | Path | bytes, size: int = 800, square: bool = True) -> bytes:
    try:
        im = Image.open(BytesIO(src) if isinstance(src, (bytes, bytearray)) else src)
        im = ImageOps.exif_transpose(im).convert("RGB")
    except Exception as exc:
        raise AppError("Das Bild konnte nicht gelesen werden.", str(exc)) from exc

    # Letterbox-/Pillarbox-Ränder (fast schwarz) entfernen
    mask = im.convert("L").point(lambda v: 255 if v > 24 else 0)
    bbox = mask.getbbox()
    if bbox:
        bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if bw > im.width * 0.3 and bh > im.height * 0.3 and (bw < im.width - 4 or bh < im.height - 4):
            im = im.crop(bbox)

    if square:
        w, h = im.size
        s = min(w, h)
        left, top = (w - s) // 2, (h - s) // 2
        im = im.crop((left, top, left + s, top + s))
    size = max(100, int(size))
    if max(im.size) > size:
        im.thumbnail((size, size), Image.LANCZOS)
    buf = BytesIO()
    im.save(buf, "JPEG", quality=90, optimize=True)
    return buf.getvalue()
