#!/usr/bin/env python3
"""Draw the real generated stages straight from the game code (no browser needed).

The stage generators are executed in Duktape exactly as the game runs them, then
every brick is drawn with the same palette / rim / accent rules the canvas uses,
so the sheet shows the shapes, the row counts and the 900-stage difficulty.

Usage: python3 tools/render_stage_preview.py [1,2,4,6,7,8,899,900,912]
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import re
import sys

import dukpy
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
GAME = ROOT / "app" / "src" / "main" / "assets" / "index.html"
DEFAULT_OUT = pathlib.Path("/workspace/downloads/neon-breaker-1000/stage_shapes_preview_104.png")

W, H = 390, 660

HARNESS = r"""
var W = %(w)d, H = %(h)d;
var bricks = [];
%(difficulty)s
%(shapes)s
%(styles)s
var out = [];
var stages = %(stages)s;
for (var i = 0; i < stages.length; i++) {
  var s = stages[i];
  generateStageBricks(s);
  var list = [];
  for (var j = 0; j < bricks.length; j++) {
    var b = bricks[j];
    list.push({ x: b.x, y: b.y, w: b.w, h: b.h, hp: b.hp, maxHp: b.maxHp,
                u: b.unbreakable ? 1 : 0, d: b.dot ? 1 : 0, a: b.accent ? 1 : 0,
                band: b.band || 0, tint: b.tint || 0 });
  }
  var diff = getStageDifficulty(s);
  out.push({ stage: s, bricks: list, theme: getStageThemeName(s),
             paddle: diff.paddleWidthRatio, speed: diff.baseBallSpeed,
             rows: countRows(list), pattern: isShapeStage(s) ? getShapeForStage(s).id : (isDotBonusStage(s) ? 'DOT ' + getDotShape(s).id : getGeometryPattern(s)) });
}
var styles = {};
for (var k = 1; k <= 18; k++) { var st = getBrickStyle(k); styles[k] = { fill: st.fill, glow: st.glow, border: st.border, label: st.label }; }
styles[99] = (function () { var st = getBrickStyle(99); return { fill: st.fill, glow: st.glow, border: st.border, label: st.label }; })();
JSON.stringify({ stages: out, styles: styles, accents: DOT_ACCENTS, bands: DOT_BANDS });

