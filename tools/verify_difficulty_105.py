#!/usr/bin/env python3
"""Verification for the 1.0.5 difficulty curve and the Grand Finale screen.

Part A (difficulty) evaluates the real `getStageDifficulty` from the Android asset in
Duktape for all 1,000 stages and checks the shape of the curve the user asked for:

  * stages 1-10  : 250-270 px/s, 29% paddle, 35% drops  (gentle intro)
  * stages 11-949: every number moves in tiny steps, never a jump (smooth climb)
  * stage 950+   : 850 -> 1,080+ px/s, 11.5% paddle     (endgame wall)

Part B (finale) runs `resolveStageClear` and the real `showGrandFinale` against a tiny
fake DOM, so the 1,000th clear is proven to open the finale (and never stage 1,001).

Usage:  python3 tools/verify_difficulty_105.py [path/to/index.html]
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

DIFF_START = "      // --- 6. 1,000-Stage Sector & Difficulty Engine ---"
DIFF_END = "      function getStageThemeName(stage) {"
STATE_START = "      // --- 7. Game State & Entities ---"
STATE_END = "      let W = 400;"
SIM_START = "      // --- 9. Simulation Step ---"
SIM_END = "      function update(dt) {"
OVERLAY_START = "      function hideOverlay() {"
OVERLAY_END = "      function renderSectorTabs() {"
METEOR_START = "      function refreshMeteorButton() {"
METEOR_END = "      function applyStageBoosters() {"
PART_START = "      const MAX_PARTICLES = 80;"
PART_END = "      function triggerShake("


def slice_between(doc: str, start_anchor: str, end_anchor: str) -> str:
    start = doc.index(start_anchor)
    end = doc.index(end_anchor, start)
    return doc[start:end]


def diff_report(src: str) -> dict:
    harness = r"""
