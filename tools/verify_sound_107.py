#!/usr/bin/env python3
"""Verification for the 1.0.7 sound pass (crisp high pop).

Part A  the whole inline <script> still parses (esprima), the marimba voice is
        gone and the 1.0.6 BGM removal is still in place.
Part B  the real SoundEngine class runs against a mock AudioContext (dukpy):
          * paddle / wall / brick / brick-break all fire one sine pop
          * pitch curve = rate * (680 + 420 * exp(-t * 90)), 64-point value curve
            over 60 ms, starting at 1100 Hz and settling at 680 Hz
          * consecutive hits cycle the pitch 1.0 / 1.04 / 1.08
          * ~1 ms attack, exponential fade to 2% by `decay`, silence by ~50-60 ms
          * machine-gun guard + 6-voice cap keep fast volleys from stacking up
          * muted SoundEngine creates no nodes
          * bgm.* is still the no-op stub: BGM can never start again
Part C  the same recipe rendered in numpy is compared with the approved
        1_crisp_high_pop.mp3 reference (pitch, decay shape, length).

Usage:  python3 tools/verify_sound_107.py [path/to/index.html]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import dukpy
import esprima
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
TARGET = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "app" / "src" / "main" / "assets" / "index.html"
REFERENCE = ROOT.parent.parent / "deliverables" / "brick1000_crisp_samples" / "1_crisp_high_pop.mp3"

doc = TARGET.read_text(encoding="utf-8")
failures: list[str] = []


def check(ok: bool, label: str, detail: str = "") -> None:
    print(("  PASS  " if ok else "  FAIL  ") + label + (("  -> " + detail) if detail and not ok else ""))
    if not ok:
        failures.append(label + ((" (" + detail + ")") if detail else ""))


# ------------------------------------------------------------------ Part A
print("Part A - source structure")
scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", doc, re.S)
check(len(scripts) >= 1, "inline game script found", str(len(scripts)))
game_js = max(scripts, key=len)
try:
    esprima.parseScript(game_js)
    syntax_ok = True
except Exception as exc:  # noqa: BLE001
    syntax_ok = False
    print(exc)
check(syntax_ok, "inline script parses without syntax errors")
check("marimba" not in doc.lower(), "marimba impact voice gone", str(doc.lower().count("marimba")))
check("popHit(" in game_js and "popRatios" in game_js, "crisp pop engine in place")
check("setValueCurveAtTime" in game_js, "pitch sweep uses a value curve")
check("680 + 420 * Math.exp(-t * 90)" in game_js, "pitch formula 680 + 420 * exp(-t * 90) present")
check("BgmEngine" not in doc, "BgmEngine class stays removed")
check("const bgm = {" in game_js, "bgm is still the no-op stub")
check('title="Toggle Sound Effects"' in doc, "sound button is an SFX mute toggle")
for call in ("sfx.paddleHit()", "sfx.wallHit()", "sfx.brickDamage()", "sfx.brickBreak(combo)"):
    check(call in game_js, "collision code still calls " + call)

# ------------------------------------------------------------------ Part B
print("Part B - SoundEngine against a mock AudioContext")
start = doc.index("      class SoundEngine {")
end = doc.index("      const sfx = new SoundEngine();")
engine_src = doc[start:end]

HARNESS = r"""
var LOG = { oscs: [], gains: [], connects: 0, compressors: 0, started: 0 };

function MockParam(v) { this.value = v; this.events = []; }
MockParam.prototype.setValueAtTime = function (v, t) { this.events.push(['set', v, t]); this.value = v; };
MockParam.prototype.linearRampToValueAtTime = function (v, t) { this.events.push(['lin', v, t]); };
MockParam.prototype.exponentialRampToValueAtTime = function (v, t) { this.events.push(['exp', v, t]); };
MockParam.prototype.setValueCurveAtTime = function (curve, t, dur) {
  this.curve = [];
  for (var i = 0; i < curve.length; i++) this.curve.push(curve[i]);
  this.curveStart = t; this.curveDur = dur;
  this.events.push(['curve', 0, t]);
};
MockParam.prototype.cancelScheduledValues = function () {};

function MockNode(kind) {
  this.kind = kind;
  this.gain = new MockParam(1);
  this.frequency = new MockParam(440);
  this.type = 'sine';
  this.threshold = new MockParam(-24);
  this.knee = new MockParam(30);
  this.ratio = new MockParam(12);
  this.attack = new MockParam(0.003);
  this.release = new MockParam(0.25);
  this.startAt = null;
  this.stopAt = null;
}
MockNode.prototype.connect = function (target) { LOG.connects++; this.connectedTo = target; return target; };
MockNode.prototype.disconnect = function () {};
MockNode.prototype.start = function (t) { this.startAt = t; LOG.started++; };
MockNode.prototype.stop = function (t) { this.stopAt = t; };

