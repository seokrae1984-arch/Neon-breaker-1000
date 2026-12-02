#!/usr/bin/env python3
"""Verification for the brick-collision fix (sub-stepping + push-out reflection).

Runs three independent checks on the generated Android asset:
  1. JS syntax: parse every inline <script> with esprima (ES parser).
  2. Structure: the ball loop sub-steps (chunk <= r/2, bounded), the brick branch
     pushes the ball out and pins the velocity sign with Math.abs, and the
     piercing path is unchanged.
  3. Behaviour: take the real ball-update block out of the asset verbatim, run it
     inside the Duktape engine with a stubbed game world on a DOT BONUS stage
     (16-18 x 16-20 tiles, 1.6px seams, r = 6.84, 325-700 px/s), and measure how
     deep the ball ever sits inside a brick and how often its centre ends up
     inside one (the "power-ball pass-through" signature).

Usage:  python3 tools/verify_ball_brick_collision.py [path/to/index.html]
        python3 tools/verify_ball_brick_collision.py --compare path/to/old/index.html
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

BALL_LOOP_ANCHOR = "        for (let i = balls.length - 1; i >= 0; i--) {\n          const b = balls[i];"
BLOCK_ANCHOR = "        const diff = getStageDifficulty(currentStage);\n\n        if (paddle.longTimer > 0) {"


def inline_scripts(doc: str) -> list[str]:
    return re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", doc, re.S)


def check_syntax(scripts: list[str]) -> None:
    print("[1] JS syntax")
    for i, src in enumerate(scripts):
        esprima.parseScript(src)
        print(f"    inline script #{i + 1}: OK ({len(src):,} chars)")


def _skip_string(src: str, i: int) -> int:
    """Return the index just past the string literal starting at src[i]."""
    quote = src[i]
    i += 1
    while i < len(src):
        ch = src[i]
        if ch == "\\":
            i += 2
            continue
        if ch == quote:
            return i + 1
        i += 1
    raise ValueError("unterminated string")


def extract_ball_block(doc: str) -> str:
    """Return the ball update block (from the per-frame diff lookup to the end
    of the `for (let i = balls.length - 1; ...)` loop) exactly as written."""
    start = doc.index(BLOCK_ANCHOR)
    loop = doc.index(BALL_LOOP_ANCHOR, start)
    i = doc.index("{", loop)
    depth = 0
    while i < len(doc):
        ch = doc[i]
        if ch in "'\"`":
            i = _skip_string(doc, i)
            continue
        if ch == "/" and i + 1 < len(doc) and doc[i + 1] == "/":
            i = doc.index("\n", i)
            continue
        if ch == "/" and i + 1 < len(doc) and doc[i + 1] == "*":
            i = doc.index("*/", i) + 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return doc[start : i + 1]
        i += 1
    raise ValueError("unbalanced braces")


def check_structure(block: str) -> None:
    print("[2] collision structure")
    compact = re.sub(r"\s+", " ", block)
    assert "Math.ceil(frameDist / Math.max(0.5, b.r * 0.5))" in compact, "missing r/2 sub-step chunk"
    assert re.search(r"for \(let step = 0; step < subSteps; step\+\+\)", compact), "missing sub-step loop"
    assert "Math.min(12," in compact, "sub-step count should stay bounded"
    assert "b.x = br.x - b.r - 0.5;" in compact and "b.vx = -Math.abs(b.vx);" in compact, "missing left push-out"
    assert "b.x = br.x + br.w + b.r + 0.5;" in compact and "b.vx = Math.abs(b.vx);" in compact, "missing right push-out"
    assert "b.y = br.y - b.r - 0.5;" in compact and "b.vy = -Math.abs(b.vy);" in compact, "missing top push-out"
    assert "b.y = br.y + br.h + b.r + 0.5;" in compact and "b.vy = Math.abs(b.vy);" in compact, "missing bottom push-out"
    assert "b.vx = -b.vx" not in compact and "b.vy = -b.vy" not in compact, "old free-flip still present"
    assert "const isPiercing = powerTimer > 0 && !br.unbreakable;" in compact, "piercing path changed"
    print("    r/2 sub-steps, push-out on all four axes, sign pinned with Math.abs: OK")


HARNESS = r"""
var W = 360, H = 640;
var paddle = { x: 140, y: 606, width: 80, height: 12, speed: 620, baseWidth: 80, longTimer: 0, targetX: null };
var keys = { left: false, right: false };
var stageElapsedSec = 0, speedIndicator = null;
var powerTimer = 0, slowTimer = 0, shakeTime = 0, shieldFlashTimer = 0, meteorFlashTimer = 0;
var combo = 0, lives = 3, score = 0, gameState = 'PLAYING';
var GAME_STATE = { MENU: 'MENU', PLAYING: 'PLAYING', PAUSED: 'PAUSED', STAGE_CLEAR: 'STAGE_CLEAR', GAME_OVER: 'GAME_OVER' };
var currentStage = 3;
var shieldActive = false;
var balls = [], bricks = [], capsules = [], particles = [], shockwaves = [], floatingTexts = [];
var DOT_ACCENTS = [], DOT_BANDS = [];
for (var di = 0; di < 8; di++) { DOT_ACCENTS.push({ glow: '#fff' }); DOT_BANDS.push({ glow: '#fff' }); }
var SFX = { wallHit: 0, paddleHit: 0, brickDamage: 0, brickBreak: 0 };
var sfx = {
  wallHit: function () { SFX.wallHit++; },
  paddleHit: function () { SFX.paddleHit++; },
  shieldBounce: function () {},
  brickDamage: function () { SFX.brickDamage++; },
  brickBreak: function () { SFX.brickBreak++; },
  gameOver: function () {},
  playerDeath: function () {}
};
function spawnParticles() {} function spawnShockwave() {} function spawnCapsule() {} function addFloatingText() {}
function addScore(v) { score += v; } function updateHUD() {} function triggerShake() {} function persistBoosters() {}
function showOverlay() {} function applyItemEffect() {} function getBrickStyle() { return { glow: '#fff' }; }
function shieldLineY() { return H - 44; }
function isDotBonusStage() { return true; }
function getStageDifficulty(stage) {
  return { baseBallSpeed: 320, accelPerSec: 30, maxSpeedMult: 1.9, paddleWidthRatio: 0.22, dropChance: 0.2 };
}

