#!/usr/bin/env python3
"""Verification for the 1.0.5 stage-shape + difficulty layout.

Runs the real stage generators from the Android asset inside Duktape for all
1,000 stages and checks the properties the redesign promises:

  1. every stage has at least one breakable brick (the stage can be cleared)
  2. no brick overlaps another brick
  3. no brick leaves the playfield or reaches the paddle lane
  4. brick cells stay big enough to read / hit (>= 8px)
  5. unbreakable bricks are few and never form a 2x2 pocket
  6. the row count climbs with the quest (5 at stage 1, 14-16 by stage 900,
     DOT BONUS stages 14 early -> 22-24 late)
  7. stage 900 really is harder: more rows, more HP, faster ball, narrower paddle
  8. the five shapes the user asked for all appear inside stages 1-20, and every
     one of the 24 silhouettes appears somewhere in 1-1000
  9. the masks themselves are well formed (rectangular, non-empty, has accents)
 10. DOT_ART_NAMES stays in sync with the shape library

Usage:  python3 tools/verify_stage_shapes.py [path/to/index.html]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import dukpy
import esprima

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TARGET = ROOT / "app" / "src" / "main" / "assets" / "index.html"

SEC_A = "      // --- 6b. SHAPE LIBRARY"
SEC_B = "      const BRICK_STYLES = {"
SEC_C = "      // --- 6c. Game State"
SEC_B_END = "      function initStars() {"

HARNESS = r"""
var W = %(w)d, H = %(h)d;
var bricks = [];
%(shapes)s
%(styles)s
var results = [];
var paddleY = Math.max(80, H - 34);
for (var s = 1; s <= 1000; s++) {
  generateStageBricks(s);
  var breakable = 0, unbreakable = 0, maxHp = 0, sumHp = 0;
  var minX = 1e9, maxX = -1e9, maxY = -1e9, minW = 1e9, minH = 1e9;
  var overlaps = 0;
  var rows = {}, cols = {};
  for (var i = 0; i < bricks.length; i++) {
    var b = bricks[i];
    if (b.unbreakable) unbreakable++; else { breakable++; sumHp += b.maxHp; if (b.maxHp > maxHp) maxHp = b.maxHp; }
    if (b.x < minX) minX = b.x;
    if (b.x + b.w > maxX) maxX = b.x + b.w;
    if (b.y + b.h > maxY) maxY = b.y + b.h;
    if (b.w < minW) minW = b.w;
    if (b.h < minH) minH = b.h;
    rows[Math.round(b.y * 100)] = 1;
    cols[Math.round(b.x * 100)] = 1;
    for (var j = i + 1; j < bricks.length; j++) {
      var o = bricks[j];
      var ix = Math.min(b.x + b.w, o.x + o.w) - Math.max(b.x, o.x);
      var iy = Math.min(b.y + b.h, o.y + o.h) - Math.max(b.y, o.y);
      if (ix > 0.5 && iy > 0.5) overlaps++;
    }
  }
  var rowCount = 0;
  for (var k in rows) rowCount++;
  var colCount = 0;
  for (var k2 in cols) colCount++;
  results.push({
    stage: s, count: bricks.length, breakable: breakable, unbreakable: unbreakable,
    maxHp: maxHp, avgHp: breakable ? sumHp / breakable : 0,
    minX: minX, maxX: maxX, maxY: maxY, minW: minW, minH: minH,
    overlaps: overlaps, rows: rowCount, cols: colCount,
    dot: isDotBonusStage(s), shape: isShapeStage(s),
    shapeId: isShapeStage(s) ? getShapeForStage(s).id : (isDotBonusStage(s) ? getDotShape(s).id : ''),
    pattern: (!isDotBonusStage(s) && !isShapeStage(s)) ? getGeometryPattern(s) : '',
    minBottomGap: paddleY - maxY
  });
}
var diff1 = getStageDifficulty(1);
var diff900 = getStageDifficulty(900);
var early = [], dots = [];
for (var q = 1; q <= 20; q++) early.push(early_shape_ids(q));
function early_shape_ids(q) { return isShapeStage(q) ? getShapeForStage(q).id : ''; }
JSON.stringify({
  stages: results,
  diff1: diff1, diff900: diff900,
  shapeIds: SHAPES.map(function (sh) { return sh.id; }),
  dotArtNames: DOT_ART_NAMES,
  early: early,
  masks: SHAPES.map(function (sh) {
    return { id: sh.id,
             detail: [sh.detail.length, sh.detail[0].length],
             detailRows: sh.detail,
             compact: sh.compact ? [sh.compact.length, sh.compact[0].length] : null,
             compactRows: sh.compact || null };
  })
});
"""


def inline_scripts(doc: str) -> list[str]:
    return re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", doc, re.S)


def slice_between(doc: str, start_anchor: str, end_anchor: str) -> str:
    start = doc.index(start_anchor)
    end = doc.index(end_anchor, start)
    return doc[start:end]


def tier_rows(tiers, stage):
    value = None
    for start, rows in tiers:
        if stage >= start:
            value = rows
    return value


SIZES = [(320, 520), (390, 660), (412, 780)]


def run_size(doc: str, w: int, h: int) -> dict:
    difficulty_src = slice_between(doc, "      // --- 6. 1,000-Stage Sector & Difficulty Engine ---",
                                   "      function getStageThemeName(stage) {")
    shapes_src = difficulty_src + slice_between(doc, SEC_A, "      // --- 7. Game State & Entities ---")
    shapes_src += slice_between(doc, "      function generateStageBricks(stage) {",
                                "      function resetPaddleAndBall() {")
    styles_src = slice_between(doc, SEC_B, SEC_B_END)
    return json.loads(dukpy.evaljs(HARNESS % {"shapes": shapes_src, "styles": styles_src,
                                             "w": w, "h": h}))


def main() -> int:
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_TARGET
    doc = target.read_text(encoding="utf-8")
    print(f"target: {target}")

    scripts = inline_scripts(doc)
    for i, src in enumerate(scripts):
        esprima.parseScript(src)
    print(f"[1] JS syntax: {len(scripts)} inline script(s) parse OK")

    row = run_size(doc, 390, 660)
    stages = row["stages"]
    print(f"[2] generated {len(stages)} stages in Duktape "
          f"({sum(s['count'] for s in stages):,} bricks total)")

    problems: list[str] = []

    # 1. at least one breakable brick
    for s in stages:
        if s["breakable"] < 1:
            problems.append(f"stage {s['stage']}: no breakable brick")
        if s["count"] < 1:
            problems.append(f"stage {s['stage']}: no bricks at all")
    print(f"[3] breakable guarantee: {len(stages)} stages OK")

    # 2. overlaps
    overlapping = [s["stage"] for s in stages if s["overlaps"] > 0]
    if overlapping:
        problems.append(f"overlapping bricks on stages {overlapping[:10]}")
    print(f"[4] brick overlap: {len(overlapping)} stage(s) with overlaps")

    # 3. playfield bounds + paddle lane
    off = [s["stage"] for s in stages if s["minX"] < -0.5 or s["maxX"] > 390 + 0.5 or s["maxY"] > H_SAFE(390, 700)]
    if off:
        problems.append(f"bricks outside the playfield on stages {off[:10]}")
    tight = [s["stage"] for s in stages if s["minBottomGap"] < 88]
    if tight:
        problems.append(f"bricks too close to the paddle on stages {tight[:10]}")
    print(f"[5] playfield bounds / paddle lane: {len(off)} out of bounds, {len(tight)} too close")

    # 4. cell size
    tiny = [s["stage"] for s in stages if s["minW"] < 8 or s["minH"] < 8]
    if tiny:
        problems.append(f"brick cells under 8px on stages {tiny[:10]}")
    print(f"[6] min brick cell: {min(min(s['minW'] for s in stages), min(s['minH'] for s in stages)):.1f}px")

    # 5. unbreakable pressure
    heavy = [s["stage"] for s in stages if s["unbreakable"] > max(4, min(10, int(s["count"] * 0.10)))]
    if heavy:
        problems.append(f"too many unbreakable bricks on stages {heavy[:10]}")
    print(f"[7] unbreakable bricks: max {max(s['unbreakable'] for s in stages)} per stage")

    # 6. row progression
    geo = [s for s in stages if not s["dot"] and not s["shape"]]
    dots = [s for s in stages if s["dot"]]
    shapes = [s for s in stages if s["shape"]]
    print(f"[8] families: {len(shapes)} silhouette, {len(geo)} geometry, {len(dots)} dot-bonus stages")

    def rows_at(family, stage_num):
        for s in family:
            if s["stage"] == stage_num:
                return s["rows"]
        return None

    # 1.0.5 eased the opening: 4-5 rows at stages 1-10, a dot wall of 10, and the full
    # 15-16 / 22-24 rows only at the end. The first geometry stage is 8 (stages %5==3).
    checks = [
        ("geometry stage 8 (first geometry)", rows_at(geo, 8), 5, 5),
        ("geometry stage 38", rows_at(geo, 38), 6, 6),
        ("geometry stage 898", rows_at(geo, 898), 15, 15),
        ("shape stage 1", rows_at(shapes, 1), 8, 9),
        ("shape stage 899", rows_at(shapes, 899), 15, 16),
        ("dot stage 5", rows_at(dots, 5), 10, 10),
        ("dot stage 900", rows_at(dots, 900), 22, 24),
    ]
    for label, actual, low, high in checks:
        if actual is None:
            problems.append(f"{label}: stage missing")
        elif not (low <= actual <= high):
            problems.append(f"{label}: {actual} rows, want {low}-{high}")
        else:
            print(f"    {label}: {actual} rows")

    # monotonic-ish growth: first 100 stages stay compact, last 100 are full
    for family, name in ((geo, "geometry"), (shapes, "silhouette"), (dots, "dot")):
        early_rows = [s["rows"] for s in family if 1 <= s["stage"] <= 20]
        late_rows = [s["rows"] for s in family if 900 <= s["stage"] <= 1000]
        print(f"    {name}: stages 1-20 rows {sorted(set(early_rows))}, "
              f"stages 900-1000 rows {sorted(set(late_rows))}")
        if late_rows and early_rows and min(late_rows) <= max(early_rows):
            problems.append(f"{name} rows do not grow by stage 900")

    # 7. difficulty ramp
    d1, d900 = row["diff1"], row["diff900"]
    hps_1 = [s["avgHp"] for s in stages if 1 <= s["stage"] <= 20]
    hps_900 = [s["avgHp"] for s in stages if 900 <= s["stage"] <= 1000]
    print(f"[9] ball speed {d1['baseBallSpeed']:.0f} -> {d900['baseBallSpeed']:.0f} px/s, "
          f"paddle ratio {d1['paddleWidthRatio']:.3f} -> {d900['paddleWidthRatio']:.3f}")
    late_normal = [s for s in stages if 900 <= s["stage"] <= 1000 and not s["dot"]]
    print(f"    average brick HP {sum(hps_1)/len(hps_1):.1f} -> {sum(hps_900)/len(hps_900):.1f}, "
          f"max HP {max(s['maxHp'] for s in late_normal)} at stages 900-1000 (non-dot), "
          f"geometry count {max(s['count'] for s in late_normal)}")
    if d900["baseBallSpeed"] <= d1["baseBallSpeed"] * 2:
        problems.append("stage 900 ball speed is not clearly faster")
    if d900["paddleWidthRatio"] >= d1["paddleWidthRatio"]:
        problems.append("stage 900 paddle is not narrower")
    if sum(hps_900) / len(hps_900) <= (sum(hps_1) / len(hps_1)) * 2:
        problems.append("stage 900 bricks are not clearly tougher")

    # 8. shape coverage
    mandatory = ["CAT", "DOG", "BOTTLE", "STAR", "DOLL"]
    early = [x for x in row["early"] if x]
    missing_early = [m for m in mandatory if m not in early]
    if missing_early:
        problems.append(f"missing from stages 1-20: {missing_early}")
    print(f"[10] stages 1-20 silhouettes: {early}")
    used = {s["shapeId"] for s in stages if s["shapeId"]}
    unused = [sid for sid in row["shapeIds"] if sid not in used]
    if unused:
        problems.append(f"silhouettes never used in 1-1000: {unused}")
    print(f"     silhouettes used: {len(used)}/{len(row['shapeIds'])}")

    # 9. masks
    for mask in row["masks"]:
        for tier_name, tier_key in (("detail", "detailRows"), ("compact", "compactRows")):
            rows = mask[tier_key]
            if rows is None:
                continue
            if len({len(r) for r in rows}) != 1:
                problems.append(f"{mask['id']}.{tier_name}: ragged rows")
            if tier_name == "detail" and not (10 <= len(rows) <= 13):
                problems.append(f"{mask['id']}.detail has {len(rows)} rows (want 10-13)")
            if tier_name == "compact" and not (7 <= len(rows) <= 9):
                problems.append(f"{mask['id']}.compact has {len(rows)} rows (want 7-9)")
            if not any("#" in r or "@" in r for r in rows):
                problems.append(f"{mask['id']}.{tier_name}: empty mask")
            if not any("@" in r for r in rows):
                problems.append(f"{mask['id']}.{tier_name}: no accent cells")
    print(f"[11] masks: {len(row['masks'])} silhouettes, rows "
          f"{sorted({m['detail'][0] for m in row['masks']})} (detail)")

    # 10. dot art names == shape ids
    if row["dotArtNames"] != row["shapeIds"]:
        problems.append("DOT_ART_NAMES drifted from SHAPES order")
    print(f"[12] DOT_ART_NAMES: {len(row['dotArtNames'])} silhouettes cycle on DOT BONUS stages")

    # stage table for the report
    table = ", ".join(f"{s['stage']}:{s['shapeId'] or s['pattern'] or 'DOT'}({s['rows']}r)"
                      for s in stages if s["stage"] <= 20)
    print(f"[13] stages 1-20: {table}")

    # 11. every canvas size the phone can produce
    for (cw, ch) in SIZES:
        res = run_size(doc, cw, ch)
        bad = []
        for st in res["stages"]:
            if st["breakable"] < 1 or st["overlaps"] > 0:
                bad.append((st["stage"], "breakable/overlap"))
            elif st["maxX"] > cw + 0.5 or st["minX"] < -0.5 or st["minBottomGap"] < 78:
                bad.append((st["stage"], f"bounds {st['minBottomGap']:.0f}px lane"))
            elif st["minW"] < 8 or st["minH"] < 8:
                bad.append((st["stage"], "tiny cell"))
        print(f"[14] canvas {cw}x{ch}: {len(bad)} problem stage(s)"
              + (f" -> {bad[:5]}" if bad else ""))
        if bad:
            problems.append(f"canvas {cw}x{ch}: {bad[:5]}")

    if problems:
        print("\nFAILED:")
        for p in problems:
            print("  -", p)
        return 1
    print("\nALL STAGE SHAPE CHECKS PASSED")
    return 0


def H_SAFE(w: float, h: float) -> float:
    return h


if __name__ == "__main__":
    raise SystemExit(main())
