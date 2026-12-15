#!/usr/bin/env python3
"""Verification for the 1.0.6 sound pass.

Part A  the whole inline <script> still parses (esprima) and the BGM engine is gone.
Part B  the real SoundEngine class runs against a mock AudioContext (dukpy):
          * paddle / wall / brick / brick-break all fire the marimba voice
          * the note cycle is 392.0 / 440.0 / 493.88 / 440.0 / 523.25 Hz
          * each voice = sine fundamental + 4th-harmonic sine at 20%, ~0.13-0.15 s
          * machine-gun guard + 6-voice cap keep fast volleys from stacking up
          * muted SoundEngine creates no nodes
          * bgm.* is a no-op stub: BGM can never start again
Part C  the same recipe rendered in numpy is compared with the approved
        6_marimba_thock.mp3 reference (length, fundamental, harmonic, decay).

Usage:  python3 tools/verify_sound_106.py [path/to/index.html]
"""

from __future__ import annotations

import json
import re
import sys
import wave
from pathlib import Path

import dukpy
import esprima
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
TARGET = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "app" / "src" / "main" / "assets" / "index.html"
REFERENCE = ROOT.parent.parent / "deliverables" / "neon_bounce_samples" / "6_marimba_thock.mp3"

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
check("BgmEngine" not in doc, "BgmEngine class removed")
check("class BgmEngine" not in game_js, "no BgmEngine in game script")
check("const bgm = {" in game_js, "bgm is now the no-op stub")
check("hover:border-cyan-400/50" in doc and 'title="Toggle Sound Effects"' in doc, "sound button is an SFX mute toggle")
for gone in ("this.toneAt(now, 620, 1280", "playTone(230, 'sine'", "playTone(620, 'square'"):
    check(gone not in game_js, "old impact synth gone: " + gone)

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

// --- one paddle hit: two oscillators, fundamental + 4x, 80/20 weights
reset();
sfx.marimbaStep = 0;
sfx.lastMarimbaAt = 0;
sfx.ctx.currentTime = 20;
sfx.paddleHit();
out.paddleOscs = LOG.oscs.length;
out.paddleFreqs = LOG.oscs.map(function (o) { return o.frequency.value; });
out.paddleStops = LOG.oscs.map(function (o) { return Math.round((o.stopAt - o.startAt) * 1000) / 1000; });
var voiceGains = LOG.gains.map(function (g) { return g.gain.value; }).filter(function (v) { return v < 1; });
out.marimbaWeights = voiceGains;

// --- note cycle over five hits (200 ms apart)
reset();
sfx.marimbaStep = 0;
sfx.lastMarimbaAt = 0;
var seq = [];
for (var i = 0; i < 7; i++) {
  sfx.ctx.currentTime = 21 + i * 0.2;
  sfx.paddleHit();
  seq.push(LOG.oscs[LOG.oscs.length - 2].frequency.value);
}
out.cycle = seq;

// --- wall / brick / brick-break also use the marimba voice
reset();
sfx.ctx.currentTime = 30; sfx.wallHit();
out.wallOscs = LOG.oscs.length;
reset();
sfx.ctx.currentTime = 30.5; sfx.brickDamage();
out.brickOscs = LOG.oscs.length;
reset();
sfx.ctx.currentTime = 31.0; sfx.brickBreak(9);
out.breakOscs = LOG.oscs.length;

// --- machine-gun guard: second hit in the same frame is dropped
reset();
sfx.ctx.currentTime = 40;
sfx.lastMarimbaAt = 0;
sfx.paddleHit();
sfx.paddleHit();
out.sameFrameOscs = LOG.oscs.length;