function stepBalls(dt) {
__BLOCK__
}

function makeDotWall() {
  bricks = [];
  var padX = 8, topOffset = 40, gap = 1.6;
  var cols = Math.max(16, Math.min(18, Math.round((W - padX * 2) / 22)));
  var tileW = (W - padX * 2 - gap * (cols - 1)) / cols;
  var availH = Math.max(300, H - 132);
  var rows = Math.max(16, Math.min(20, Math.floor((availH + gap) / (tileW + gap))));
  var tile = Math.max(12, Math.min(tileW, (availH - gap * (rows - 1)) / rows));
  for (var r = 0; r < rows; r++) {
    for (var c = 0; c < cols; c++) {
      bricks.push({ x: padX + c * (tile + gap), y: topOffset + r * (tile + gap), w: tile, h: tile,
                    hp: 1, maxHp: 1, unbreakable: false, dot: true, accent: false, band: 0, tint: 0 });
    }
  }
  return { cols: cols, rows: rows, tile: tile, gap: gap, top: topOffset,
           bottom: topOffset + rows * (tile + gap) - gap };
}

function deepest() {
  var worst = 0, centerInside = 0;
  for (var k = 0; k < balls.length; k++) {
    var b = balls[k];
    for (var j = 0; j < bricks.length; j++) {
      var br = bricks[j];
      var cx = Math.max(br.x, Math.min(b.x, br.x + br.w));
      var cy = Math.max(br.y, Math.min(b.y, br.y + br.h));
      var dx = b.x - cx, dy = b.y - cy;
      var pen = b.r - Math.sqrt(dx * dx + dy * dy);
      if (pen > worst) worst = pen;
      if (b.x > br.x && b.x < br.x + br.w && b.y > br.y && b.y < br.y + br.h) centerInside++;
    }
  }
  return { worst: worst, centerInside: centerInside };
}

function newBall(speed, angle) {
  return { x: W / 2, y: H - 120, r: 6.84,
           vx: Math.sin(angle) * speed, vy: -Math.cos(angle) * speed,
           stuck: false, trail: [] };
}

function runScenario(speed, angle, dt, frames) {
  var wall = makeDotWall();
  var startBricks = bricks.length;
  balls = [newBall(speed, angle)];
  var res = { frames: frames, dt: dt, speed: speed, angle: angle,
              worstPen: 0, centerInsideFrames: 0, centerInsideTotal: 0,
              bricksStart: startBricks, bricksLeft: bricks.length, respawns: 0,
              wall: wall, maxSubSteps: 0 };
  for (var f = 0; f < frames; f++) {
    if (balls.length === 0) {
      res.respawns++;
      balls = [newBall(speed, (f % 7) * 0.12 - 0.36)];
    }
    stageElapsedSec += dt;
    stepBalls(dt);
    var m = deepest();
    if (m.worst > res.worstPen) res.worstPen = m.worst;
    if (m.centerInside > 0) { res.centerInsideFrames++; res.centerInsideTotal += m.centerInside; }
    for (var k = 0; k < balls.length; k++) {
      var b = balls[k];
      var d = Math.sqrt(b.vx * b.vx + b.vy * b.vy) * dt;
      var steps = Math.max(1, Math.min(12, Math.ceil(d / Math.max(0.5, b.r * 0.5))));
      if (steps > res.maxSubSteps) res.maxSubSteps = steps;
    }
    res.bricksLeft = bricks.length;
  }
  res.destroyed = startBricks - bricks.length;
  return res;
}