var mockCtx = {
  currentTime: 10,
  state: 'running',
  sampleRate: 44100,
  destination: new MockNode('destination'),
  resume: function () { return { catch: function () {} }; },
  createOscillator: function () { var n = new MockNode('osc'); LOG.oscs.push(n); return n; },
  createGain: function () { var n = new MockNode('gain'); LOG.gains.push(n); return n; },
  createDynamicsCompressor: function () { LOG.compressors++; return new MockNode('comp'); }
};
var window = { AudioContext: function () { return mockCtx; } };

%(engine)s

var out = {};
var sfx = new SoundEngine();
sfx.ctx = mockCtx;
sfx.init();
out.masterBuilt = !!sfx.master;
out.limiterUsed = LOG.compressors;

function reset() { LOG.oscs = []; LOG.gains = []; LOG.started = 0; }
function envelopeOf(gainNode) {
  return gainNode.gain.events.map(function (e) { return [e[0], Math.round(e[1] * 10000) / 10000, e[2]]; });
}

// --- one paddle hit: a single sine pop
reset();
sfx.popStep = 0;
sfx.lastPopAt = 0;
sfx.ctx.currentTime = 20;
sfx.paddleHit();
out.paddleOscs = LOG.oscs.length;
var osc = LOG.oscs[0];
out.paddleType = osc ? osc.type : null;
out.paddleCurve = osc && osc.frequency.curve ? osc.frequency.curve.slice(0, 4) : null;
out.paddleCurveSecond = osc && osc.frequency.curve ? osc.frequency.curve[10] : null;
out.paddleCurveLen = osc && osc.frequency.curve ? osc.frequency.curve.length : 0;
out.paddleCurveDur = osc ? osc.frequency.curveDur : null;
out.paddleCurveSettle = osc && osc.frequency.curve ? osc.frequency.curve[osc.frequency.curve.length - 1] : null;
out.paddleOscStart = osc ? osc.startAt : null;
out.paddleOscStop = osc ? osc.stopAt : null;
var voiceOut = LOG.gains[0];
out.paddleGainEvents = voiceOut ? envelopeOf(voiceOut) : null;
out.paddleGainValues = LOG.gains.map(function (g) { return g.gain.value; });

// --- pitch cycle over five hits (200 ms apart)
reset();
sfx.popStep = 0;
sfx.lastPopAt = 0;
var ratios = [];
for (var i = 0; i < 5; i++) {
  sfx.ctx.currentTime = 21 + i * 0.2;
  sfx.paddleHit();
  var o = LOG.oscs[LOG.oscs.length - 1];
  ratios.push(Math.round((o.frequency.curve[0] / 1100) * 1000) / 1000);
}
out.ratios = ratios;

// --- wall / brick / brick-break also use the pop voice
reset(); sfx.popStep = 0;
sfx.ctx.currentTime = 30; sfx.wallHit();
var wallOsc = LOG.oscs[0];
out.wallOscs = LOG.oscs.length;
out.wallLen = wallOsc ? Math.round((wallOsc.stopAt - wallOsc.startAt) * 1000) : null;
reset(); sfx.popStep = 0;
sfx.ctx.currentTime = 30.5; sfx.brickDamage();
out.brickOscs = LOG.oscs.length;
reset(); sfx.popStep = 0;
sfx.ctx.currentTime = 31.0; sfx.brickBreak(1);
out.breakOscs = LOG.oscs.length;
out.breakCurveStartLow = LOG.oscs[0].frequency.curve[0];
reset(); sfx.popStep = 0;
sfx.ctx.currentTime = 31.5; sfx.brickBreak(13);
out.break13CurveStart = LOG.oscs[0].frequency.curve[0];

// --- machine-gun guard: second hit in the same frame is dropped
reset();
sfx.ctx.currentTime = 40;
sfx.lastPopAt = 0;
sfx.paddleHit();
sfx.paddleHit();
out.sameFrameOscs = LOG.oscs.length;

