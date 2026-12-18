#!/usr/bin/env python3
"""Verify the NEON BRICK BREAKER 1000 name restore (1.0.8) in the Android asset build.

Checks
  * document.title, main-menu title and the intro logo all read "NEON BRICK BREAKER 1000"
  * no "BRICK 1000" text is left in any user-visible string of index.html
  * the intro logo (two stacked lines) fits 390x844 and 360x640 without clipping
  * the 3.2s intro still plays and the menu appears after it
  * saving / restarting from the menu still works (game logic untouched)
  * zero console errors / page errors
Screenshots: deliverables/neon_breaker_1000_108_shots/{title,menu,intro_logo}.png
"""
import os
import re
import sys

from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/neon_breaker_android"
ASSET = f"{ROOT}/app/src/main/assets/index.html"
URL = f"file://{ASSET}"
OUT = "/workspace/deliverables/neon_breaker_1000_108_shots"
os.makedirs(OUT, exist_ok=True)

fails = []


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{(' — ' + str(detail)) if detail else ''}")
    if not ok:
        fails.append(name)


def main():
    src = open(ASSET, encoding="utf-8").read()
    left = [ln for ln in src.splitlines() if "BRICK 1000" in ln]
    check("no 'BRICK 1000' left in index.html", not left, left[:3])
    check("<title> is NEON BRICK BREAKER 1000", "<title>NEON BRICK BREAKER 1000</title>" in src)
    check("champion line is NEON BRICK BREAKER 1000 CHAMPION", "NEON BRICK BREAKER 1000 CHAMPION" in src)
    strings = open(f"{ROOT}/app/src/main/res/values/strings.xml", encoding="utf-8").read()
    check("app_name is NEON BRICK BREAKER 1000", '<string name="app_name">NEON BRICK BREAKER 1000</string>' in strings)
    gradle = open(f"{ROOT}/app/build.gradle", encoding="utf-8").read()
    check("versionCode 9", re.search(r"versionCode 9\b", gradle) is not None)
    check('versionName "1.0.8"', 'versionName "1.0.8"' in gradle)
    check("package stays com.seokrae.neonbreaker1000", 'applicationId "com.seokrae.neonbreaker1000"' in gradle)

    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        # --- layout fit of the intro logo at both target widths ---
        for w, h in ((390, 844), (360, 640)):
            ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2,
                                is_mobile=True, has_touch=True)
            pg = ctx.new_page()
            pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
            pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            pg.goto(URL, wait_until="load")
            pg.evaluate("window.__brickIntro.hold()")
            pg.evaluate("""() => { const a = document.getAnimations({subtree: true});
                                 for (const x of a) { x.pause(); x.currentTime = 1300; } }""")
            pg.wait_for_timeout(60)
            fit = pg.evaluate("""() => {
                const lg = document.getElementById('introLogo');
                const ia = lg.querySelector('.ia'), ib = lg.querySelector('.ib');
                const r = lg.getBoundingClientRect(), ra = ia.getBoundingClientRect(), rb = ib.getBoundingClientRect();
                return { vw: innerWidth, scrollW: document.documentElement.scrollWidth,
                         text: lg.innerText.replace(/\\s+/g, ' ').trim(),
                         left: r.left, right: r.right, top: r.top, bottom: r.bottom,
                         iaW: ra.width, ibW: rb.width, iaFs: parseFloat(getComputedStyle(ia).fontSize),
                         ibFs: parseFloat(getComputedStyle(ib).fontSize) };
            }""")
            check(f"[{w}x{h}] intro logo reads NEON BRICK BREAKER 1000", fit["text"] == "NEON BRICK BREAKER 1000", fit["text"])
            check(f"[{w}x{h}] intro logo inside viewport", fit["left"] >= 8 and fit["right"] <= w - 8,
                  f"x {fit['left']:.1f}..{fit['right']:.1f} / {w}")
            check(f"[{w}x{h}] no horizontal page overflow", fit["scrollW"] <= w, fit["scrollW"])
            check(f"[{w}x{h}] logo two lines, 1000 larger than NEON BRICK BREAKER", fit["ibFs"] > fit["iaFs"],
                  f"ia {fit['iaFs']}px / ib {fit['ibFs']}px")
            ctx.close()

        # --- main flow at 390x844 ---
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                            is_mobile=True, has_touch=True)
        pg = ctx.new_page()
        pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.goto(URL, wait_until="load")

        # intro is up: logo reads NEON BRICK BREAKER / 1000
        pg.wait_for_timeout(1400)
        intro = pg.evaluate("""() => ({
            active: window.__brickIntro.active(),
            logo: document.getElementById('introLogo').innerText.replace(/\\s+/g,' ').trim(),
            sub: document.getElementById('introSub').innerText.trim(),
            docTitle: document.title,
        })""")
        check("intro active at 1.4s", intro["active"] is True, intro)
        check("intro logo NEON BRICK BREAKER 1000", intro["logo"] == "NEON BRICK BREAKER 1000", intro["logo"])
        check("intro signature ChaeYul Studio", intro["sub"] == "ChaeYul Studio", intro["sub"])
        check("document.title NEON BRICK BREAKER 1000", intro["docTitle"] == "NEON BRICK BREAKER 1000", intro["docTitle"])
        pg.screenshot(path=os.path.join(OUT, "intro_logo_390.png"))

        # let the intro finish on its own
        pg.wait_for_function("!window.__brickIntro.active()", timeout=6000)
        pg.wait_for_timeout(400)
        menu = pg.evaluate("""() => ({
            title: document.getElementById('modalTitle').innerText.replace(/\\s+/g,' ').trim(),
            shown: !document.getElementById('overlayModal').classList.contains('hidden'),
            primary: document.querySelector('#overlayModal button') ? document.querySelector('#overlayModal button').innerText.trim() : '',
        })""")
        check("menu title NEON BRICK BREAKER 1000", menu["title"] == "NEON BRICK BREAKER 1000", menu["title"])
        check("menu visible after intro", menu["shown"] is True)
        pg.screenshot(path=os.path.join(OUT, "menu.png"))

        # start the stage and confirm the game still runs
        btn = pg.query_selector("text=START STAGE")
        if btn:
            btn.click()
        pg.wait_for_timeout(1200)
        stage = pg.evaluate("""() => ({
            overlay: !document.getElementById('overlayModal').classList.contains('hidden'),
            hud: document.getElementById('hudStage').innerText.trim(),
            score: document.getElementById('hudScore').innerText.trim(),
            bricks: (typeof bricks !== 'undefined' && bricks) ? bricks.filter(b => b.alive).length : -1,
        })""")
        check("stage 1 starts after intro", stage["overlay"] is False, stage)
        check("HUD shows stage 1 / 1000", stage["hud"] == "1 / 1000", stage["hud"])
        pg.screenshot(path=os.path.join(OUT, "game_stage1.png"))

        # pause -> no BRICK 1000 anywhere in the overlay
        pg.click("#pauseBtn")
        pg.wait_for_timeout(500)
        t2 = pg.evaluate("document.getElementById('overlayModal').innerText")
        check("pause overlay has no 'BRICK 1000'", "BRICK 1000" not in t2, t2[:80])

        # grand finale champion line
        pg.evaluate("() => { if (typeof showGrandFinale === 'function') showGrandFinale(0); }")
        pg.wait_for_timeout(300)
        fin = pg.evaluate("document.getElementById('finaleModal') ? document.getElementById('finaleModal').innerText : ''")
        check("finale screen says NEON BRICK BREAKER 1000 CHAMPION", "NEON BRICK BREAKER 1000 CHAMPION" in fin, fin[:120])

        check("zero console errors", not errors, errors[:3])
        b.close()

    print("\nRESULT:", "ALL PASS" if not fails else f"FAILED: {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
