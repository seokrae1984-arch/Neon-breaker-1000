#!/usr/bin/env python3
"""Capture the NEON BREAKER 1000 · ChaeYul Studio intro timeline (3.2s) and verify it.

Checks
  * fresh load: the splash dismisses itself at ~3.2s (INTRO_HOLD_MS 2900 + 300 fade)
  * the game loop (requestAnimationFrame) does NOT run while the splash is up,
    and starts once the splash fades
  * tap / key skip the splash immediately and never start a stage by accident
  * zero console errors / page errors
Shots (WAAPI-frozen beats)
  intro_t0.35_ball_in, intro_t0.48_impact, intro_t0.56_explosion,
  intro_t0.62_explosion_logo, intro_t0.76_logo_3d, intro_t1.30_logo,
  intro_t1.75_studio_sweep, intro_t2.20_sparks,
  plus real-time intro_realtime_fade_3020, menu_after_intro, game_started_after_intro
"""
import os
import sys
from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/neon_breaker_android"
URL = f"file://{ROOT}/app/src/main/assets/index.html"
OUT = "/workspace/deliverables/neon_breaker_1000_108_shots"
os.makedirs(OUT, exist_ok=True)

RAF_COUNTER = """
(() => {
  const orig = window.requestAnimationFrame.bind(window);
  window.__rafCount = 0;
  window.requestAnimationFrame = (cb) => orig((ts) => { window.__rafCount++; cb(ts); });
})();
"""

