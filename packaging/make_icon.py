"""Draw the WHISPERS icon and write it as whispers/gui/whispers.ico.

The icon is five bars of a sound level on a dark square: what the program
works on, drawn in the two colours of its window. It is kept in the
repository as the .ico this writes; run this again only to change it.

    python packaging/make_icon.py

Needs Pillow. Each size is drawn on its own rather than shrunk from the
largest, so the bars of the 16-pixel icon fall on whole pixels.
"""

from __future__ import annotations

from pathlib import Path
from typing import List

from PIL import Image, ImageDraw

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
GROUND = (28, 33, 40, 255)
BAR = (76, 141, 255, 255)
# How tall each bar is, as a share of the tallest.
LEVELS = (0.38, 0.68, 1.0, 0.62, 0.32)
ICON = Path(__file__).resolve().parent.parent / "whispers" / "gui" / "whispers.ico"


def draw(size: int) -> Image.Image:
    """The icon at ``size`` pixels square."""
    # Drawn several times larger and brought down, for smooth edges; the
    # measures are whole pixels of the final size, so nothing blurs.
    over = 8
    image = Image.new("RGBA", (size * over, size * over), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle(
        (0, 0, size * over - 1, size * over - 1),
        radius=round(size * over * 0.2),
        fill=GROUND,
    )
    bar = max(2, round(size / 9))
    gap = max(1, round(size / 18))
    across = len(LEVELS) * bar + (len(LEVELS) - 1) * gap
    left = (size - across) // 2
    tallest = size - 2 * max(3, round(size * 0.22))
    for place, level in enumerate(LEVELS):
        high = max(2, round(tallest * level))
        x = left + place * (bar + gap)
        top = (size - high) // 2
        pen.rounded_rectangle(
            (x * over, top * over, (x + bar) * over - 1, (top + high) * over - 1),
            radius=bar * over // 2,
            fill=BAR,
        )
    return image.resize((size, size), Image.LANCZOS)


def main() -> None:
    images: List[Image.Image] = [draw(size) for size in SIZES]
    largest = images[-1]
    largest.save(
        ICON,
        format="ICO",
        sizes=[(size, size) for size in SIZES],
        append_images=images[:-1],
    )
    print(f"Wrote {ICON} ({ICON.stat().st_size} bytes, {len(SIZES)} sizes)")


if __name__ == "__main__":
    main()
