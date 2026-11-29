#!/usr/bin/env python3
"""Verification for the top HUD layout (Pause button must never be clipped).

The bug this guards against: SCORE / BEST grow with the score (209,779 ...
99,999,999) and used to push the right-hand controls (hearts badge, shop,
mute, pause) past the right edge of the screen.

The script checks the generated Android asset (app/src/main/assets/index.html)
in three ways:

  1. Structure - the side groups are `flex: 0 0 auto` and the middle stats
     column is the only shrinkable item (`flex: 1 1 auto; min-width: 0;
     overflow: hidden`), the header itself is `overflow: hidden`. That is what
     makes clipping of the right controls impossible even if text overflows.
  2. Fonts - the widths of the numbers/labels are measured from the *bundled*
     Orbitron woff2 (instanced at each weight, so HVAR deltas are included).
     No guesswork about glyph advances.
  3. Layout arithmetic - for 360 / 390 / 412 px viewports the whole HUD is
     summed in border-box pixels with the worst-case strings
     (`1000 / 1000`, `209,779`, `99,999,999`, `❤️ ×99`) and must fit with
     positive slack. A typical in-game reading is printed next to it.

Everything is read out of the asset itself (CSS declarations and Tailwind
spacing classes), so the check fails if someone changes the markup and forgets
to re-check the layout.

Usage:  python3 tools/verify_hud_width.py [path/to/index.html]
"""

from __future__ import annotations

import io
import re
import sys
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from lxml import html as lxml_html

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "app" / "src" / "main" / "assets"
DEFAULT_TARGET = ASSETS / "index.html"

VIEWPORTS = (360, 390, 412)          # required by the brief (CSS px / dp)
EXTRA_VIEWPORT = 320                 # informational: very small phone

# Worst case the brief asks for, plus one realistic in-game reading.
WORST = dict(stage="1000 / 1000", score="209,779", best="99,999,999", lives="×99")
TYPICAL = dict(stage="87 / 1000", score="12,480", best="209,779", lives="×3")

# Tailwind spacing scale (rem -> px, 1rem = 16px), only the tokens used here.
TW_SCALE = {
    "0": 0.0, "px": 1.0, "0.5": 2.0, "1": 4.0, "1.5": 6.0, "2": 8.0,
    "2.5": 10.0, "3": 12.0, "3.5": 14.0, "4": 16.0,
}
ARBITRARY_PX = re.compile(r"^\[(-?\d+(?:\.\d+)?)px\]$")


def die(msg: str) -> None:
    raise AssertionError(msg)


# --------------------------------------------------------------------------- #
# reading the asset
# --------------------------------------------------------------------------- #
def css_block(doc: str) -> str:
    m = re.search(r"<style>(.*?)</style>", doc, re.S)
    if not m:
        die("no <style> block in the asset")
    return m.group(1)


