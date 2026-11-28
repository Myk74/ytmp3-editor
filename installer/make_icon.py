"""Erzeugt installer/app.ico (gleiches Motiv wie das Favicon der Oberfläche).

    .venv\\Scripts\\python installer\\make_icon.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
C1, C2 = (0x7C, 0x5C, 0xFF), (0x22, 0xD3, 0xEE)
# Balken des Favicons (viewBox 32): x, y-Anfang, y-Ende
BARS = [(7, 14, 18), (11, 10, 22), (15, 13, 19), (19, 8, 24), (23, 12, 20)]


def render(size: int) -> Image.Image:
    scale = 4  # überabgetastet zeichnen, dann verkleinern (glatte Kanten)
    s = size * scale
    grad = Image.new("RGBA", (s, s))
    px = grad.load()
    for y in range(s):
        for x in range(s):
            t = (x + y) / (2 * (s - 1))
            px[x, y] = tuple(round(a + (b - a) * t) for a, b in zip(C1, C2)) + (255,)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, s - 1, s - 1), radius=round(s * 8 / 32), fill=255)
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)
    draw = ImageDraw.Draw(img)
    u = s / 32
    width = max(scale, round(2.6 * u))
    for x, y0, y1 in BARS:
        cx = x * u
        draw.line((cx, y0 * u, cx, y1 * u), fill="white", width=width)
        r = width / 2
        for cy in (y0 * u, y1 * u):  # runde Enden
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill="white")
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    images = [render(n) for n in SIZES]
    out = HERE / "app.ico"
    images[-1].save(out, format="ICO", sizes=[(n, n) for n in SIZES], append_images=images[:-1])
    images[-1].save(HERE / "app.png")
    print(f"{out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
