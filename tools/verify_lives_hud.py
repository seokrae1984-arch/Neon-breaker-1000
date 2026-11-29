#!/usr/bin/env python3
"""Verification for the compact lives badge in the top HUD.

Runs three independent checks on the generated Android asset:
  1. JS syntax: parse every inline <script> with esprima (ES parser).
  2. Markup: #hudLives holds one heart icon plus a #hudLivesCount span, no repeated hearts.
  3. Behaviour: execute the real updateHUD() body (copied verbatim out of the
     asset) inside the Duktape JS engine with a minimal DOM stub, for
     lives = 0, 1, 3, 5, 10, and read back what the badge would display.

Usage:  python3 tools/verify_lives_hud.py [path/to/index.html]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import esprima
import dukpy
from lxml import html as lxml_html

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TARGET = ROOT / "app" / "src" / "main" / "assets" / "index.html"

LIVES = [0, 1, 3, 5, 10]


def inline_scripts(doc: str) -> list[str]:
    return re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", doc, re.S)


def check_syntax(scripts: list[str]) -> None:
    print("[1] JS syntax")
    for i, src in enumerate(scripts):
        esprima.parseScript(src)
        print(f"    inline script #{i + 1}: OK ({len(src):,} chars, ESM-free script)")


def check_markup(doc: str) -> None:
    print("[2] HUD markup")
    tree = lxml_html.fromstring(doc)
    badges = tree.xpath('//div[@id="hudLives"]')
    assert len(badges) == 1, f"expected exactly one #hudLives, found {len(badges)}"
    badge = badges[0]

    icons = badge.xpath('.//span[contains(concat(" ", normalize-space(@class), " "), " lives-icon ")]')
    counts = badge.xpath('.//span[@id="hudLivesCount"]')
    assert len(icons) == 1, f"expected one .lives-icon, found {len(icons)}"
    assert len(counts) == 1, f"expected one #hudLivesCount, found {len(counts)}"

    body_text = "".join(badge.itertext()).strip()
    assert "❤️" in body_text, "heart icon missing"
    assert body_text.count("❤️") == 1, f"heart is repeated in the HUD: {body_text!r}"
    assert re.search(r"×\s*\d+", body_text), f"missing xN count text: {body_text!r}"
    assert counts[0].text_content().strip().startswith("×"), "count span should start with ×"

    # the old repeat rendering must be gone from the live code
    assert "'.repeat(" not in doc.replace('"', "'"), "old heart-repeat rendering still present"

    print(f"    badge text = {body_text!r}")
    print(f"    icon span  = {icons[0].text_content().strip()!r}, count span = {counts[0].text_content().strip()!r}")
    print("    no repeated-heart markup remains")


def extract_update_hud(doc: str) -> str:
    start = doc.index("function updateHUD(")
    brace = doc.index("{", start)
    depth = 0
    for i in range(brace, len(doc)):
        if doc[i] == "{":
            depth += 1
        elif doc[i] == "}":
            depth -= 1
            if depth == 0:
                return doc[start:i + 1]
    raise AssertionError("could not find the end of updateHUD()")


HARNESS = r"""
var __els = {};
function __el(id) {
  var el = {
    id: id, textContent: '', attrs: {}, _cls: {},
    setAttribute: function (k, v) { this.attrs[k] = String(v); },
    getAttribute: function (k) { return this.attrs[k]; },
    classList: {
      toggle: function (c, on) { if (on) { el._cls[c] = true; } else { delete el._cls[c]; } },
      add: function (c) { el._cls[c] = true; },
      remove: function (c) { delete el._cls[c]; },
      contains: function (c) { return !!el._cls[c]; }
    },
    hasClass: function (c) { return !!el._cls[c]; }
  };
  __els[id] = el;
  return el;
}
var document = { getElementById: function (id) { return __els[id] || null; } };
var hudStage = __el('hudStage');
var hudScore = __el('hudScore');
var hudBest = __el('hudBest');
var hudLives = __el('hudLives');
var hudLivesCount = __el('hudLivesCount');
var stageThemeLabel = __el('stageThemeLabel');
var currentStage = 1, score = 0;
var saveData = { bestScore: 0 };
function getStageThemeName(s) { return 'NEON'; }
function refreshPointLabels() {}
var lives = 3;

__UPDATE_HUD__

var results = [];
[SAMPLE_LIVES].forEach(function (n) {
  lives = n;
  updateHUD();
  results.push({
    lives: n,
    icon: '\u2764\uFE0F',
    count: hudLivesCount.textContent,
    empty: hudLives.hasClass('is-empty'),
    aria: hudLives.getAttribute('aria-label'),
    rendered: '\u2764\uFE0F ' + hudLivesCount.textContent
  });
});
JSON.stringify(results);
"""


def check_behaviour(doc: str) -> None:
    print("[3] Rendering behaviour (real updateHUD body, lives = 0,1,3,5,10)")
    fn_src = extract_update_hud(doc)
    js = (
        HARNESS.replace("__UPDATE_HUD__", fn_src)
        .replace("[SAMPLE_LIVES]", "[" + ",".join(str(n) for n in LIVES) + "]")
    )
    import json

    rows = json.loads(dukpy.evaljs(js))
    for row in rows:
        want = f"×{row['lives']}"
        assert row["count"] == want, f"lives={row['lives']}: count {row['count']!r} != {want!r}"
        if row["lives"] == 0:
            assert row["empty"], "lives=0 should get the dimmed .is-empty state"
        else:
            assert not row["empty"], f"lives={row['lives']} should not be dimmed"
        print(
            f"    lives={row['lives']:<2} -> {row['rendered']:<7} "
            f"dimmed={'yes' if row['empty'] else 'no ':<3} aria={row['aria']!r}"
        )
    print("    all values match the ❤️ ×N format")


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_TARGET
    doc = target.read_text(encoding="utf-8")
    print(f"target: {target}  ({len(doc):,} bytes)\n")
    check_syntax(inline_scripts(doc))
    check_markup(doc)
    check_behaviour(doc)
    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
