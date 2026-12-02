#!/usr/bin/env python3
"""Verification for the heat optimisation shipped in 1.0.3 (versionCode 4).

The phone got hot because every frame ran dozens of Gaussian-blur shadow draws and
because a 120Hz panel asked for (and got) 120 full-canvas redraws per second, even
while the menu or the pause card was on screen.

Five independent checks on the generated Android asset:

  1. JS syntax - every inline <script> parses with esprima.
  2. Blur budget - no ctx.shadowBlur / ctx.shadowColor is written anywhere any more.
  3. Structure   - the 60fps guard, the 250ms idle redraw, the state-change redraw,
     the document.hidden bail-out, the 1.5 dpr cap and the particle/shockwave caps.
  4. Behaviour   - the real gameLoop() is driven inside Duktape with a 120Hz timestamp
     series (performance.now() style) for PLAYING, MENU/PAUSED and a hidden page, and
     the update/render calls are counted per simulated second.
  5. Behaviour   - the real spawnParticles()/spawnShockwave() are executed with the
     27-ball worst case and the pools must stay at or under their caps.

Usage:  python3 tools/verify_render_perf.py [path/to/index.html]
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

LOOP_ANCHOR = "      // --- 13. Main Loop"
LOOP_END = "      function initGame() {"
CAPS_ANCHOR = "      // Heat guards:"
CAPS_END = "      function addFloatingText("
RENDER_DEPS_ANCHOR = "      // --- 10. Canvas Renderer ---"
RENDER_ANCHOR = "      function render() {"
RENDER_END = "      // --- 11. Overlay"
STYLE_ANCHOR = "      function getBrickStyle(hp) {"
STYLE_END = "      function hashCoord("
SHIELD_ANCHOR = "      function shieldLineY() {"
SHIELD_END = "      // Wipes every breakable brick"
DOT_ANCHOR = "      const DOT_ACCENTS = ["
DOT_END = "      function isDotBonusStage("
BRICK_STYLES_ANCHOR = "      const BRICK_STYLES = {"
BRICK_STYLES_END = "      function getBrickStyle(hp) {"

MAX_PARTICLES = 80
MAX_SHOCKWAVES = 12


def inline_scripts(doc: str) -> list[str]:
    return re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", doc, re.S)


def slice_between(doc: str, start_anchor: str, end_anchor: str) -> str:
    start = doc.index(start_anchor)
    end = doc.index(end_anchor, start)
    return doc[start:end]


def check_syntax(scripts: list[str]) -> None:
    print("[1] JS syntax")
    for i, src in enumerate(scripts):
        esprima.parseScript(src)
        print(f"    inline script #{i + 1}: OK ({len(src):,} chars)")


def check_no_blur(doc: str, scripts: list[str]) -> None:
    print("[2] Gaussian blur budget")
    hits = [m for m in ("ctx.shadowBlur", "ctx.shadowColor") if m in doc]
    assert not hits, f"blur work still present: {hits}"
    total = sum(src.count("shadowBlur") + src.count("shadowColor") for src in scripts)
    print(f"    ctx.shadowBlur / ctx.shadowColor writes: {total} (want 0)")
    print("    neon look is now drawn with translucent strokes / halo fills")


def check_structure(doc: str) -> None:
    print("[3] Loop structure")
    loop = slice_between(doc, LOOP_ANCHOR, LOOP_END)
    caps = slice_between(doc, CAPS_ANCHOR, CAPS_END)

    assert "const FRAME_INTERVAL_MS = 1000 / 60;" in loop, "60fps interval missing"
    assert "timestamp - lastTimestamp < FRAME_INTERVAL_MS - 1" in loop, "frame throttle missing"
    assert "const IDLE_REDRAW_MS = 250;" in loop, "idle redraw interval missing"
    assert "if (document.hidden) return;" in loop, "hidden-page bail-out missing"
    assert "if (gameState !== lastSceneState)" in loop, "state-change redraw missing"
    assert "!live && !sceneDirty && timestamp - lastRenderTimestamp < IDLE_REDRAW_MS" in loop, \
        "idle render gate missing"
    print("    60fps ceiling + 250ms idle redraw + state-change redraw + hidden bail-out: OK")

    dpr = re.findall(r"dpr = Math\.min\(window\.devicePixelRatio \|\| 1, ([\d.]+)\);", doc)
    assert dpr, "dpr cap not found"
    assert float(dpr[0]) <= 1.5, f"dpr cap too high: {dpr[0]}"
    print(f"    dpr cap: {dpr[0]}x")

    assert f"const MAX_PARTICLES = {MAX_PARTICLES};" in caps, "particle cap missing"
    assert f"const MAX_SHOCKWAVES = {MAX_SHOCKWAVES};" in caps, "shockwave cap missing"
    assert "particles.splice(0, particles.length + count - MAX_PARTICLES)" in caps, \
        "particle trim missing"
    assert "while (shockwaves.length >= MAX_SHOCKWAVES) shockwaves.shift();" in caps, \
        "shockwave trim missing"
    print(f"    pools: particles <= {MAX_PARTICLES}, shockwaves <= {MAX_SHOCKWAVES}")


LOOP_HARNESS = """
var __renders = 0, __updates = 0, __bgmTicks = 0, __nextCb = null;
function requestAnimationFrame(cb) { __nextCb = cb; }
var document = { hidden: false };
var GAME_STATE = { MENU: 'MENU', PLAYING: 'PLAYING', PAUSED: 'PAUSED',
                   STAGE_CLEAR: 'STAGE_CLEAR', GAME_OVER: 'GAME_OVER' };