def main():
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                            is_mobile=True, has_touch=True)

        # ---------- 1) natural timeline on a clean load ----------
        pg = ctx.new_page()
        pg.add_init_script(RAF_COUNTER)
        pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.goto(URL, wait_until="load")
        t_load = pg.evaluate("performance.now()")
        # rAF count while the splash is fully up (sample during the first 2.5s)
        pg.wait_for_timeout(1200)
        raf_during_a = pg.evaluate("window.__rafCount")
        pg.wait_for_timeout(1200)
        raf_during_b = pg.evaluate("window.__rafCount")
        active_mid = pg.evaluate("window.__brickIntro.active()")
        # real-time capture of the fade-out (hold starts at 2.9s, fade lasts 0.3s)
        pg.wait_for_function("performance.now() - window.__brickIntro.mark().start >= 3020", timeout=3000)
        fade_op = pg.evaluate("getComputedStyle(document.getElementById('intro')).opacity")
        pg.screenshot(path=os.path.join(OUT, "intro_realtime_fade_3020.png"))
        print(f"[natural] fade opacity at ~3020ms: {fade_op}")
        # wait for the splash to finish on its own
        gone_at = None
        for _ in range(600):
            if pg.evaluate("!window.__brickIntro.active() && document.getElementById('intro').classList.contains('done')"):
                gone_at = pg.evaluate("performance.now()")
                break
            pg.wait_for_timeout(10)
        mark = pg.evaluate("window.__brickIntro.mark()")
        pg.wait_for_timeout(400)
        raf_after = pg.evaluate("window.__rafCount")
        print(f"[natural] load@ {t_load:.0f}ms  active@2.4s={active_mid}")
        print(f"          intro done (class) at performance.now = {gone_at:.0f}ms  -> {gone_at - mark['start']:.0f}ms after start")
        print(f"          mark.start={mark['start']:.0f}  mark.end={mark['end']:.0f}  (dur {mark['end']-mark['start']:.0f}ms)")
        print(f"          rAF callbacks during splash: {raf_during_a} -> {raf_during_b} (want 0); after splash over 400ms: {raf_after - raf_during_b}")
        menu_visible = pg.evaluate("""() => {
            const m = document.getElementById('overlayModal');
            return { overlayShown: !m.classList.contains('hidden'),
                     title: document.getElementById('modalTitle').textContent.trim(),
                     primary: document.getElementById('primaryActionBtn').textContent.trim() };
        }""")
        print("          menu after intro:", menu_visible)
        pg.screenshot(path=os.path.join(OUT, "menu_after_intro.png"))
        pg.close()

        # ---------- 2) frozen beats (WAAPI pause) ----------
        page = ctx.new_page()
        page.add_init_script(RAF_COUNTER)
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.goto(URL, wait_until="load")
        page.evaluate("window.__brickIntro.hold()")   # keep the splash up; we drive its clock

        def freeze(ms):
            n = page.evaluate("""(ms) => {
                const anims = document.getAnimations({subtree: true});
                for (const a of anims) { a.pause(); a.currentTime = ms; }
                return anims.length;
            }""", ms)
            page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
            return n

        beats = [
            (350, "intro_t0.35_ball_in"),
            (480, "intro_t0.48_impact"),
            (560, "intro_t0.56_explosion"),
            (620, "intro_t0.62_explosion_logo"),
            (760, "intro_t0.76_logo_3d"),
            (1300, "intro_t1.30_logo"),
            (1750, "intro_t1.75_studio_sweep"),
            (2200, "intro_t2.20_sparks"),
        ]
        for ms, name in beats:
            n = freeze(ms)
            page.screenshot(path=os.path.join(OUT, name + ".png"))
            print(f"[beat] {name}: t={ms}ms, animations={n}")

        freeze(1850)
        info = page.evaluate("""() => {
            const sub = document.querySelector('.intro-sub');
            const af = getComputedStyle(sub, '::after');
            const cs = getComputedStyle(sub);
            const lg = getComputedStyle(document.querySelector('.intro-logo'));
            return { subOpacity: cs.opacity, sweepOpacity: af.opacity, sweepBg: af.backgroundPosition,
                     logoTransform: lg.transform, shards: document.querySelectorAll('.ish').length,
                     bricks: document.querySelectorAll('.ibk').length };
        }""")
        print("[check @1850ms]", info)
        page.close()

        # ---------- 3) tap skip ----------
        pg = ctx.new_page()
        pg.add_init_script(RAF_COUNTER)
        pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.goto(URL, wait_until="load")
        pg.wait_for_timeout(500)
        t0 = pg.evaluate("performance.now()")
        pg.mouse.click(195, 400)
        pg.wait_for_function("document.getElementById('intro').classList.contains('done')", timeout=2000)
        t1 = pg.evaluate("performance.now()")
        state = pg.evaluate("""() => ({
            overlayShown: !document.getElementById('overlayModal').classList.contains('hidden'),
            title: document.getElementById('modalTitle').textContent.trim(),
            raf: window.__rafCount
        })""")
        print(f"[tap skip] removed in {t1 - t0:.0f}ms after tap (want <= ~200ms); state={state}")
        pg.close()

        # ---------- 4) Space key skip must not also start the stage ----------
        pg = ctx.new_page()
        pg.add_init_script(RAF_COUNTER)
        pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.goto(URL, wait_until="load")
        pg.wait_for_timeout(500)
        pg.keyboard.press("Space")
        pg.wait_for_timeout(400)
        state = pg.evaluate("""() => ({
            introDone: document.getElementById('intro').classList.contains('done'),
            overlayShown: !document.getElementById('overlayModal').classList.contains('hidden'),
            title: document.getElementById('modalTitle').textContent.trim(),
            primary: document.getElementById('primaryActionBtn').textContent.trim()
        })""")
        print("[space skip]", state)
        pg.close()

        # ---------- 5) start stage after intro (game still works) ----------
        pg = ctx.new_page()
        pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.goto(URL, wait_until="load")
        pg.wait_for_function("document.getElementById('intro').classList.contains('done')", timeout=6000)
        pg.click("#primaryActionBtn")
        pg.wait_for_timeout(700)
        state = pg.evaluate("""() => ({
            overlayShown: !document.getElementById('overlayModal').classList.contains('hidden'),
            score: document.getElementById('hudScore').textContent.trim(),
            stage: document.getElementById('hudStage').textContent.trim()
        })""")
        pg.screenshot(path=os.path.join(OUT, "game_started_after_intro.png"))
        print("[start stage after intro]", state)
        pg.close()

        b.close()

    print("[console errors]", len(errors))
    for e in errors:
        print("   ", e)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