// --- voice cap: with 6 pops already ringing a seventh hit is dropped
reset();
sfx.ctx.currentTime = 50;
sfx.lastPopAt = 0;
sfx.voices = [50.06, 50.06, 50.06, 50.06, 50.06, 50.06];
sfx.paddleHit();
out.capBlockedOscs = LOG.oscs.length;
sfx.voices = [];
// and a long 17 ms burst (the guard's floor) never leaves more than 6 ringing
reset();
var maxLive = 0;
for (var k = 0; k < 40; k++) {
  sfx.ctx.currentTime = 60 + k * 0.017;
  sfx.paddleHit();
  if (sfx.voices.length > maxLive) maxLive = sfx.voices.length;
}
out.burstOscs = LOG.oscs.length;
out.maxLiveVoices = maxLive;

// --- muted engine makes no sound
reset();
sfx.muted = true;
sfx.ctx.currentTime = 70;
sfx.paddleHit();
sfx.wallHit();
out.mutedOscs = LOG.oscs.length;
sfx.muted = false;

// --- BGM can never come back: stub methods are no-ops
%(stub)s
reset();
bgm.tick();
bgm.start(0);
bgm.unblock();
bgm.stop();
bgm.windowBlurred = true;
bgm.tick();
out.bgmOscs = LOG.oscs.length;
out.bgmKeys = Object.keys(bgm).sort().join(',');

