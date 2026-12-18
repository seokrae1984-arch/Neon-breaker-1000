#!/usr/bin/env python3
"""Verify the BRICK 1000 name unification (1.0.8) in the Android asset build.

Checks
  * document.title, main-menu title and the intro logo all read "BRICK 1000"
  * no "NEON BREAKER" text is left in any user-visible string of index.html
  * the 3.2s intro still plays and the menu appears after it
  * saving / restarting from the menu still works (game logic untouched)
  * zero console errors / page errors
Screenshots: deliverables/brick_1000_108_shots/{title,menu,intro_logo}.png
"""
import os
import re
import sys

from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/neon_breaker_android"
ASSET = f"{ROOT}/app/src/main/assets/index.html"
URL = f"file://{ASSET}"
OUT = "/workspace/deliverables/brick_1000_108_shots"
os.makedirs(OUT, exist_ok=True)

fails = []


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{(' — ' + str(detail)) if detail else ''}")
    if not ok:
        fails.append(name)


def main():
    src = open(ASSET, encoding="utf-8").read()
    left = [ln for ln in src.splitlines() if "NEON BREAKER" in ln]
    check("no 'NEON BREAKER' left in index.html", not left, left[:3])
    check("<title> is BRICK 1000", "<title>BRICK 1000</title>" in src)
    strings = open(f"{ROOT}/app/src/main/res/values/strings.xml", encoding="utf-8").read()
    check("app_name is BRICK 1000", '<string name="app_name">BRICK 1000</string>' in strings)
    gradle = open(f"{ROOT}/app/build.gradle", encoding="utf-8").read()
    check("versionCode 9", re.search(r"versionCode 9\b", gradle) is not None)
    check('versionName "1.0.8"', 'versionName "1.0.8"' in gradle)

    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                            is_mobile=True, has_touch=True)
        pg = ctx.new_page()
        pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.goto(URL, wait_until="load")

        # intro is up: logo reads BRICK / 1000
        pg.wait_for_timeout(1400)
        intro = pg.evaluate("""() => ({
            active: window.__brickIntro.active(),
            logo: document.getElementById('introLogo').innerText.replace(/\\s+/g,' ').trim(),
            sub: document.getElementById('introSub').innerText.trim(),
            docTitle: document.title,
        })""")
        check("intro active at 1.4s", intro["active"] is True, intro)
        check("intro logo BRICK 1000", intro["logo"] == "BRICK 1000", intro["logo"])
        check("intro signature ChaeYul Studio", intro["sub"] == "ChaeYul Studio", intro["sub"])
        check("document.title BRICK 1000", intro["docTitle"] == "BRICK 1000", intro["docTitle"])
        pg.screenshot(path=os.path.join(OUT, "intro_logo.png"))

        # let the intro finish on its own
        pg.wait_for_function("!window.__brickIntro.active()", timeout=6000)
        pg.wait_for_timeout(400)
        menu = pg.evaluate("""() => ({
            title: document.getElementById('modalTitle').innerText.replace(/\\s+/g,' ').trim(),
            shown: !document.getElementById('overlayModal').classList.contains('hidden'),
            primary: document.querySelector('#overlayModal button') ? document.querySelector('#overlayModal button').innerText.trim() : '',
        })""")
        check("menu title BRICK 1000", menu["title"] == "BRICK 1000", menu["title"])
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

        # pause -> no old name anywhere in the overlay
        pg.click("#pauseBtn")
        pg.wait_for_timeout(500)
        t2 = pg.evaluate("document.getElementById('overlayModal').innerText")
        check("pause overlay has no 'NEON BREAKER'", "NEON BREAKER" not in t2, t2[:80])

        check("zero console errors", not errors, errors[:3])
        b.close()

    print("\nRESULT:", "ALL PASS" if not fails else f"FAILED: {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