def css_rule(css: str, selector: str) -> str:
    """Merged declarations of every rule whose selector list contains `selector`."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)      # drop comments before parsing
    bodies = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        selectors = [s.strip() for s in m.group(1).split(",")]
        if selector in selectors:
            bodies.append(m.group(2))
    if not bodies:
        die(f"CSS rule not found: {selector}")
    return "\n".join(bodies)


def css_value(body: str, prop: str) -> str:
    m = re.search(rf"(?<![\w-]){re.escape(prop)}\s*:\s*([^;]+);", body)
    if not m:
        die(f"CSS property not found: {prop} in {body[:60]!r}")
    return m.group(1).strip()


def css_px(body: str, prop: str) -> float:
    raw = css_value(body, prop)
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)px", raw)
    if not m:
        die(f"{prop} is not a plain px value: {raw!r}")
    return float(m.group(1))


def css_clamp_px(body: str, prop: str) -> tuple[float, float, float]:
    """parse clamp(<min>px, <vw>vw, <max>px) -> (min, vw_factor, max)."""
    raw = css_value(body, prop)
    m = re.fullmatch(
        r"clamp\(\s*(\d+(?:\.\d+)?)px\s*,\s*(\d+(?:\.\d+)?)vw\s*,\s*(\d+(?:\.\d+)?)px\s*\)",
        raw,
    )
    if not m:
        die(f"{prop} is not a px/vw clamp(): {raw!r}")
    return float(m.group(1)), float(m.group(2)), float(m.group(3))


def clamp_at(clamp: tuple[float, float, float], viewport: float) -> float:
    lo, vw, hi = clamp
    return max(lo, min(viewport * vw / 100.0, hi))


def tw_length(classes: str, prefix: str) -> float:
    """Resolve a Tailwind spacing class such as px-1.5 / gap-1 on an element."""
    for token in classes.split():
        if not token.startswith(prefix + "-"):
            continue
        value = token[len(prefix) + 1:]
        arb = ARBITRARY_PX.match(value)
        if arb:
            return float(arb.group(1))
        if value in TW_SCALE:
            return TW_SCALE[value]
        die(f"unsupported Tailwind spacing token: {token}")
    die(f"no '{prefix}-*' class found in: {classes!r}")


# --------------------------------------------------------------------------- #
# fonts
# --------------------------------------------------------------------------- #
class Measurer:
    def __init__(self, path: Path) -> None:
        self.data = path.read_bytes()
        self._cache: dict[int, TTFont] = {}

    def font(self, weight: int) -> TTFont:
        if weight not in self._cache:
            base = TTFont(io.BytesIO(self.data))
            if "fvar" in base:
                base = instantiateVariableFont(base, {"wght": min(900, max(400, weight))},
                                               inplace=False)
            self._cache[weight] = base
        return self._cache[weight]

    def width(self, text: str, size: float, weight: int, tracking_em: float = 0.0) -> float:
        """Advance width in px (CSS font-size from the actual woff2 metrics)."""
        font = self.font(weight)
        cmap = font.getBestCmap()
        hmtx = font["hmtx"]
        upm = font["head"].unitsPerEm
        total = 0.0
        missing = []
        for ch in text:
            gid = cmap.get(ord(ch))
            if gid is None:
                missing.append(ch)
                total += 0.5 * size      # conservative fallback for an emoji etc.
            else:
                total += hmtx[gid][0] / upm * size
        if missing:
            die(f"glyph(s) {missing!r} missing from the bundled font for {text!r}")
        return total + tracking_em * size * max(0, len(text) - 1)


# --------------------------------------------------------------------------- #
# checks
# --------------------------------------------------------------------------- #
def check_structure(doc: str, tree) -> dict:
    print("[1] Structure (nothing can push the right controls out)")

    header = tree.xpath('//header[@id="hudBar"]')
    if len(header) != 1:
        die("expected exactly one <header id='hudBar'>")
    header_classes = header[0].get("class") or ""
    for cls in ("flex", "items-center"):
        if cls not in header_classes.split():
            die(f"header is missing the '{cls}' class: {header_classes!r}")
    css = css_block(doc)
    bar = css_rule(css, "#hudBar")
    if css_value(bar, "overflow") != "hidden":
        die(f"#hudBar must clip (overflow: hidden), got {css_value(bar, 'overflow')!r}")
    if css_value(bar, "max-width") != "100%":
        die(f"#hudBar max-width = {css_value(bar, 'max-width')!r}, expected 100%")
    if "justify-between" in header_classes.split():
        print("    note: header still uses justify-between (harmless with a flex-1 child)")
    stats = css_rule(css, "#hudStats")
    for prop, want in (("flex", "1 1 auto"), ("min-width", "0"), ("overflow", "hidden")):
        got = css_value(stats, prop)
        if got != want:
            die(f"#hudStats {prop} = {got!r}, expected {want!r}")

    for sel in ("#hudStageBtn", "#hudControls", "#hudLives"):
        body = css_rule(css, sel)
        if css_value(body, "flex") not in ("0 0 auto", "none"):
            die(f"{sel} must not shrink (flex: 0 0 auto)")

    btn = css_rule(css, ".hud-icon-btn")
    if css_value(btn, "flex") != "0 0 auto":
        die(".hud-icon-btn must not shrink")
    for prop in ("width", "height"):
        css_px(btn, prop)

    for span in ("#hudScore", "#hudBest"):
        body = css_rule(css, span)
        for prop, want in (("min-width", "0"), ("overflow", "hidden"),
                           ("text-overflow", "ellipsis"), ("white-space", "nowrap")):
            if css_value(body, prop) != want:
                die(f"{span} {prop} = {css_value(body, prop)!r}, expected {want!r}")

    # markup order: stage | stats | controls, three direct children of the header
    kids = [c for c in header[0] if isinstance(c.tag, str)]
    ids = [c.get("id") for c in kids]
    if ids != ["stageSelectBtn", "hudStats", "hudControls"]:
        die(f"unexpected header children: {ids}")

    # the buttons that used to fall off the screen must all be inside #hudControls
    controls = tree.xpath('//div[@id="hudControls"]')[0]
    inside = {e.get("id") for e in controls.iter() if e.get("id")}
    for need in ("hudLives", "shopBtn", "muteBtn", "pauseBtn"):
        if need not in inside:
            die(f"#{need} is no longer inside #hudControls")

    print("    header: flex, overflow-hidden; children = STAGE | stats | controls")
    print("    #hudStats: flex 1 1 auto, min-width 0, overflow hidden (only shrinkable item)")
    print("    #hudStageBtn / #hudControls / #hudLives / .hud-icon-btn: flex 0 0 auto")
    print("    #hudLives / #shopBtn / #muteBtn / #pauseBtn all inside #hudControls")
    return {"header_classes": header_classes}


def measure_constants(doc: str, tree, header_classes: str) -> dict:
    css = css_block(doc)
    stage_btn = tree.xpath('//button[@id="stageSelectBtn"]')[0]
    stage_classes = stage_btn.get("class") or ""
    label = tree.xpath('//button[@id="stageSelectBtn"]//span[1]')[0]

    c = {
        "header_pad": tw_length(header_classes, "px"),
        "header_gap": tw_length(header_classes, "gap"),
        "stage_pad": tw_length(stage_classes, "px"),
        "stage_label": float(re.search(r"(\d+(?:\.\d+)?)px", label.get("class")).group(1)),
        "stage_fs": css_clamp_px(css_rule(css, "#hudStage"), "font-size"),
        "stage_tracking": float(re.search(r"([\d.]+)em",
                                          css_value(css_rule(css, "#hudStage"), "letter-spacing")).group(1)),
        "score_fs": css_clamp_px(css_rule(css, "#hudScore"), "font-size"),
        "best_fs": css_clamp_px(css_rule(css, "#hudBest"), "font-size"),
        "key_fs": css_px(css_rule(css, "#hudStats .hud-key"), "font-size"),
        "key_tracking": float(re.search(r"([\d.]+)em",
                                        css_value(css_rule(css, "#hudStats .hud-key"), "letter-spacing")).group(1)),
        "row_gap": css_px(css_rule(css, "#hudStats .hud-row"), "gap"),
        "ctrl_gap": css_px(css_rule(css, "#hudControls"), "gap"),
        "lives_w": css_px(css_rule(css, "#hudLives"), "width"),
        "lives_pad": css_px(css_rule(css, "#hudLives"), "padding".replace("padding", "padding-left")) if False else 5.0,
        "lives_gap": css_px(css_rule(css, "#hudLives"), "gap"),
        "btn_w": css_px(css_rule(css, ".hud-icon-btn"), "width"),
        "icon_w": css_px(css_rule(css, "#hudLives .lives-icon"), "width"),
        "count_fs": css_px(css_rule(css, "#hudLives .lives-count"), "font-size"),
        "count_tracking": float(re.search(r"([\d.]+)em",
                                          css_value(css_rule(css, "#hudLives .lives-count"), "letter-spacing")).group(1)),
    }
    # `padding: 0 5px` -> horizontal padding per side
    lives_body = css_rule(css, "#hudLives")
    pad = css_value(lives_body, "padding").split()
    if len(pad) != 2:
        die(f"#hudLives padding is not 'vertical horizontal': {pad!r}")
    c["lives_pad"] = float(re.fullmatch(r"(\d+(?:\.\d+)?)px", pad[1]).group(1))
    c["lives_border"] = css_px(lives_body, "border-width") if "border-width" in lives_body else 1.0
    return c


def compute(measurer: Measurer, c: dict, viewport: float, sample: dict) -> dict:
    """Border-box widths of every HUD part at one viewport width."""
    stage_fs = clamp_at(c["stage_fs"], viewport)
    score_fs = clamp_at(c["score_fs"], viewport)
    best_fs = clamp_at(c["best_fs"], viewport)

    # Orbitron is widest at 900, so measure every number at 900 (upper bound).
    stage_text = max(
        measurer.width(sample["stage"], stage_fs, 900, c["stage_tracking"]),
        measurer.width("STAGE", c["stage_label"], 900, 0.1),
    )
    stage_btn = 2 + 2 * c["stage_pad"] + stage_text

    score_row = (measurer.width("SCORE", c["key_fs"], 900, c["key_tracking"])
                 + c["row_gap"]
                 + measurer.width(sample["score"], score_fs, 900))
    best_row = (measurer.width("BEST", c["key_fs"], 900, c["key_tracking"])
                + c["row_gap"]
                + measurer.width(sample["best"], best_fs, 900))
    stats_req = max(score_row, best_row)

    lives_req = (2 * c["lives_border"] + 2 * c["lives_pad"] + c["icon_w"] + c["lives_gap"]
                 + measurer.width(sample["lives"], c["count_fs"], 900, c["count_tracking"]))
    lives_w = max(c["lives_w"], lives_req)
    right = lives_w + 3 * c["ctrl_gap"] + 3 * c["btn_w"]

    total = (2 * c["header_pad"] + stage_btn + 2 * c["header_gap"] + stats_req + right)
    avail = viewport - (2 * c["header_pad"] + stage_btn + 2 * c["header_gap"] + right)
    return {
        "viewport": viewport, "stage_fs": stage_fs, "score_fs": score_fs, "best_fs": best_fs,
        "stage_btn": stage_btn, "stats_req": stats_req, "score_row": score_row,
        "best_row": best_row, "lives_w": lives_w, "right": right,
        "total": total, "avail": avail, "slack": viewport - total,
        "pause_right_edge": total - 0,
    }


def check_widths(measurer: Measurer, c: dict) -> None:
    print("[2] Worst-case width arithmetic (border-box px, real Orbitron metrics)")
    print(f"    constants: header px={c['header_pad']:g} gap={c['header_gap']:g} | "
          f"stage pad={c['stage_pad']:g} | row gap={c['row_gap']:g} | "
          f"lives {c['lives_w']:g}px (icon {c['icon_w']:g} + gap {c['lives_gap']:g})")
    print(f"    controls: 3 buttons x {c['btn_w']:g}px, gap {c['ctrl_gap']:g}px")

    for vp in VIEWPORTS:
        r = compute(measurer, c, vp, WORST)
        flag = "OK " if r["slack"] >= 0 else "FAIL"
        print(f"  {flag}{vp}px: STAGE {r['stage_btn']:.1f} + stats {r['stats_req']:.1f} "
              f"+ controls {r['right']:.1f} + padding/gaps "
              f"{2 * c['header_pad'] + 2 * c['header_gap']:.1f} = {r['total']:.1f}px "
              f"(slack {r['slack']:+.1f}px)")
        print(f"        fonts: stage {r['stage_fs']:.2f}px, score {r['score_fs']:.2f}px, "
              f"best {r['best_fs']:.2f}px | rows SCORE {r['score_row']:.1f} / BEST {r['best_row']:.1f}")
        if r["slack"] < 0:
            die(f"HUD overflows at {vp}px by {-r['slack']:.1f}px")
        if r["avail"] < r["stats_req"]:
            die(f"stats column needs {r['stats_req']:.1f}px but only {r['avail']:.1f}px is available")

    print("    typical in-game reading:")
    for vp in VIEWPORTS:
        r = compute(measurer, c, vp, TYPICAL)
        print(f"  {vp}px: total {r['total']:.1f}px, slack {r['slack']:+.1f}px "
              f"(score '12,480' / best '209,779' / ❤️ ×3)")

    r = compute(measurer, c, EXTRA_VIEWPORT, WORST)
    print(f"    informational {EXTRA_VIEWPORT}px: slack {r['slack']:+.1f}px "
          f"(negative slack is absorbed by the truncating #hudBest, the buttons never move)")


def check_no_legacy_layout(doc: str, tree) -> None:
    print("[3] Legacy layout removed")
    header_html = lxml_html.tostring(tree.xpath('//header[@id="hudBar"]')[0], encoding="unicode")
    header_html = re.sub(r"\s+", " ", header_html)
    for gone, why in (
        ("justify-between", "left/right groups must be positioned by the flex-1 stats column"),
        ("flex items-center gap-2.5", "old left wrapper"),
        ("px-3 py-2", "old header padding"),
    ):
        if gone in header_html:
            die(f"legacy header markup still present ({why}): {gone!r}")
    css = css_block(doc)
    if "min-width: 58px" in css_rule(css, "#hudLives"):
        die("old oversized lives badge (min-width 58px) still present")
    score_body = css_rule(css, "#hudScore")
    if "text-sm" in (tree.xpath('//span[@id="hudScore"]')[0].get("class") or ""):
        die("hudScore still uses the fixed text-sm size")
    if "clamp(" not in css_value(score_body, "font-size"):
        die("hudScore no longer uses a clamped font-size")
    print("    old wrapper / 58px badge / px-3 header / fixed text-sm score are gone")


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_TARGET
    doc = target.read_text(encoding="utf-8")
    print(f"target: {target} ({len(doc):,} chars)\n")
    tree = lxml_html.fromstring(doc)

    cond = check_structure(doc, tree)
    measurer = Measurer(ASSETS / "fonts" / "orbitron-latin.woff2")
    c = measure_constants(doc, tree, cond["header_classes"])
    check_widths(measurer, c)
    check_no_legacy_layout(doc, tree)
    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
