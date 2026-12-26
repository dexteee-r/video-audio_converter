"""
make_icon.py - Generate the application icon (packaging/icon/icon.ico)

« Noir braise » identity: the pixel mark of the web app, ember squares on a
near-black card. Vector-drawn (no font dependency) for crisp scaling.
Run once; re-run to regenerate.
"""

import os

from PIL import Image, ImageDraw

# Theme colors
BG = (5, 5, 5, 255)            # #050505
BORDER = (77, 70, 60, 255)     # #4D463C
AMBER = (255, 138, 42, 255)    # #FF8A2A
YELLOW = (255, 215, 94, 255)   # #FFD75E

# Cells of the 3x3 mark; the centre one is yellow.
CELLS = [(0, 0), (2, 0), (1, 1), (0, 2), (1, 2), (2, 1)]


def render(size: int) -> Image.Image:
    """Render the icon at the given square size with 4x supersampling."""
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    margin = int(s * 0.04)
    d.rounded_rectangle([margin, margin, s - margin, s - margin], radius=int(s * 0.18),
                        fill=BG, outline=BORDER, width=max(2, int(s * 0.016)))

    cell = s * 0.2
    gap = s * 0.025
    origin = (s - 3 * cell - 2 * gap) / 2
    for col, row in CELLS:
        x = origin + col * (cell + gap)
        y = origin + row * (cell + gap)
        d.rectangle([x, y, x + cell, y + cell], fill=YELLOW if (col, row) == (1, 1) else AMBER)

    return img.resize((size, size), Image.LANCZOS)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, "icon.ico")
    sizes = [16, 24, 32, 48, 64, 128, 256]
    render(256).save(out, format="ICO", sizes=[(n, n) for n in sizes])
    print(f"Icon written: {out}")


if __name__ == "__main__":
    main()