var gameState = GAME_STATE.PLAYING;
var bgm = { tick: function () { __bgmTicks++; } };
function update(dt) { __updates++; }
function render() { __renders++; }
%s
__nextCb = gameLoop;
var __clock = 1500.25;  // a realistic performance.now() origin, never 0 and never backwards
function drive(seconds, hz) {
  var frames = Math.round(seconds * hz);
  for (var i = 0; i <= frames; i++) {
    var cb = __nextCb;
    __nextCb = null;
    if (!cb) break;
    cb(__clock);
    __clock += 1000 / hz;
  }
}
function measure(state, hidden, seconds, hz) {
  gameState = state;
  document.hidden = hidden;
  __renders = 0;
  __updates = 0;
  __bgmTicks = 0;
  drive(seconds, hz);
  return { renders: __renders, updates: __updates, bgmTicks: __bgmTicks };
}
var out = [];
out.push({ tag: 'PLAYING 120Hz', value: measure(GAME_STATE.PLAYING, false, 3, 120) });
out.push({ tag: 'PAUSED  120Hz', value: measure(GAME_STATE.PAUSED, false, 3, 120) });
out.push({ tag: 'MENU    120Hz', value: measure(GAME_STATE.MENU, false, 3, 120) });
out.push({ tag: 'PLAYING 60Hz', value: measure(GAME_STATE.PLAYING, false, 3, 60) });
out.push({ tag: 'hidden  120Hz', value: measure(GAME_STATE.PLAYING, true, 3, 120) });
JSON.stringify(out);
"""


def check_loop_behaviour(doc: str) -> None:
    print("[4] Main loop under a 120Hz panel (Duktape)")
    loop = slice_between(doc, LOOP_ANCHOR, LOOP_END)
    rows = json.loads(dukpy.evaljs(LOOP_HARNESS % loop))
    seen = {r["tag"]: r["value"] for r in rows}

    playing = seen["PLAYING 120Hz"]
    print(f"    PLAYING 120Hz 3s: {playing['renders']} renders ({playing['renders'] / 3:.1f}/s), "
          f"{playing['updates']} updates")
    assert 165 <= playing["renders"] <= 186, f"120Hz panel should get ~60fps, got {playing['renders']}/3s"
    assert playing["updates"] == playing["renders"], "update should run exactly when the frame runs"

    playing60 = seen["PLAYING 60Hz"]
    print(f"    PLAYING  60Hz 3s: {playing60['renders']} renders ({playing60['renders'] / 3:.1f}/s)")
    assert playing60["renders"] >= 175, "60Hz panel must keep its full frame rate"

    for tag in ("PAUSED  120Hz", "MENU    120Hz"):
        row = seen[tag]
        rate = row["renders"] / 3
        print(f"    {tag} 3s: {row['renders']} renders ({rate:.1f}/s), {row['updates']} updates")
        assert row["renders"] <= 16, f"{tag}: frozen scene still redrawing ({row['renders']} in 3s)"
        assert row["renders"] >= 8, f"{tag}: frozen scene never redraws ({row['renders']} in 3s)"

    hidden = seen["hidden  120Hz"]
    print(f"    hidden  120Hz 3s: {hidden['renders']} renders, {hidden['updates']} updates")
    assert hidden["renders"] == 0 and hidden["updates"] == 0, "hidden page still working"
    print("    120Hz -> ~60fps, frozen states ~4fps, hidden page idle: OK")


CAPS_HARNESS = """
var particles = [];
var shockwaves = [];
%s
var peakParticles = 0, peakShockwaves = 0;
function track() {
  if (particles.length > peakParticles) peakParticles = particles.length;
  if (shockwaves.length > peakShockwaves) peakShockwaves = shockwaves.length;
}
// 27 balls sweeping a DOT BONUS wall: every pop = 5 particles, every third = shockwave
for (var i = 0; i < 27 * 40; i++) {
  spawnParticles(i, i, '#22d3ee', 5);
  if (i %% 3 === 0) spawnShockwave(i, i, '#22d3ee', 20);
  track();
}
// the heaviest single frame: 27 full-size brick pops with combo text
for (var j = 0; j < 27; j++) {
  spawnParticles(j, j, '#f472b6', 14);
  spawnShockwave(j, j, '#f472b6', 34);
  track();
}
JSON.stringify({ peakParticles: peakParticles, peakShockwaves: peakShockwaves,
                 liveParticles: particles.length, liveShockwaves: shockwaves.length });