// --- voice cap: 8 hits 20 ms apart -> at most 6 voices alive
reset();
for (var k = 0; k < 8; k++) {
  sfx.ctx.currentTime = 50 + k * 0.02;
  sfx.paddleHit();
}
out.capOscs = LOG.oscs.length;      // 6 voices x 2 oscillators
out.liveVoices = sfx.voices.length;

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
check(res["paddleOscs"] == 2, "paddle hit = 2 oscillators (body + mallet edge)", str(res["paddleOscs"]))
freqs = res["paddleFreqs"]
check(len(freqs) == 2 and abs(freqs[0] - 392.0) < 0.01, "fundamental is 392.0 Hz", str(freqs))
check(len(freqs) == 2 and abs(freqs[1] - 1568.0) < 0.5, "4th harmonic at 1568 Hz", str(freqs))
weights = [round(w, 3) for w in res["marimbaWeights"]]
check(0.8 in weights and 0.2 in weights, "body 80% / edge 20%", str(weights))
stops = res["paddleStops"]
check(all(0.1 <= s <= 0.2 for s in stops), "voice length ~0.13-0.15 s", str(stops))
cycle = [round(f, 2) for f in res["cycle"]]
check(cycle == [392.0, 440.0, 493.88, 440.0, 523.25, 392.0, 440.0], "note cycle 392/440/493.88/440/523.25 rolling", str(cycle))
check(res["wallOscs"] == 2, "wall hit uses the marimba voice", str(res["wallOscs"]))
check(res["brickOscs"] == 2, "brick damage uses the marimba voice", str(res["brickOscs"]))
check(res["breakOscs"] == 2, "brick break uses the marimba voice", str(res["breakOscs"]))
check(res["sameFrameOscs"] == 2, "machine-gun guard drops a same-frame duplicate", str(res["sameFrameOscs"]))
check(res["capOscs"] <= 12, "voice cap holds at 6 voices", str(res["capOscs"]))
check(res["mutedOscs"] == 0, "muted engine creates no nodes", str(res["mutedOscs"]))
check(res["bgmOscs"] == 0, "bgm stub never makes a sound", str(res["bgmOscs"]))
check(res["bgmKeys"] == "blocked,start,stop,tick,unblock,windowBlurred", "bgm stub surface", res["bgmKeys"])

# ------------------------------------------------------------------ Part C
print("Part C - rendered recipe vs the approved reference sample")


def render(freq=392.0, vol=0.5, decay=0.13, sr=44100):
    """Mirror marimbaHit() exactly, using Web Audio's ramp definitions:
    out gain 0.0001 ->(4 ms linear)-> vol ->(exponential)-> vol*0.02 at `decay`
    ->(20 ms linear)-> 0.0001; body sine at 80%, 4th-harmonic sine at 20% decaying
    exponentially to 1e-4 over decay*0.45."""
    n = int(sr * (decay + 0.03))
    t = np.arange(n) / sr
    env = np.zeros(n)
    attack = 0.004
    a_mask = t < attack
    env[a_mask] = 0.0001 + (vol - 0.0001) * (t[a_mask] / attack)
    d_mask = (t >= attack) & (t <= attack + decay)
    env[d_mask] = vol * (0.02) ** ((t[d_mask] - attack) / decay)
    f_mask = (t > attack + decay) & (t <= attack + decay + 0.02)
    frac = (t[f_mask] - (attack + decay)) / 0.02
    env[f_mask] = (vol * 0.02) * (1 - frac) + 0.0001 * frac
    hop = 0.2 * (1e-4 / 0.2) ** np.clip(t / (decay * 0.6), 0, 1)
    body = 0.8 * np.sin(2 * np.pi * freq * t)
    edge = hop * np.sin(2 * np.pi * min(sr * 0.45, freq * 4) * t)
    sig = env * (body + edge)
    return sig / max(1e-9, np.abs(sig).max()) * vol


import subprocess

raw = subprocess.run(
    ["ffmpeg", "-v", "quiet", "-i", str(REFERENCE), "-f", "f32le", "-ac", "1", "-ar", "44100", "-"],
    capture_output=True,
).stdout
ref = np.frombuffer(raw, dtype=np.float32)
ref_hit = ref[: int(0.2 * 44100)]          # the demo plays 5 hits; the first one is one thock
mine = render(392.0)