%(diff)s
var rows = [];
for (var s = 1; s <= 1000; s++) {
  var d = getStageDifficulty(s);
  rows.push([s, d.baseBallSpeed, d.accelPerSec, d.maxSpeedMult, d.paddleWidthRatio, d.dropChance, d.endgame ? 1 : 0]);
}
JSON.stringify({
  rows: rows,
  p1: getStageDifficulty(1), p10: getStageDifficulty(10), p11: getStageDifficulty(11),
  p500: getStageDifficulty(500), p949: getStageDifficulty(949),
  p950: getStageDifficulty(950), p1000: getStageDifficulty(1000),
  clear999: resolveStageClear(999, 3),
  clear1000: resolveStageClear(1000, 2),
  clear1001: resolveStageClear(1001, 1),
  clearClamp: resolveStageClear(1000, 0)
});
""" % {"diff": src}
    return json.loads(dukpy.evaljs(harness))


FINALE_HARNESS = r"""
function mkEl() {
  var el = { textContent: '', attrs: {}, style: {} };
  var set = {};
  el.classList = {
    add: function (c) { set[c] = 1; },
    remove: function (c) { delete set[c]; },
    contains: function (c) { return !!set[c]; },
    toggle: function (c, v) { if (v === undefined) v = !set[c]; if (v) set[c] = 1; else delete set[c]; },
    _set: set
  };
  return el;
}
var W = 390, H = 660;
var overlayModal = mkEl();
var finaleModal = mkEl();
var finaleScoreEl = mkEl();
var finaleBonusEl = mkEl();
var finalePointsEl = mkEl();
var finalePlayAgainBtn = mkEl();
var finaleStageSelectBtn = mkEl();
var meteorBtn = null;
var meteorCountEl = null;
var score = 0;
var playerPoints = 0;
var gameState = 'PLAYING';
var currentStage = 1000;
var particles = [];
var shockwaves = [];
var floatingTexts = [];
var bgm = { stop: function () { bgm.stopped = true; }, stopped: false };
var sfx = { grandFinale: function () { sfx.played = (sfx.played || 0) + 1; }, played: 0 };
%(diff)s
%(state)s
%(sim)s
%(part)s
%(overlay)s
%(meteor)s
var out = {};
var clear = resolveStageClear(currentStage, livesFromRun);
score = 3456789;
playerPoints = 98765;
showGrandFinale(clear.bonus);
out.gameStateAfter = gameState;
out.modalShown = finaleModal.classList.contains('flex') && !finaleModal.classList.contains('hidden');
out.overlayHidden = overlayModal.classList.contains('hidden');
out.scoreText = finaleScoreEl.textContent;
out.bonusText = finaleBonusEl.textContent;
out.pointsText = finalePointsEl.textContent;
out.fanfare = sfx.played;
out.bgmStopped = bgm.stopped;
out.particlesAfterShow = particles.length;
// let the fireworks run for a few seconds and make sure the pools stay capped
var peak = 0;
for (var f = 0; f < 240; f++) {
  updateFinaleShow(1 / 60);
  if (particles.length > peak) peak = particles.length;
}
out.particlesPeak = peak;
out.shockwavePeak = shockwaves.length;
out.gameStateStillFinale = gameState;
// PLAY AGAIN path: hideGrandFinale must clear the card and drop out of FINALE
hideGrandFinale();
out.modalHiddenAfter = finaleModal.classList.contains('hidden');
out.gameStateAfterHide = gameState;
// hideOverlay (called by startStage) must also clear the finale card
showGrandFinale(clear.bonus);
hideOverlay();
out.modalHiddenByOverlay = finaleModal.classList.contains('hidden');
JSON.stringify(out);
"""


def finale_report(doc: str) -> dict:
    src = FINALE_HARNESS % {
        "diff": slice_between(doc, DIFF_START, DIFF_END),
        "state": slice_between(doc, STATE_START, STATE_END),
        "sim": slice_between(doc, SIM_START, SIM_END),
        "part": slice_between(doc, PART_START, PART_END),
        "overlay": slice_between(doc, OVERLAY_START, OVERLAY_END),
        "meteor": slice_between(doc, METEOR_START, METEOR_END),
    }
    harness = "var livesFromRun = 2;\n" + src
    return json.loads(dukpy.evaljs(harness))


def fmt(d: dict) -> str:
    return (f"speed {d['baseBallSpeed']:7.1f}px/s · accel {d['accelPerSec']:5.2f} · "
            f"max x{d['maxSpeedMult']:.2f} · paddle {d['paddleWidthRatio']*100:5.1f}% · "
            f"drops {d['dropChance']*100:4.1f}%")


def main() -> int:
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_TARGET
    doc = target.read_text(encoding="utf-8")
    print(f"target: {target}")

    for i, src in enumerate(re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", doc, re.S)):
        esprima.parseScript(src)
    print("[1] JS syntax: parse OK")

    problems: list[str] = []
    rep = diff_report(slice_between(doc, DIFF_START, DIFF_END))
    rows = rep["rows"]

    print("\n[2] difficulty curve (requested stages)")
    for key in ("p1", "p10", "p11", "p500", "p949", "p950", "p1000"):
        label = key[1:]
        print(f"    stage {label:>4}: {fmt(rep[key])}")

    # A. intro block
    intro = [r for r in rows if 1 <= r[0] <= 10]
    speeds = [r[1] for r in intro]
    if not (249 <= min(speeds) and max(speeds) <= 271):
        problems.append(f"stages 1-10 ball speed {min(speeds):.0f}-{max(speeds):.0f} is not 250-270")
    if abs(rep["p1"]["paddleWidthRatio"] - 0.29) > 1e-6:
        problems.append("stage 1 paddle is not 0.29")
    if abs(rep["p1"]["dropChance"] - 0.35) > 1e-6:
        problems.append("stage 1 drop chance is not 0.35")
    print(f"\n[3] intro: stages 1-10 ball {min(speeds):.0f}-{max(speeds):.0f}px/s, "
          f"paddle {rep['p1']['paddleWidthRatio']*100:.1f}%, drops {rep['p1']['dropChance']*100:.1f}%")

    # B. smooth climb 11-949: no jump bigger than a hair, and always moving the right way
    mid = [r for r in rows if 11 <= r[0] <= 949]
    jumps = []
    for prev, cur in zip(mid, mid[1:]):
        jumps.append(cur[1] - prev[1])
    max_jump = max(jumps)
    if max_jump > 4.0:
        problems.append(f"ball speed jumps {max_jump:.1f}px/s between stages 11-949")
    regrets = [r[0] for r in rows if r[0] >= 2 and r[1] < rows[r[0] - 2][1] - 1e-9]
    if regrets:
        problems.append(f"ball speed goes back down at stages {regrets[:8]}")
    paddles = [r[4] for r in mid]
    paddle_jumps = max(abs(b - a) for a, b in zip(paddles, paddles[1:]))
    if paddle_jumps > 0.0022:
        problems.append(f"paddle width jumps {paddle_jumps:.4f} between stages 11-949")
    print(f"[4] climb 11-949: largest step {max_jump:.2f}px/s per stage, "
          f"largest paddle step {paddle_jumps*100:.2f}%p, monotonic speed {not regrets}")

    # C. endgame
    if rep["p950"]["baseBallSpeed"] < 849 or rep["p1000"]["baseBallSpeed"] < 1080:
        problems.append("endgame speed is below 850 / 1,080")
    if abs(rep["p950"]["paddleWidthRatio"] - 0.115) > 1e-6 or abs(rep["p1000"]["paddleWidthRatio"] - 0.115) > 1e-6:
        problems.append("endgame paddle is not 0.115")
    if rep["p950"]["accelPerSec"] <= rep["p949"]["accelPerSec"]:
        problems.append("endgame acceleration did not step up")
    if rep["p950"]["dropChance"] >= rep["p949"]["dropChance"]:
        problems.append("endgame drop chance did not step down")
    jump950 = rep["p950"]["baseBallSpeed"] - rep["p949"]["baseBallSpeed"]
    print(f"[5] endgame: stage 949 -> 950 speed +{jump950:.0f}px/s "
          f"({rep['p950']['baseBallSpeed']:.0f}), paddle {rep['p950']['paddleWidthRatio']*100:.1f}%, "
          f"accel {rep['p950']['accelPerSec']:.1f}/s, endgame flag {bool(rep['p950']['endgame'])}")

    # D. stage-clear resolution
    print("[6] resolveStageClear")
    print(f"    999  -> next {rep['clear999']['nextStage']}, finale {rep['clear999']['finale']}, "
          f"bonus {rep['clear999']['bonus']:,}")
    print(f"    1000 -> next {rep['clear1000']['nextStage']}, finale {rep['clear1000']['finale']}, "
          f"bonus {rep['clear1000']['bonus']:,}")
    print(f"    1001 -> next {rep['clear1001']['nextStage']}, finale {rep['clear1001']['finale']}")
    if rep["clear999"]["finale"] or rep["clear999"]["nextStage"] != 1000:
        problems.append("stage 999 does not lead to stage 1,000")
    if not rep["clear1000"]["finale"] or rep["clear1000"]["nextStage"] is not None:
        problems.append("stage 1,000 does not resolve to the finale / has a next stage")
    if not rep["clear1001"]["finale"]:
        problems.append("stage number above 1,000 is not clamped to the finale")
    if rep["clear1000"]["bonus"] <= rep["clear999"]["bonus"]:
        problems.append("finale bonus is not larger than a normal clear bonus")

    # E. live finale screen against a fake DOM
    fin = finale_report(doc)
    print("\n[7] Grand Finale screen (executed with a fake DOM)")
    print(f"    gameState -> {fin['gameStateAfter']} · card shown {fin['modalShown']} · "
          f"clear card hidden {fin['overlayHidden']}")
    # Duktape has no locale data, so the fake DOM sees the raw digits; on the phone the
    # same toLocaleString() paints "3,456,789" / "98,765 PT".
    print(f"    FINAL SCORE '{fin['scoreText']}' · GRAND BONUS '{fin['bonusText']}' · "
          f"TOTAL PT '{fin['pointsText']}'")
    print(f"    fanfare calls {fin['fanfare']} · bgm stopped {fin['bgmStopped']} · "
          f"particles at open {fin['particlesAfterShow']}")
    print(f"    4s of fireworks: peak particles {fin['particlesPeak']} (cap 80), "
          f"peak shockwaves {fin['shockwavePeak']} (cap 12)")
    print(f"    PLAY AGAIN hides card {fin['modalHiddenAfter']} -> state {fin['gameStateAfterHide']} · "
          f"hideOverlay clears card {fin['modalHiddenByOverlay']}")
    if fin["gameStateAfter"] != "FINALE":
        problems.append("showGrandFinale did not switch to the FINALE state")
    if not fin["modalShown"] or not fin["overlayHidden"]:
        problems.append("showGrandFinale did not show the finale card / hide the clear card")
    digits = lambda v: re.sub(r"[^0-9]", "", v or "")
    if digits(fin["scoreText"]) != "3456789":
        problems.append(f"final score on the card is wrong ({fin['scoreText']})")
    if not fin["bonusText"].startswith("+") or not fin["bonusText"].endswith(" PT"):
        problems.append(f"bonus PT label is wrong ({fin['bonusText']})")
    if digits(fin["pointsText"]) != "98765" or "PT" not in fin["pointsText"]:
        problems.append(f"total PT on the card is wrong ({fin['pointsText']})")
    if fin["fanfare"] < 1 or not fin["bgmStopped"]:
        problems.append("the fanfare / bgm stop did not run")
    if fin["particlesAfterShow"] < 20:
        problems.append("no fireworks particles were spawned")
    if fin["particlesPeak"] > 80 or fin["shockwavePeak"] > 12:
        problems.append("fireworks broke the particle pool caps")
    if not fin["modalHiddenAfter"] or not fin["modalHiddenByOverlay"]:
        problems.append("the finale card cannot be dismissed")
    if fin["gameStateAfterHide"] == "FINALE":
        problems.append("hiding the finale left the game stuck in FINALE")

    # F. static wiring: the clear branch must go through resolveStageClear, no stage 1001
    print("\n[8] wiring")
    clear_src = slice_between(doc, "      function update(dt) {", "      // --- 10. Canvas Renderer ---")
    if "resolveStageClear(currentStage, lives)" not in clear_src:
        problems.append("the stage-clear branch does not use resolveStageClear")
    if "showGrandFinale(" not in clear_src:
        problems.append("the stage-clear branch never calls showGrandFinale")
    if "startStage(1001" in doc or "currentStage + 1" in clear_src:
        problems.append("a path to stage 1,001 still exists")
    for literal, label in (
        ("🏆 GRAND FINALE · ALL 1,000 STAGES CLEARED!", "finale title"),
        ("PLAY AGAIN (STAGE 1)", "play again button"),
        ("STAGE SELECT", "stage select button"),
        ("finaleModal", "finale modal"),
        ("GAME_STATE.FINALE", "FINALE state"),
        ("grandFinale()", "fanfare call"),
        ("updateFinaleShow", "fireworks loop"),
    ):
        if literal not in doc:
            problems.append(f"missing {label} ({literal})")
    print(f"    clear branch -> resolveStageClear + showGrandFinale, "
          f"no stage 1,001 path, all finale literals present")

    if problems:
        print("\nFAILED:")
        for p in problems:
            print("  -", p)
        return 1
    print("\nALL DIFFICULTY + FINALE CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