"""


def check_pool_caps(doc: str) -> None:
    print("[5] Particle / shockwave pools at the 27-ball worst case (Duktape)")
    caps = slice_between(doc, CAPS_ANCHOR, CAPS_END)
    row = json.loads(dukpy.evaljs(CAPS_HARNESS % caps))
    print(f"    peak particles {row['peakParticles']} (cap {MAX_PARTICLES}), "
          f"peak shockwaves {row['peakShockwaves']} (cap {MAX_SHOCKWAVES})")
    assert row["peakParticles"] <= MAX_PARTICLES, "particle pool exceeded its cap"
    assert row["peakShockwaves"] <= MAX_SHOCKWAVES, "shockwave pool exceeded its cap"
    print("    pools stay flat when the whole dot wall goes at once: OK")


RENDER_HARNESS = """
var calls = 0;
function bump() { calls++; }
var ctx = {
  fillStyle: '', strokeStyle: '', lineWidth: 1, globalAlpha: 1, font: '',
  textAlign: '', textBaseline: '', shadowColor: '', shadowBlur: 0,
  save: bump, restore: bump, clearRect: bump, translate: bump, beginPath: bump,
  arc: bump, fill: bump, stroke: bump, fillRect: bump, strokeRect: bump,
  moveTo: bump, lineTo: bump, quadraticCurveTo: bump, closePath: bump,
  fillText: bump, setTransform: bump,
  createLinearGradient: function () { return { addColorStop: bump }; }
};
var W = 390, H = 700;
var GAME_STATE = { MENU: 'MENU', PLAYING: 'PLAYING', PAUSED: 'PAUSED',
                   STAGE_CLEAR: 'STAGE_CLEAR', GAME_OVER: 'GAME_OVER' };
