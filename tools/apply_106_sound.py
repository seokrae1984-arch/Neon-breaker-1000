#!/usr/bin/env python3
"""1.0.6 sound pass: drop the stage BGM entirely and turn every ball impact
(paddle / wall / brick) into a warm self-synthesised marimba "thock"."""
import io
import re
import sys

PATH = "app/src/main/assets/index.html"

with io.open(PATH, encoding="utf-8") as fh:
    src = fh.read()
original = src


def sub_once(pattern, repl, label, flags=0):
    global src
    new, n = re.subn(pattern, lambda m: repl, src, count=1, flags=flags)
    if n != 1:
        raise SystemExit("FAILED (%s): %d matches" % (label, n))
    src = new


# ---------------------------------------------------------------- 1. no BGM
bgm_stub = """      // --- 4b. Background music: removed in 1.0.6 ---
      // The stage BGM tracks are gone for good: nothing loops while a stage runs, so
      // the only sound left is the impact SFX. This stub keeps the handful of
      // stop()/tick() call sites in the game loop and the page-lifecycle handlers
      // harmless, and keeps a future BGM from being re-enabled by accident.
      const bgm = {
        blocked: false,
        windowBlurred: false,
        start() {},
        stop() {},
        tick() {},
        unblock() { this.blocked = false; }
      };
"""
start = src.index("      // --- 4b. Dual-track BGM:")
end_marker = "      const bgm = new BgmEngine(sfx, () => gameState, () => currentStage);\n"
end = src.index(end_marker) + len(end_marker)
src = src[:start] + bgm_stub + src[end:]
assert "BgmEngine" not in src, "BgmEngine reference left behind"

# ------------------------------------------------- 2. SoundEngine voice state
sub_once(
    r"        constructor\(\) \{\n          this\.ctx = null;\n          this\.muted = false;\n        \}\n",
    """        constructor() {
          this.ctx = null;
          this.muted = false;
          this.master = null;          // shared limiter bus for every voice
          this.voices = [];            // end times of the marimba voices still ringing
          this.marimbaStep = 0;        // where we are in the 5-note thock cycle
          this.lastMarimbaAt = 0;      // last marimba hit (machine-gun guard)
        }
""",
    "constructor",
)

# ------------------------------------------------------------------- 3. init()
sub_once(
    r"            if \(this\.ctx && this\.ctx\.state === 'suspended'\) \{\n              this\.ctx\.resume\(\)\.catch\(\(\) => \{\}\);\n            \}\n          \} catch \(err\) \{\n            // Audio context unavailable\n          \}\n        \}\n",
    """            if (this.ctx && this.ctx.state === 'suspended') {
              this.ctx.resume().catch(() => {});
            }
            this.ensureMaster();
          } catch (err) {
            // Audio context unavailable
          }
        }

        // One shared bus for every voice: a gain node into a fast limiter, so a burst
        // of simultaneous hits is squeezed instead of clipping. Built lazily because
        // the AudioContext only exists after the first user gesture.
        ensureMaster() {
          if (!this.ctx || this.master) return;
          try {
            const master = this.ctx.createGain();
            master.gain.value = 1;
            try {
              const limiter = this.ctx.createDynamicsCompressor();
              limiter.threshold.value = -10;
              limiter.knee.value = 4;
              limiter.ratio.value = 12;
              limiter.attack.value = 0.002;
              limiter.release.value = 0.12;
              master.connect(limiter);
              limiter.connect(this.ctx.destination);
            } catch (err) {
              master.connect(this.ctx.destination);
            }
            this.master = master;
          } catch (err) {
            // Fall back to the raw destination
          }
        }
""",
    "init",
)

# ------------------------------------- 4. route every ordinary tone via the bus
assert src.count("gain.connect(this.ctx.destination);") == 2
src = src.replace(
    "gain.connect(this.ctx.destination);", "gain.connect(this.master || this.ctx.destination);"
)

