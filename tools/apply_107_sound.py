#!/usr/bin/env python3
"""1.0.7 sound pass: swap the 1.0.6 marimba thock for the approved crisp high pop.

The user picked sample 1 of `deliverables/brick1000_crisp_samples/` (경쾌한 하이 팝)
for every ball impact. This script rewrites the SoundEngine impact section in
`app/src/main/assets/index.html`:

  * one sine per hit, ~1 ms attack, 680 + 420 * exp(-t * 90) Hz sweep
    (1100 Hz -> 680 Hz), gone in ~50 ms
  * consecutive hits cycle the pitch by 1.0 / 1.04 / 1.08
  * the 16 ms machine-gun guard and the 6-voice cap stay
  * background music stays removed (the bgm stub is untouched)

Usage:  python3 tools/apply_107_sound.py [path/to/index.html]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "app" / "src" / "main" / "assets" / "index.html"

doc = TARGET.read_text(encoding="utf-8")

OLD_STATE = """          this.master = null;          // shared limiter bus for every voice
          this.voices = [];            // end times of the marimba voices still ringing
          this.marimbaStep = 0;        // where we are in the 5-note thock cycle
          this.lastMarimbaAt = 0;      // last marimba hit (machine-gun guard)"""

NEW_STATE = """          this.master = null;          // shared limiter bus for every voice
          this.voices = [];            // end times of the pops still ringing
          this.popStep = 0;            // where we are in the 1.0 / 1.04 / 1.08 pitch cycle
          this.lastPopAt = 0;          // last pop (machine-gun guard)"""

OLD_START = "        // --- Marimba \"thock\": the one impact sound of the whole game ---"
OLD_END = "          this.marimbaHit(freq, 0.46, 0.14);\n        }\n"

NEW_IMPACT = '''        // --- Crisp high pop: the one impact sound of the whole game ---
        // Ball vs paddle, ball vs wall and ball vs brick all use this bright arcade
        // pop. It is synthesised live (no audio files, no licensing): a single sine
        // that snaps in over ~1 ms, falls from 1100 Hz to 680 Hz along
        // 680 + 420 * exp(-t * 90) and is gone in ~50 ms — the shape of the approved
        // 1_crisp_high_pop reference sample. Consecutive hits nudge the pitch
        // (1.0 / 1.04 / 1.08) so a fast volley ticks along instead of buzzing.
        popRatios() {
          return [1.0, 1.04, 1.08];
        }

        popHit(vol, decay = 0.05) {
          if (this.muted) return;
          this.init();
          const ctx = this.ctx;
          if (!ctx) return;
          const now = ctx.currentTime;

          // Machine-gun guard: several walls/paddles/bricks can be hit inside one
          // frame. One pop per ~16 ms keeps the ticks readable instead of a click.
          if (now - this.lastPopAt < 0.016) return;

          // Voice budget: drop the hit once 6 pops still ring (~50 ms each), so a
          // 27-ball ×3 volley can never pile up into a distorted wash.
          this.voices = this.voices.filter((end) => end > now);
          if (this.voices.length >= 6) return;

          this.lastPopAt = now;
          this.voices.push(now + decay + 0.02);

          const ratios = this.popRatios();
          const rate = ratios[this.popStep % ratios.length];
          this.popStep = (this.popStep + 1) % ratios.length;

          try {
            // Envelope: ~1 ms attack, a clean exponential fade to 2% of the peak by
            // `decay` (50 ms), then a short linear tail into silence.
            const out = ctx.createGain();
            out.gain.setValueAtTime(0.0001, now);
            out.gain.linearRampToValueAtTime(Math.max(0.0002, vol), now + 0.001);
            out.gain.exponentialRampToValueAtTime(
              Math.max(0.0004, vol * 0.02), now + decay
            );
            out.gain.linearRampToValueAtTime(0.0001, now + decay + 0.008);
            out.connect(this.master || ctx.destination);

            const pop = ctx.createOscillator();
            pop.type = 'sine';

            // Pitch curve: 680 + 420 * exp(-t * 90) Hz, scaled by `rate`. Handed to
            // Web Audio as a value curve so the sweep follows the formula exactly; a
            // browser without setValueCurveAtTime gets a two-point exponential glide.
            const span = 0.06;
            const curve = new Float32Array(64);
            for (let i = 0; i < curve.length; i++) {
              const t = (span * i) / (curve.length - 1);
              curve[i] = rate * (680 + 420 * Math.exp(-t * 90));
            }
            try {
              pop.frequency.setValueCurveAtTime(curve, now, span);
            } catch (err) {
              pop.frequency.setValueAtTime(rate * 1100, now);
              pop.frequency.exponentialRampToValueAtTime(rate * 680, now + span);
            }

            pop.connect(out);
            pop.start(now);
            pop.stop(now + decay + 0.012);
          } catch (err) {
            // Ignore a voice that could not be created
          }
        }

        // Paddle: the fullest pop of the three (the player's own strike).
        paddleHit() {
          this.popHit(0.5, 0.055);
        }

        // Walls: the same pop, softer and shorter so it sits behind the paddle.
        wallHit() {
          this.popHit(0.34, 0.045);
        }

        // Brick that survives a hit: a light tick.
        brickDamage() {
          this.popHit(0.3, 0.038);
        }

        // Brick destroyed: the bright pop, and higher combos land on the brighter
        // end of the pitch cycle.
        brickBreak(combo = 1) {
          const lift = Math.min(2, Math.floor(Math.max(0, combo - 1) / 4));
          this.popStep = (this.popStep + lift) % this.popRatios().length;
          this.popHit(0.47, 0.055);
        }
'''

if OLD_STATE not in doc:
    raise SystemExit("constructor state block not found - already converted?")
doc = doc.replace(OLD_STATE, NEW_STATE, 1)

start = doc.find(OLD_START)
if start < 0:
    raise SystemExit("marimba impact block not found - already converted?")
end = doc.find(OLD_END, start)
if end < 0:
    raise SystemExit("end of marimba impact block not found")
doc = doc[:start] + NEW_IMPACT + doc[end + len(OLD_END):]

TARGET.write_text(doc, encoding="utf-8")
print("rewrote impact sound -> crisp high pop")
print("marimba references left:", doc.count("marimba"), "| popHit calls:", doc.count("this.popHit("))
