# -*- coding: utf-8 -*-
"""Generate the application icons.

Icons are produced from this script rather than committed as opaque binaries,
so the mark can be regenerated at any size and its provenance is clear.

    python tools/generate_icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "frontend" / "assets" / "icons"

# A bridge of negative space separates the cross from the heart's tip.
TEAL = "#006E65"
MINT = "#23B99A"
HEART = [
    (50, 19),
    (26, -9, -10, 18, 7, 49),
    (10, 54, 13, 58, 17, 62),
    (35, 49, 65, 49, 83, 62),
    (87, 58, 90, 54, 93, 49),
    (110, 18, 74, -9, 50, 19),
]
TIP = [
    (23, 69),
    (39, 58, 61, 58, 77, 69),
    (69, 77, 60, 85, 53, 91),
    (51, 93, 49, 93, 47, 91),
    (40, 85, 31, 77, 23, 69),
]


def curve(points):
    x, y = points[0]
    yield x, y
    for a, b, c, d, end_x, end_y in points[1:]:
        for step in range(1, 65):
            t = step / 64
            u = 1 - t
            yield (u**3*x + 3*u*u*t*a + 3*u*t*t*c + t**3*end_x,
                   u**3*y + 3*u*u*t*b + 3*u*t*t*d + t**3*end_y)
        x, y = end_x, end_y


def draw_icon(size: int, maskable: bool = False, *, standalone=False) -> Image.Image:
    side = size * 4
    image = Image.new("RGBA", (side, side))
    draw = ImageDraw.Draw(image)
    if not standalone:
        draw.rounded_rectangle((0, 0, side-1, side-1),
                               radius=0 if maskable else side*.23, fill="white")
    scale = side / 100 * (1 if standalone else .73 if maskable else .87)
    offset = (side - scale * 100) / 2
    for shape, color in [(HEART, TEAL), (TIP, MINT)]:
        draw.polygon([(offset+x*scale, offset+y*scale) for x,y in curve(shape)], fill=color)
    for rect in [(45, 21, 55, 49), (36, 30, 64, 40)]:
        draw.rounded_rectangle([offset+n*scale for n in rect], radius=2*scale, fill="white")
    return image.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    draw_icon(192, standalone=True).save(OUT / "sasthosetu.png")
    draw_icon(192).save(OUT / "icon-192.png")
    draw_icon(512).save(OUT / "icon-512.png")
    draw_icon(512, maskable=True).save(OUT / "icon-maskable-512.png")
    draw_icon(180).save(OUT / "apple-touch-icon.png")
    draw_icon(32).save(OUT / "favicon-32.png")
    print(f"icons written to {OUT}")


if __name__ == "__main__":
    main()