# --------------------------------------------- 5. marimba thock instead of hits
old_hits = """        // Crisp arcade paddle hit: bright triangle crack + low thump + airy 12ms sparkle.
        paddleHit() {
          this.init();
          if (this.muted || !this.ctx) return;
          const now = this.ctx.currentTime;
          this.toneAt(now, 620, 1280, 'triangle', 0.09, 0.24);
          this.toneAt(now, 220, 110, 'sine', 0.06, 0.20);
          this.toneAt(now + 0.012, 1320, 1760, 'sine', 0.10, 0.13);
        }
        wallHit() { this.playTone(230, 'sine', 0.05, 0.1); }
        brickDamage() { this.playTone(620, 'square', 0.06, 0.11, 410); }
        brickBreak(combo = 1) {
          const base = Math.min(980, 400 + combo * 32);
          this.playTone(base, 'triangle', 0.11, 0.18, base * 1.4);
        }
"""
new_hits = """        // --- Marimba "thock": the one impact sound of the whole game ---
        // Ball vs paddle, ball vs wall and ball vs brick all use this warm, round
        // wooden mallet tone. It is synthesised live (no audio files, no licensing):
        // a sine fundamental carrying 80% of the weight plus a quiet 4th-harmonic
        // sine (20%) that dies away faster, for ~0.13 s — the shape of the approved
        // 6_marimba_thock reference sample. Notes walk a short cycle
        // 392.0 / 440.0 / 493.88 / 440.0 / 523.25 Hz so long volleys sing instead of
        // buzzing on one pitch.
        marimbaNotes(offset = 0) {
          const scale = [392.0, 440.0, 493.88, 440.0, 523.25];
          const idx = (this.marimbaStep + offset) % scale.length;
          return scale[idx < 0 ? idx + scale.length : idx];
        }

        marimbaHit(freq, vol, decay = 0.13) {
          if (this.muted) return;
          this.init();
          const ctx = this.ctx;
          if (!ctx) return;
          const now = ctx.currentTime;

          // Machine-gun guard: several walls/paddles/bricks can be hit inside one
          // frame. One voice per ~16 ms keeps the tone readable instead of a click.
          if (now - this.lastMarimbaAt < 0.016) return;

          // Voice budget: drop the hit once 6 thocks still ring (0.13 s each), so a
          // 27-ball ×3 volley can never pile up into a distorted wash.
          this.voices = this.voices.filter((end) => end > now);
          if (this.voices.length >= 6) return;

          this.lastMarimbaAt = now;
          this.voices.push(now + decay + 0.03);

          try {
            const out = ctx.createGain();
            out.gain.setValueAtTime(0.0001, now);
            out.gain.linearRampToValueAtTime(Math.max(0.0002, vol), now + 0.004);
            out.gain.exponentialRampToValueAtTime(
              Math.max(0.0004, vol * 0.02), now + decay
            );
            out.gain.linearRampToValueAtTime(0.0001, now + decay + 0.02);
            out.connect(this.master || ctx.destination);

            // Body: the fundamental sine (80%)
            const body = ctx.createOscillator();
            body.type = 'sine';
            body.frequency.setValueAtTime(freq, now);
            const bodyGain = ctx.createGain();
            bodyGain.gain.value = 0.8;
            body.connect(bodyGain);
            bodyGain.connect(out);

            // Mallet edge: one octave-doubled 4th harmonic (20%), gone in ~45% of the decay
            const edge = ctx.createOscillator();
            edge.type = 'sine';
            edge.frequency.setValueAtTime(Math.min(ctx.sampleRate * 0.45, freq * 4), now);
            const edgeGain = ctx.createGain();
            edgeGain.gain.setValueAtTime(0.2, now);
            edgeGain.gain.exponentialRampToValueAtTime(0.0001, now + decay * 0.45);
            edge.connect(edgeGain);
            edgeGain.connect(out);

            body.start(now);
            edge.start(now);
            body.stop(now + decay + 0.04);
            edge.stop(now + decay * 0.5 + 0.04);
          } catch (err) {
            // Ignore a voice that could not be created
          }
        }

        // Paddle: the fullest thock of the three (the player's own strike).
        paddleHit() {
          const freq = this.marimbaNotes(0);
          this.marimbaStep = (this.marimbaStep + 1) % 5;
          this.marimbaHit(freq, 0.5, 0.14);
        }

        // Walls: same marimba, softer and a hair shorter so it sits behind the paddle.
        wallHit() {
          const freq = this.marimbaNotes(0);
          this.marimbaStep = (this.marimbaStep + 1) % 5;
          this.marimbaHit(freq, 0.32, 0.11);
        }

        // Brick that survives a hit: muted thock two steps up the cycle.
        brickDamage() {
          this.marimbaHit(this.marimbaNotes(2), 0.28, 0.09);
        }

        // Brick destroyed: bright thock that climbs a little with the combo.
        brickBreak(combo = 1) {
          const step = Math.min(2, Math.floor(Math.max(0, combo - 1) / 4));
          const freq = this.marimbaNotes(step);
          this.marimbaHit(freq, 0.46, 0.15);
        }
"""
if old_hits not in src:
    raise SystemExit("FAILED (impact hits block not found)")
src = src.replace(old_hits, new_hits, 1)

# ------------------------------------------- 6. mute button = SFX mute toggle
sub_once(
    r"""          sfx\.init\(\);\n          if \(sfx\.muted\) bgm\.stop\(\);\n          else bgm\.tick\(\);\n""",
    """          sfx.init();
          // Sound button now mutes/unmutes the effect sounds only (there is no BGM
          // left); a short blip confirms that sound is back on.
          if (!sfx.muted) sfx.uiClick();
""",
    "mute button",
)

sub_once(
    r'title="Toggle Sound" aria-label="Toggle Sound"',
    'title="Toggle Sound Effects" aria-label="Toggle Sound Effects"',
    "mute labels",
)

# ------------------------------------------------- 7. lifecycle comment only
src = src.replace(
    "      // --- 14. Audio lifecycle: BGM follows the game and the WebView page state ---",
    "      // --- 14. Audio lifecycle: keep the AudioContext awake (no BGM to restart) ---",
    1,
)

with io.open(PATH, "w", encoding="utf-8") as fh:
    fh.write(src)

print("wrote %s (-%d chars)" % (PATH, len(original) - len(src)))