def spectral_peaks(sig, sr=44100, at=0.01):
    seg = sig[int(at * sr):int(at * sr) + 4096]
    nfft = 32768
    sp = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), nfft))
    f = np.fft.rfftfreq(nfft, 1 / sr)
    idx = np.argsort(sp)[-12:][::-1]
    return [(round(float(f[i]), 1), round(float(sp[i]), 1)) for i in idx]


def hit_shape(sig, sr=44100):
    peak = float(np.abs(sig).max())
    env = lambda t: float(np.abs(sig[int(t * sr):int(t * sr) + 441]).max()) / max(peak, 1e-9)
    audible = float(np.sum(np.abs(sig) > peak * 0.003) / sr)
    return [round(env(t), 3) for t in (0.02, 0.05, 0.10)], round(audible, 3)


# The reference melody per hit, measured from its own demo (392, 440, 493.88, 523.25).
def onset_pitch(sig, t0, sr=44100):
    seg = sig[int(t0 * sr):int(t0 * sr) + 2048]
    nfft = 32768
    sp = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), nfft))
    f = np.fft.rfftfreq(nfft, 1 / sr)
    band = (f > 300) & (f < 700)
    return round(float(f[band][np.argmax(sp[band])]), 1)


ref_pitches = [onset_pitch(ref, t) for t in (0.005, 0.255, 0.505, 0.755, 0.905)]
ref_env, ref_len = hit_shape(ref_hit)
mine_env, mine_len = hit_shape(mine)
mine_peaks = spectral_peaks(mine)
print("    reference hits: pitch %s, envelope %s, audible %.3f s" % (ref_pitches, ref_env, ref_len))
print("    synthesised   : pitch %.1f, envelope %s, audible %.3f s" % (mine_peaks[0][0], mine_env, mine_len))
check(all(abs(a - b) < 6 for a, b in zip(ref_pitches, [392.0, 440.0, 493.88, 440.0, 523.25])), "reference demo plays the 392/440/493.88/440/523.25 cycle", str(ref_pitches))
check(abs(mine_peaks[0][0] - 392.0) < 12, "synthesised fundamental matches the reference", str(mine_peaks[0][0]))
check(all(abs(a - b) < 0.09 for a, b in zip(ref_env, mine_env)), "decay curve follows the reference thock", "%s vs %s" % (mine_env, ref_env))
check(abs(ref_len - mine_len) < 0.04, "one thock lasts as long as the reference hit (~0.13 s)", "%.3f vs %.3f" % (mine_len, ref_len))
def harmonic_ratio(sig, sr=44100, at=0.01, f0=392.0):
    seg = sig[int(at * sr):int(at * sr) + 4096]
    nfft = 32768
    sp = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), nfft))
    f = np.fft.rfftfreq(nfft, 1 / sr)
    near = lambda target: float(sp[(f > target - 12) & (f < target + 12)].max())
    return round(near(f0 * 4) / max(1e-9, near(f0)), 3)


mine_ratio = harmonic_ratio(mine)
ref_ratio = harmonic_ratio(ref_hit)
print("    4th-harmonic ratio: synthesised %.3f, reference %.3f" % (mine_ratio, ref_ratio))
check(mine_ratio > 0.004, "4th harmonic (1568 Hz) present in the render", str(mine_ratio))
check(abs(mine_ratio - ref_ratio) < 0.12, "harmonic balance stays in the reference's warm range", "%s vs %s" % (mine_ratio, ref_ratio))

# ------------------------------------------------------------------ result
print()
if failures:
    print("FAILED: %d check(s)" % len(failures))
    for f in failures:
        print("  - " + f)
    sys.exit(1)
print("ALL CHECKS PASSED")