var gameState = GAME_STATE.PLAYING;
var gridScrollY = 0, shakeTime = 0, shakeIntensity = 0;
var shieldActive = true, shieldFlashTimer = 0.3, meteorFlashTimer = 0.2;
var powerTimer = 3, slowTimer = 2;
var stars = [{ x: 10, y: 20, r: 1, alpha: 0.5 }, { x: 30, y: 40, r: 1.4, alpha: 0.8 }];
var bricks = [];
var k;
for (k = 0; k < 12; k++) {
  bricks.push({ x: 12 + k * 28, y: 60, w: 26, h: 20, hp: 1, maxHp: 1, unbreakable: false });
  bricks.push({ x: 12 + k * 28, y: 84, w: 26, h: 20, hp: 2, maxHp: 5, unbreakable: false });
  bricks.push({ x: 12 + k * 28, y: 108, w: 26, h: 20, hp: 99, maxHp: 99, unbreakable: true });
  bricks.push({ x: 12 + k * 28, y: 132, w: 26, h: 20, hp: 13, maxHp: 13, unbreakable: false });
}
bricks.push({ x: 12, y: 160, w: 20, h: 20, hp: 1, maxHp: 1, dot: true, accent: false, band: 0, tint: 0 });
bricks.push({ x: 36, y: 160, w: 20, h: 20, hp: 1, maxHp: 1, dot: true, accent: true, band: 0, tint: 1 });
bricks.push({ x: 60, y: 160, w: 20, h: 20, hp: 1, maxHp: 2, dot: true, accent: false, band: 3, tint: 0 });
var shockwaves = [{ x: 100, y: 200, r: 12, maxR: 34, color: '#22d3ee', life: 0.2, maxLife: 0.28 }];
var capsules = [{ x: 150, y: 300, w: 19, h: 19, color: '#f59e0b', glow: '#fbbf24', text: 'x3', vy: 90 }];
var paddle = { x: 140, y: H - 34, width: 96, baseWidth: 96, height: 14, longTimer: 8, boostLong: false, targetX: null };
var balls = [];
for (k = 0; k < 4; k++) {
  balls.push({ x: 100 + k * 20, y: 400 + k * 10, r: 7, vx: 100, vy: -100, stuck: false,
               trail: [{ x: 90, y: 390 }, { x: 95, y: 395 }] });
}
var particles = [];
for (k = 0; k < 80; k++) particles.push({ x: k, y: k, size: 3, color: '#22d3ee', life: 0.2, maxLife: 0.7 });
var floatingTexts = [{ x: 200, y: 300, text: '3x COMBO +120', color: '#fde047', life: 0.5 }];
function refreshMeteorButton() {}
%s
%s
%s
%s
%s
%s
render();
var playingCalls = calls;
balls[0].stuck = true;
render();
var launchHintCalls = calls - playingCalls;
gameState = GAME_STATE.PAUSED;
render();
JSON.stringify({ playingCalls: playingCalls, launchHintCalls: launchHintCalls,
                 totalCalls: calls, stuckBalls: balls.length });
"""


def check_render_smoke(doc: str) -> None:
    print("[6] Render smoke test (every brick/effect branch, Duktape)")
    code = "\n".join([
        slice_between(doc, DOT_ANCHOR, DOT_END),
        slice_between(doc, BRICK_STYLES_ANCHOR, BRICK_STYLES_END),
        slice_between(doc, STYLE_ANCHOR, STYLE_END),
        slice_between(doc, SHIELD_ANCHOR, SHIELD_END),
        slice_between(doc, RENDER_DEPS_ANCHOR, RENDER_ANCHOR),
        slice_between(doc, RENDER_ANCHOR, RENDER_END),
    ])
    row = json.loads(dukpy.evaljs(RENDER_HARNESS.replace("%s\n%s\n%s\n%s\n%s\n%s", code)))
    print(f"    full scene: {row['playingCalls']} canvas calls (dots, damaged bricks, "
          f"unbreakable, capsules, shield, flashes, 4 balls, 80 particles)")
    assert row["playingCalls"] > 300, "render did not draw the full scene"
    assert row["launchHintCalls"] > row["playingCalls"], "stuck-ball launch hint branch missing"
    print(f"    a second frame with a stuck ball adds +{row['launchHintCalls']} calls "
          f"(hint text on top of a normal {row['playingCalls']}-call frame)")
    print(f"    PAUSED frame still draws when called directly ({row['totalCalls']} calls total): OK")


def main() -> int:
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_TARGET
    doc = target.read_text(encoding="utf-8")
    print(f"target: {target}")
    scripts = inline_scripts(doc)
    check_syntax(scripts)
    check_no_blur(doc, scripts)
    check_structure(doc)
    check_loop_behaviour(doc)
    check_pool_caps(doc)
    check_render_smoke(doc)
    print("\nALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
