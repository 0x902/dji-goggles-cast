"""Draw the GoggleCast logo (the same shapes as goggle_cast/app/ui/icon.svg) into the app icons.

Writes packaging/goggle-cast.ico, packaging/goggle-cast.icns, goggle_cast/app/ui/icon.ico (window and tray),
and docs/images/icon.png. Needs Pillow.
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
LIME, INK = (198, 255, 61, 255), (10, 13, 18, 255)
SIZE = 1024
U = SIZE / 32  # one unit of the 32 x 32 SVG


def p(*xy):
    return [v * U for v in xy]


def arc(draw, x1, x2, y, r, width):
    """The SVG arc from (x1, y) to (x2, y) bulging upward, with round caps."""
    half = (x2 - x1) / 2
    cx, cy = x1 + half, y + math.sqrt(r * r - half * half)
    start = math.degrees(math.atan2(y - cy, x1 - cx)) % 360
    end = math.degrees(math.atan2(y - cy, x2 - cx)) % 360
    # Pillow grows the stroke inward from the box, so widen the box to center the stroke on r
    outer = r + width / 2
    draw.arc(p(cx - outer, cy - outer, cx + outer, cy + outer), start, end, fill=INK, width=round(width * U))
    for x in (x1, x2):
        draw.ellipse(p(x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=INK)


def logo():
    image = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(p(0, 0, 32, 32), radius=8 * U, fill=LIME)
    arc(draw, 12.3, 19.7, 8.9, 5.2, 1.9)
    arc(draw, 14.4, 17.6, 11, 2.2, 1.9)
    # goggle body, then the nose notch and the lenses cut back out in lime
    draw.rounded_rectangle(p(5.5, 13.5, 26.5, 24.1), radius=5 * U, fill=INK)
    draw.polygon(p(12.7, 24.2, 14.3, 22.1, 17.7, 22.1, 19.3, 24.2), fill=LIME)
    for cx in (11.1, 20.9):
        draw.ellipse(p(cx - 2.9, 16, cx + 2.9, 21.8), fill=LIME)
    return image


def main():
    image = logo()
    image.save(ROOT/'packaging'/'goggle-cast.ico', sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    image.save(ROOT/'packaging'/'goggle-cast.icns')
    image.save(ROOT/'goggle_cast'/'app'/'ui'/'icon.ico', sizes=[(s, s) for s in (16, 20, 24, 32, 48, 64, 256)])
    image.resize((256, 256), Image.LANCZOS).save(ROOT/'docs'/'images'/'icon.png')
    print('Wrote goggle-cast.ico, goggle-cast.icns, and docs/images/icon.png')


if __name__ == '__main__':
    main()