JSON.stringify(out);
"""

stub_start = doc.index("      // --- 4b. Background music: removed in 1.0.6 ---")
stub_end = doc.index("      // --- 5. AdMob Interstitial Bridge ---")
bgm_stub = doc[stub_start:stub_end]

res = json.loads(dukpy.evaljs(HARNESS % {"engine": engine_src, "stub": bgm_stub}))

check(res["masterBuilt"], "shared master bus built on first init")
check(res["limiterUsed"] == 1, "master bus goes through one limiter", str(res["limiterUsed"]))
check(res["paddleOscs"] == 1, "paddle hit = one sine pop", str(res["paddleOscs"]))
check(res["paddleType"] == "sine", "pop oscillator is a sine", str(res["paddleType"]))
check(res["paddleCurveLen"] == 64, "pitch curve has 64 points", str(res["paddleCurveLen"]))
check(abs((res["paddleCurveDur"] or 0) - 0.06) < 1e-9, "pitch curve spans 60 ms", str(res["paddleCurveDur"]))
check(abs(res["paddleCurve"][0] - 1100.0) < 0.5, "curve starts at 1100 Hz", str(res["paddleCurve"]))
check(abs(res["paddleCurveSettle"] - 680.0) < 3.0, "curve settles at ~680 Hz", str(res["paddleCurveSettle"]))
check(abs(res["paddleCurveSecond"] - (680 + 420 * np.exp(-90 * 0.06 * 10 / 63))) < 1.0, "curve follows 680 + 420 * exp(-90 t)", str(res["paddleCurveSecond"]))
expected_ratio = [1.0, 1.04, 1.08, 1.0, 1.04]
check(res["ratios"] == expected_ratio, "pitch cycles 1.0 / 1.04 / 1.08", str(res["ratios"]))
events = res["paddleGainEvents"] or []
kinds = [e[0] for e in events]
check(kinds[:3] == ["set", "lin", "exp"] and kinds[3] == "lin", "envelope: set -> attack -> decay -> tail", str(kinds))
attack_at = events[1][2] - events[0][2]
check(abs(attack_at - 0.001) < 1e-6, "attack is ~1 ms", str(attack_at))
peak = events[1][1]
check(abs(peak - 0.5) < 1e-9, "paddle peaks at 0.5", str(peak))
check(abs(events[2][1] - 0.5 * 0.02) < 1e-6, "decay target = 2% of the peak", str(events[2][1]))
decay_at = events[2][2] - events[1][2]
check(abs(decay_at - 0.054) < 1e-6, "exponential decay runs from the 1 ms peak to 55 ms", str(decay_at))
length_ms = round((res["paddleOscStop"] - res["paddleOscStart"]) * 1000)
check(45 <= length_ms <= 75, "one pop lives 45-75 ms", str(length_ms))
check(res["wallOscs"] == 1, "wall hit uses the pop voice", str(res["wallOscs"]))
check(res["brickOscs"] == 1, "brick damage uses the pop voice", str(res["brickOscs"]))
check(res["breakOscs"] == 1, "brick break uses the pop voice", str(res["breakOscs"]))
check(abs(res["break13CurveStart"] - 1.08 * 1100) < 0.5, "high combos land on the brighter pitch", str(res["break13CurveStart"]))
check(res["sameFrameOscs"] == 1, "machine-gun guard drops a same-frame duplicate", str(res["sameFrameOscs"]))
check(res["capBlockedOscs"] == 0, "voice cap drops a hit while 6 pops still ring", str(res["capBlockedOscs"]))
check(res["maxLiveVoices"] <= 6, "40-hit burst never leaves more than 6 voices", str(res["maxLiveVoices"]))
check(res["mutedOscs"] == 0, "muted engine creates no nodes", str(res["mutedOscs"]))
check(res["bgmOscs"] == 0, "bgm stub never makes a sound", str(res["bgmOscs"]))
check(res["bgmKeys"] == "blocked,start,stop,tick,unblock,windowBlurred", "bgm stub surface", res["bgmKeys"])

# ------------------------------------------------------------------ Part C
print("Part C - rendered recipe vs the approved reference sample")


def render(rate=1.0, vol=0.5, decay=0.055, sr=44100):
    """Mirror popHit() exactly: value-curve frequency 680 + 420*exp(-90t) scaled by
    `rate` over 60 ms, gain 0.0001 ->(1 ms linear)-> vol ->(exponential)-> vol*0.02
    at `decay` ->(8 ms linear)-> 0.0001."""
    n = int(sr * (decay + 0.012))
    t = np.arange(n) / sr
    env = np.zeros(n)
    attack = 0.001
    a = t < attack
    env[a] = 0.0001 + (vol - 0.0001) * (t[a] / attack)
    d = (t >= attack) & (t <= attack + decay)
    env[d] = vol * (0.02) ** ((t[d] - attack) / decay)
    f = (t > attack + decay) & (t <= attack + decay + 0.008)
    frac = (t[f] - (attack + decay)) / 0.008
    env[f] = (vol * 0.02) * (1 - frac) + 0.0001 * frac
    span = 0.06
    curve = np.array([rate * (680 + 420 * np.exp(-(span * i / 63) * 90)) for i in range(64)])
    pos = np.clip(t / span, 0, 1) * 63
    lo = np.floor(pos).astype(int)
    hi = np.minimum(lo + 1, 63)
    freq = curve[lo] + (curve[hi] - curve[lo]) * (pos - lo)
    phase = 2 * np.pi * np.cumsum(freq) / sr
    sig = env * np.sin(phase)
    return sig / max(1e-9, np.abs(sig).max()) * vol


import subprocess

raw = subprocess.run(
    ["ffmpeg", "-v", "quiet", "-i", str(REFERENCE), "-f", "f32le", "-ac", "1", "-ar", "44100", "-"],
    capture_output=True,
).stdout
ref = np.frombuffer(raw, dtype=np.float32)
ref_hit = ref[: int(0.12 * 44100)]      # the sample repeats the pop; the first one is one hit
mine = render(1.0)


def shape(sig, sr=44100):
    peak = float(np.abs(sig).max())
    env = lambda t: round(float(np.abs(sig[int(t * sr):int(t * sr) + 220]).max()) / max(peak, 1e-9), 3)
    audible = round(float(np.sum(np.abs(sig) > peak * 0.003) / sr) * 1000, 1)   # ms
    return [env(t) for t in (0.010, 0.020, 0.030, 0.040, 0.050)], audible


def onset_pitch(sig, sr=44100):
    seg = sig[: int(0.003 * sr)]
    nfft = 32768
    sp = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), nfft))
    f = np.fft.rfftfreq(nfft, 1 / sr)
    band = (f > 300) & (f < 3000)
    return round(float(f[band][np.argmax(sp[band])]), 1)


ref_env, ref_len = shape(ref_hit)
mine_env, mine_len = shape(mine)
ref_pitch = onset_pitch(ref_hit)
mine_pitch = onset_pitch(mine)
print("    reference : onset %.0f Hz, envelope %s, audible %.0f ms" % (ref_pitch, ref_env, ref_len))
print("    synthesised: onset %.0f Hz, envelope %s, audible %.0f ms" % (mine_pitch, mine_env, mine_len))
check(abs(mine_pitch - ref_pitch) < 150, "onset pitch lands on the reference's high pop", "%s vs %s" % (mine_pitch, ref_pitch))
check(all(abs(a - b) < 0.12 for a, b in zip(ref_env, mine_env)), "decay follows the reference pop", "%s vs %s" % (mine_env, ref_env))
check(abs(mine_len - ref_len) < 12, "one pop lasts about as long as the reference hit", "%.0f vs %.0f ms" % (mine_len, ref_len))
check(45 <= mine_len <= 60, "pop is gone in 45-60 ms", str(mine_len))

# ------------------------------------------------------------------ result
print()
if failures:
    print("FAILED: %d check(s)" % len(failures))
    for f in failures:
        print("  - " + f)
    sys.exit(1)
print("ALL CHECKS PASSED")
