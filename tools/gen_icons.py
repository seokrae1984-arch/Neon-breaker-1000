#!/usr/bin/env python3
"""Generate launcher icons for NEON BREAKER 1000.

Outputs:
  app/src/main/res/mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher.png        (square, legacy)
  .../ic_launcher_round.png                                                        (circular, legacy API 24-25)
  docs/play-store-icon-512.png                                                     (Play Console 512x512)

Adaptive icons for API 26+ are XML (mipmap-anydpi-v26 + drawable/ic_launcher_foreground.xml)
and are written separately, not by this script.

Run: python3 tools/gen_icons.py
"""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "app" / "src" / "main" / "res"
DOCS = ROOT / "docs"

BG = (4, 6, 14)
CYAN = (34, 211, 238)
PURPLE = (168, 85, 247)
MAGENTA = (232, 121, 249)

DENSITIES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
SS = 4  # supersampling factor


def draw_art(size: int, round_mask: bool) -> Image.Image:
    """Draw the icon at `size` px (supersampled, then downscaled)."""
    s = size * SS
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Background
    if round_mask:
        d.ellipse([0, 0, s - 1, s - 1], fill=BG)
    else:
        radius = int(s * 0.22)
        d.rounded_rectangle([0, 0, s - 1, s - 1], radius=radius, fill=BG)

    # Glow layer (drawn separately, blurred, then composited)
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)

    def rect(x0, y0, x1, y1, color, r=0):
        box = [x0 * s, y0 * s, x1 * s, y1 * s]
        if r:
            d.rounded_rectangle(box, radius=int(r * s), fill=color)
            gd.rounded_rectangle(box, radius=int(r * s), fill=color)
        else:
            d.rectangle(box, fill=color)
            gd.rectangle(box, fill=color)

    def circle(cx, cy, rad, color):
        box = [(cx - rad) * s, (cy - rad) * s, (cx + rad) * s, (cy + rad) * s]
        d.ellipse(box, fill=color)
        gd.ellipse(box, fill=color)

    # Bricks (three hits, alternating neon)
    rect(0.25, 0.31, 0.39, 0.38, CYAN)
    rect(0.43, 0.31, 0.57, 0.38, PURPLE)
    rect(0.61, 0.31, 0.75, 0.38, MAGENTA)
    # Ball
    circle(0.50, 0.50, 0.065, MAGENTA)
    # Paddle
    rect(0.28, 0.66, 0.72, 0.735, CYAN, r=0.035)

    glow = glow.filter(ImageFilter.GaussianBlur(radius=s * 0.035))
    img = Image.alpha_composite(img, glow)

    # Re-draw the crisp shapes on top so edges stay sharp
    d = ImageDraw.Draw(img)
    d.rectangle([0.25 * s, 0.31 * s, 0.39 * s, 0.38 * s], fill=CYAN)
    d.rectangle([0.43 * s, 0.31 * s, 0.57 * s, 0.38 * s], fill=PURPLE)
    d.rectangle([0.61 * s, 0.31 * s, 0.75 * s, 0.38 * s], fill=MAGENTA)
    d.ellipse([(0.50 - 0.065) * s, (0.50 - 0.065) * s,
               (0.50 + 0.065) * s, (0.50 + 0.065) * s], fill=MAGENTA)
    d.rounded_rectangle([0.28 * s, 0.66 * s, 0.72 * s, 0.735 * s],
                        radius=int(0.035 * s), fill=CYAN)

    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    for density, size in DENSITIES.items():
        out_dir = RES / f"mipmap-{density}"
        out_dir.mkdir(parents=True, exist_ok=True)
        draw_art(size, round_mask=False).save(out_dir / "ic_launcher.png", optimize=True)
        draw_art(size, round_mask=True).save(out_dir / "ic_launcher_round.png", optimize=True)
        print(f"wrote mipmap-{density}/ic_launcher[_round].png ({size}x{size})")

    DOCS.mkdir(parents=True, exist_ok=True)
    draw_art(512, round_mask=False).save(DOCS / "play-store-icon-512.png", optimize=True)
    print("wrote docs/play-store-icon-512.png")


if __name__ == "__main__":
    main()