function runPierceTest() {
  // A power ball must keep tunneling: velocity sign unchanged, brick destroyed.
  bricks = [{ x: 100, y: 300, w: 60, h: 20, hp: 5, maxHp: 5, unbreakable: false, dot: false }];
  balls = [{ x: 130, y: 340, r: 6.84, vx: 0, vy: -520, stuck: false, trail: [] }];
  powerTimer = 5;
  for (var f = 0; f < 6; f++) stepBalls(1 / 60);
  var res = { vy: balls.length ? balls[0].vy : 0, bricksLeft: bricks.length };
  powerTimer = 0;
  return res;
}

function runSingleRowBounce() {
  // A plain ball under one row of dots must come back down, not climb through.
  bricks = [];
  for (var c = 0; c < 18; c++) {
    bricks.push({ x: 8 + c * 19.2, y: 300, w: 17.6, h: 17.6, hp: 1, maxHp: 1, unbreakable: false, dot: true });
  }
  balls = [{ x: 100, y: 400, r: 6.84, vx: 0, vy: -520, stuck: false, trail: [] }];
  var frames = 0, flip = -1;
  while (frames < 60) {
    stepBalls(1 / 60);
    frames++;
    if (balls.length && balls[0].vy > 0) { flip = frames; break; }
  }
  return { flipFrame: flip, bricksLeft: bricks.length,
           y: balls.length ? balls[0].y : -1, vy: balls.length ? balls[0].vy : 0 };
}

function runAll() {
  return {
    dot60: runScenario(520, 0.22, 1 / 60, 900),
    dotLowFps: runScenario(700, 0.3, 0.05, 600),
    dotSlow: runScenario(320, 0.1, 1 / 60, 900),
    pierce: runPierceTest(),
    singleRow: runSingleRowBounce()
  };
}
"""


def run_harness(block: str) -> dict:
    src = HARNESS.replace("__BLOCK__", block) + "\nJSON.stringify(runAll());"
    out = dukpy.JSInterpreter().evaljs(src)
    return json.loads(out)


def check_behaviour(results: dict, label: str) -> None:
    print(f"[3] behaviour ({label})")
    ok = True
    for name in ("dot60", "dotLowFps", "dotSlow"):
        r = results[name]
        wall = r["wall"]
        print(
            f"    {name:10s} {r['speed']:>3}px/s dt={r['dt']:.3f} "
            f"wall {wall['cols']}x{wall['rows']} tile={wall['tile']:.1f} "
            f"| destroyed {r['destroyed']}/{r['bricksStart']} "
            f"| max sub-steps {r['maxSubSteps']} "
            f"| deepest overlap {r['worstPen']:.2f}px "
            f"| centre-inside {r['centerInsideFrames']} frames"
        )
        if r["centerInsideFrames"] > 0:
            ok = False
        if r["worstPen"] > 3.4:  # never deeper than half a ball radius (r = 6.84)
            ok = False
        if r["destroyed"] == 0:
            ok = False
    p = results["pierce"]
    print(f"    pierce    vy={p['vy']:.0f} (want < 0), bricks left {p['bricksLeft']} (want 0)")
    if not (p["vy"] < 0 and p["bricksLeft"] == 0):
        ok = False
    s = results["singleRow"]
    print(f"    singleRow bounce at frame {s['flipFrame']} (want 1-20), vy {s['vy']:.0f} (want > 0)")
    if not (s["flipFrame"] >= 1 and s["vy"] > 0):
        ok = False
    if not ok:
        raise AssertionError(f"behaviour check failed ({label})")
    print("    no pass-through, piercing kept, plain ball bounces: OK")


def main(argv: list[str]) -> int:
    target = DEFAULT_TARGET
    compare = None
    if "--compare" in argv:
        compare = Path(argv[argv.index("--compare") + 1])
    rest = [a for a in argv if not a.startswith("--") and a != str(compare)]
    if rest:
        target = Path(rest[0])

    doc = target.read_text(encoding="utf-8")
    check_syntax(inline_scripts(doc))
    block = extract_ball_block(doc)
    check_structure(block)
    check_behaviour(run_harness(block), target.name)

    if compare is not None:
        old_doc = compare.read_text(encoding="utf-8")
        old_block = extract_ball_block(old_doc)
        print(f"[old] {compare}")
        check_behaviour(run_harness(old_block), f"{compare.name} (before the fix)")

    print("\nALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