function countRows(list) {
  var seen = {}, n = 0;
  for (var i = 0; i < list.length; i++) { var key = Math.round(list[i].y * 10); if (!seen[key]) { seen[key] = 1; n++; } }
  return n;
}
"""


KOREAN_FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.otf"


def font(size: int, bold: bool = False):
    candidates = [
        KOREAN_FONT,
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for c in candidates:
        if pathlib.Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def slice_between(doc: str, start: str, end: str) -> str:
    i = doc.index(start)
    j = doc.index(end, i)
    return doc[i:j]


def collect(stages: list[int]) -> dict:
    doc = GAME.read_text(encoding="utf-8")
    script = "\n".join([
        slice_between(doc, "      // --- 6. 1,000-Stage Sector & Difficulty Engine ---",
                      "      function getStageThemeName(stage) {"),
        slice_between(doc, "      function getStageThemeName(stage) {",
                      "      // --- 6b. SHAPE LIBRARY"),
        slice_between(doc, "      // --- 6b. SHAPE LIBRARY",
                      "      // --- 7. Game State & Entities ---"),
        slice_between(doc, "      function generateStageBricks(stage) {",
                      "      function resetPaddleAndBall() {"),
        slice_between(doc, "      const BRICK_STYLES = {",
                      "      function initStars() {"),
    ])
    code = HARNESS % {
        "w": W, "h": H,
        "stages": json.dumps(stages),
        "difficulty": "", "shapes": script,
        "styles": "",
    }
    # the harness already embeds the shape/styles code through %(shapes)s; drop the empty slots
    code = code.replace('var bricks = [];\n\n\nvar out', 'var bricks = [];\n\n\nvar out')
    return json.loads(dukpy.evaljs(code))


def hex_rgb(c: str):
    c = c.strip()
    if c.startswith("#"):
        h = c[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = re.match(r"rgba?\(([^)]+)\)", c)
    if m:
        parts = [float(x) for x in m.group(1).split(",")]
        return tuple(int(x) for x in parts[:3])
    return (255, 255, 255)


def draw_stage(data: dict) -> Image.Image:
    S = 2  # supersample for crisp edges
    img = Image.new("RGB", (W * S, H * S), (4, 6, 14))
    d = ImageDraw.Draw(img, "RGBA")

    # background grid
    for gx in range(0, W, 32):
        d.line([(gx * S, 0), (gx * S, H * S)], fill=(56, 189, 248, 14), width=1)
    for gy in range(0, H, 32):
        d.line([(0, gy * S), (W * S, gy * S)], fill=(56, 189, 248, 14), width=1)
    # a few stars
    for i in range(40):
        x = (i * 97 % W) * S
        y = (i * 151 % H) * S
        r = (1 + (i % 3) * 0.6) * S
        d.ellipse([x - r, y - r, x + r, y + r], fill=(224, 242, 254, 90))

    styles = data["styles"]
    accents = data["accents"]
    bands = data["bands"]

    for b in data["stages"][0]["bricks"]:
        x, y, w, h = b["x"] * S, b["y"] * S, b["w"] * S, b["h"] * S
        if b["d"]:
            if b["a"]:
                pal = accents[b["tint"] % len(accents)]
                edge = hex_rgb(pal["edge"])
            else:
                pal = bands[b["band"] % len(bands)]
                edge = hex_rgb(pal["edge"])
            damaged = b["hp"] < b["maxHp"]
            fill = (15, 23, 42) if damaged else hex_rgb(pal["fill"])
            d.rectangle([x, y, x + w, y + h], fill=fill + (255,))
            d.rectangle([x, y, x + w - 1, y + h - 1], outline=edge + (255,), width=max(1, S))
            if not damaged:
                d.rectangle([x + w * 0.24, y + h * 0.24, x + w * 0.76, y + h * 0.76],
                            fill=(255, 255, 255, 60 if b["a"] else 26))
            continue

        if b["a"]:
            pal = accents[b["tint"] % len(accents)]
            d.rounded_rectangle([x, y, x + w, y + h], radius=4 * S, fill=hex_rgb(pal["fill"]) + (255,))
            d.rounded_rectangle([x, y, x + w, y + h], radius=4 * S, outline=hex_rgb(pal["glow"]) + (90,), width=3 * S)
            d.rounded_rectangle([x, y, x + w, y + h], radius=4 * S, outline=(255, 255, 255, 255), width=max(1, S))
            continue

        st = styles[str(99 if b["u"] else min(18, max(1, b["hp"])))]
        d.rounded_rectangle([x, y, x + w, y + h], radius=4 * S, fill=hex_rgb(st["fill"]) + (255,))
        if not b["u"]:
            d.rounded_rectangle([x, y, x + w, y + h], radius=4 * S, outline=hex_rgb(st["glow"]) + (70,), width=3 * S)
        d.rounded_rectangle([x, y, x + w, y + h], radius=4 * S, outline=hex_rgb(st["border"]) + (255,), width=max(1, S))
        if st["label"] and b["hp"] < 10:
            f = font(max(8, int(9 * S * 0.9)), bold=True)
            text = st["label"]
            tw = d.textlength(text, font=f)
            d.text((x + w / 2 - tw / 2, y + h / 2 - 6 * S), text, font=f,
                   fill=(226, 232, 240) if b["u"] else (255, 255, 255))

    # paddle + ball
    st0 = data["stages"][0]
    pw = max(46, round(W * st0["paddle"]))
    py = H - 34
    d.rounded_rectangle([(W - pw) / 2 * S, py * S, (W + pw) / 2 * S, (py + 14) * S],
                        radius=7 * S, fill=(56, 189, 248, 255))
    d.rounded_rectangle([(W - pw) / 2 * S, py * S, (W + pw) / 2 * S, (py + 14) * S],
                        radius=7 * S, outline=(224, 242, 254, 255), width=S)
    r = 7.5 * S
    d.ellipse([W / 2 * S - r, (py - 2 - 7.5) * S - r, W / 2 * S + r, (py - 2 - 7.5) * S + r],
              fill=(253, 224, 71, 255), outline=(255, 255, 255, 255), width=S)

    return img.resize((W, H), Image.LANCZOS)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("stages", nargs="?", default="1,2,4,6,7,8,899,900,912")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()
    stages = [int(x) for x in args.stages.split(",") if x.strip()]
    data = collect(stages)

    tiles = []
    for st in data["stages"]:
        sub = {"styles": data["styles"], "accents": data["accents"], "bands": data["bands"],
               "stages": [st]}
        tiles.append((st, draw_stage(sub)))

    cols = 3
    rows = math.ceil(len(tiles) / cols)
    pad = 16
    cap = 62
    head = 108
    tw, th = tiles[0][1].size
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, head + rows * (th + cap + pad) + pad), (4, 6, 14))
    d = ImageDraw.Draw(sheet)
    d.text((pad + 4, 20), "NEON BREAKER 1000  v1.0.4  ·  STAGE SHAPES", fill=(103, 232, 249), font=font(32, True))
    d.text((pad + 4, 62),
           "고양이 · 강아지 · 물병 · 별 · 인형 → 24가지  |  초반 6~9줄 → 900스테이지 15~16줄 · 도트 14→24줄",
           fill=(148, 163, 184), font=font(17))

    for i, (st, tile) in enumerate(tiles):
        x = pad + (i % cols) * (tw + pad)
        y = head + (i // cols) * (th + cap + pad)
        sheet.paste(tile, (x, y))
        d.rectangle([x, y, x + tw - 1, y + th - 1], outline=(30, 41, 59))
        num = st["stage"]
        name = st["pattern"]
        d.text((x + 2, y + th + 6), f"STAGE {num}", fill=(244, 114, 182), font=font(19, True))
        d.text((x + 2, y + th + 30),
               f"{name} · {st['rows']} rows · {len(st['bricks'])} bricks · "
               f"paddle {round(st['paddle']*100)}% · {round(st['speed'])}px/s",
               fill=(226, 232, 240), font=font(13))

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print("saved", out, sheet.size)
    for st in data["stages"]:
        print(f"  stage {st['stage']:>3}: {st['pattern']:<12} rows={st['rows']:<2} bricks={len(st['bricks']):<4} "
              f"paddle={st['paddle']:.3f} speed={st['speed']:.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
