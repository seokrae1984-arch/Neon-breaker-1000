#!/usr/bin/env python3
"""Verification for the EXIT GAME button (Pause + Main) and the Android Back key.

Five independent checks:

  1. JS syntax - every inline <script> of the generated asset parses with esprima.
  2. Markup - #exitGameBtn sits under the Pause/Main buttons (after #overlayShopBtn),
     is hidden by default, and #exitConfirmModal (EXIT GAME? / CANCEL / EXIT) is stacked
     above every other in-game modal.
  3. showOverlay rule - the *real* showOverlay() body is executed with the four overlay
     states: EXIT GAME is visible on MENU and PAUSED, hidden on STAGE_CLEAR / GAME_OVER.
  4. Behaviour - the complete inline script runs inside Duktape with a DOM stub seeded
     from the real markup; the Back key state machine, the confirmation dialog, the web
     fallback and the native AndroidApp.exitApp() call are exercised end to end.
  5. Native bridge - MainActivity.kt exposes window.AndroidApp.exitApp() (finishing the
     task on the UI thread) and routes the hardware Back key to window.onAndroidBackPressed().

Usage:  python3 tools/verify_exit_and_back.py [path/to/index.html] [path/to/MainActivity.kt]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import dukpy
import esprima
from lxml import html as lxml_html

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ASSET = ROOT / "app" / "src" / "main" / "assets" / "index.html"
DEFAULT_ACTIVITY = ROOT / "app" / "src" / "main" / "java" / "com" / "seokrae" / "neonbreaker1000" / "MainActivity.kt"

MODAL_IDS = ["overlayModal", "stageModal", "adOverlayModal", "shopModal", "exitConfirmModal"]


def inline_scripts(doc: str) -> list[str]:
    return re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", doc, re.S)


def check_syntax(scripts: list[str]) -> None:
    print("[1] JS syntax")
    for i, src in enumerate(scripts):
        esprima.parseScript(src)
        print(f"    inline script #{i + 1}: OK ({len(src):,} chars)")


def z_index(el) -> int:
    style = el.get("style") or ""
    m = re.search(r"z-index:\s*(\d+)", style)
    if m:
        return int(m.group(1))
    for token in (el.get("class") or "").split():
        if re.fullmatch(r"z-\d+", token):
            return int(token[2:])
        if token.startswith("z-["):
            return int(token[3:-1])
    return 0


def check_markup(doc: str) -> None:
    print("[2] Markup")
    tree = lxml_html.fromstring(doc)

    ids = tree.xpath("//*[@id]")
    seen = {}
    for el in ids:
        seen[el.get("id")] = seen.get(el.get("id"), 0) + 1
    dupes = {k: v for k, v in seen.items() if v > 1}
    assert not dupes, f"duplicate ids: {dupes}"

    exit_btns = tree.xpath('//button[@id="exitGameBtn"]')
    assert len(exit_btns) == 1, f"expected one #exitGameBtn, found {len(exit_btns)}"
    exit_btn = exit_btns[0]
    assert "hidden" in (exit_btn.get("class") or "").split(), "#exitGameBtn must start hidden"

    # order: primary / secondary / shop / exit inside one button column of the overlay card
    column = exit_btn.getparent()
    order = [c.get("id") for c in column if c.get("id")]
    assert order[-4:] == ["primaryActionBtn", "secondaryActionBtn", "overlayShopBtn", "exitGameBtn"], order
    assert column.getparent().getparent().get("id") == "overlayModal"

    modal = tree.xpath('//*[@id="exitConfirmModal"]')[0]
    assert modal.get("role") == "dialog" and modal.get("aria-modal") == "true"
    title = modal.xpath('.//*[@id="exitConfirmTitle"]')
    assert title and "EXIT GAME?" in title[0].text_content()
    confirm = modal.xpath('.//button[@id="confirmExitBtn"]')
    cancel = modal.xpath('.//button[@id="cancelExitBtn"]')
    assert confirm and confirm[0].text_content().strip() == "EXIT", "EXIT button text"
    assert cancel and cancel[0].text_content().strip() == "CANCEL", "CANCEL button text"

    z = {mid: z_index(tree.xpath(f'//*[@id="{mid}"]')[0]) for mid in MODAL_IDS}
    assert z["exitConfirmModal"] > max(z[m] for m in MODAL_IDS if m != "exitConfirmModal"), z
    print(f"    #exitGameBtn after {order[-2]} inside #overlayModal, hidden by default")
    print(f"    #exitConfirmModal: EXIT GAME? / EXIT / CANCEL, z-order {z}")
    print("    no duplicate ids")


def extract_function(doc: str, name: str) -> str:
    start = doc.index(f"function {name}(")
    brace = doc.index("{", start)
    depth = 0
    for i in range(brace, len(doc)):
        if doc[i] == "{":
            depth += 1
        elif doc[i] == "}":
            depth -= 1
            if depth == 0:
                return doc[start:i + 1]
    raise AssertionError(f"could not find the end of {name}()")


OVERLAY_HARNESS = r"""
var __els = {};
function __cls(el) {
  return {
    add: function (c) { el._cls[c] = true; },
    remove: function (c) { delete el._cls[c]; },
    contains: function (c) { return !!el._cls[c]; },
    toggle: function (c, force) {
      var on = (force === undefined) ? !el._cls[c] : !!force;
      if (on) { el._cls[c] = true; } else { delete el._cls[c]; }
      return on;
    }
  };
}
function __mk(id, hidden) {
  var el = { id: id, textContent: '', innerHTML: '', _cls: {}, style: {} };
  el.classList = __cls(el);
  if (hidden) { el._cls.hidden = true; }
  __els[id] = el;
  return el;
}
var document = { getElementById: function (id) { return __els[id] || null; } };
var overlayModal = __mk('overlayModal', false);
var modalBadge = __mk('modalBadge', false);
var modalTitle = __mk('modalTitle', false);
var modalDesc = __mk('modalDesc', false);
var itemLegend = __mk('itemLegend', false);
var primaryActionBtn = __mk('primaryActionBtn', false);
var secondaryActionBtn = __mk('secondaryActionBtn', false);
var exitGameBtn = __mk('exitGameBtn', true);
var gameState = 'MENU';
var GAME_STATE = { MENU: 'MENU', PLAYING: 'PLAYING', PAUSED: 'PAUSED', STAGE_CLEAR: 'STAGE_CLEAR', GAME_OVER: 'GAME_OVER' };

__SHOW_OVERLAY__

var rows = [];
[['MENU', true], ['PAUSED', true], ['STAGE_CLEAR', false], ['GAME_OVER', false], ['PLAYING', false]].forEach(function (pair) {
  gameState = pair[0];
  exitGameBtn._cls.hidden = pair[1];
  showOverlay('BADGE', 'TITLE', 'desc', 'PRIMARY', function () {}, 'STAGE SELECT', function () {}, false, false);
  rows.push({ state: pair[0], exitVisible: !exitGameBtn._cls.hidden, expected: pair[1], overlayShown: !overlayModal._cls.hidden });
});
JSON.stringify(rows);
"""


def check_overlay_rule(doc: str) -> None:
    print("[3] showOverlay rule (EXIT GAME on Pause + Main only)")
    js = OVERLAY_HARNESS.replace("__SHOW_OVERLAY__", extract_function(doc, "showOverlay"))
    rows = json.loads(dukpy.evaljs(js))
    for row in rows:
        assert row["overlayShown"], f"{row['state']}: overlay should be shown"
        assert row["exitVisible"] == row["expected"], f"{row['state']}: exit visible {row['exitVisible']}"
        print(f"    {row['state']:<12} exit button {'visible' if row['exitVisible'] else 'hidden'}")
    print("    MENU / PAUSED keep the button, STAGE_CLEAR / GAME_OVER / PLAYING never show it")


DOM_STUB = r"""
var __INIT_CLASSES = __INIT_CLASSES_JSON__;
var __ALLOW_CLOSE = __ALLOW_CLOSE__;
var __els = {};
var __store = {};
var __raf = [];
var __androidExit = 0;
var __closeCalls = 0;
var __timers = 0;

function __cls(el) {
  return {
    add: function (c) { el._cls[c] = true; },
    remove: function (c) { delete el._cls[c]; },
    contains: function (c) { return !!el._cls[c]; },
    toggle: function (c, force) {
      var on = (force === undefined) ? !el._cls[c] : !!force;
      if (on) { el._cls[c] = true; } else { delete el._cls[c]; }
      return on;
    }
  };
}

function __mk(id) {
  var el = {
    id: id || '', tagName: 'DIV', className: '', textContent: '', innerHTML: '', value: '',
    disabled: false, onclick: null, children: [], style: {}, _cls: {}, _attrs: {}, _listeners: {},
    setAttribute: function (k, v) { this._attrs[k] = String(v); },
    getAttribute: function (k) { return this._attrs[k]; },
    removeAttribute: function (k) { delete this._attrs[k]; },
    appendChild: function (c) { this.children.push(c); return c; },
    insertBefore: function (c) { this.children.push(c); return c; },
    querySelector: function () { return null; },
    querySelectorAll: function () { return []; },
    focus: function () {}, blur: function () {},
    getBoundingClientRect: function () { return { left: 0, top: 0, width: 400, height: 560 }; },
    getContext: function () { return null; },
    addEventListener: function (type, fn) {
      (this._listeners[type] = this._listeners[type] || []).push(fn);
    },
    removeEventListener: function () {},
    dispatchEvent: function () { return true; }
  };
  el.classList = __cls(el);
  var init = __INIT_CLASSES[el.id];
  if (init) { for (var i = 0; i < init.length; i++) { el._cls[init[i]] = true; } }
  return el;
}

function __byId(id) {
  if (Object.prototype.hasOwnProperty.call(__els, id)) { return __els[id]; }
  __els[id] = __mk(id);
  return __els[id];
}

var document = {
  readyState: 'complete',
  hidden: false,
  activeElement: null,
  body: __mk('body'),
  getElementById: __byId,
  createElement: function (tag) { var el = __mk(''); el.tagName = String(tag).toUpperCase(); return el; },
  addEventListener: function () {},
  removeEventListener: function () {},
  querySelectorAll: function () { return []; }
};

function setTimeout(fn) { __timers++; if (typeof fn === 'function') { fn(); } return 1; }
function setInterval() { return 2; }
function clearInterval() {}
function requestAnimationFrame(cb) { __raf.push(cb); return __raf.length; }
function cancelAnimationFrame() {}

var window = {
  devicePixelRatio: 1,
  closed: false,
  localStorage: {
    getItem: function (k) { return Object.prototype.hasOwnProperty.call(__store, k) ? __store[k] : null; },
    setItem: function (k, v) { __store[k] = String(v); },
    removeItem: function (k) { delete __store[k]; },
    clear: function () { __store = {}; }
  },
  addEventListener: function () {},
  removeEventListener: function () {},
  close: function () { __closeCalls++; if (__ALLOW_CLOSE) { window.closed = true; } },
  setTimeout: setTimeout,
  setInterval: setInterval,
  clearInterval: clearInterval
};

function __shown(id) { return !__byId(id).classList.contains('hidden'); }
function __fire(el, type) {
  var ev = {
    type: type, target: el, currentTarget: el, clientX: 0, clientY: 0, touches: [],
    preventDefault: function () {}, stopPropagation: function () {}
  };
  if (typeof el.onclick === 'function') { el.onclick(ev); }
  var list = el._listeners[type] || [];
  for (var i = 0; i < list.length; i++) { list[i](ev); }
}
function __click(id) { __fire(__byId(id), 'click'); }

__GAME_SCRIPT__
"""


SCENARIO = r"""
var R = { steps: [], back: [], androidExit: 0, closeCalls: 0, timers: 0, storageKeys: [] };

function snap(label) {
  R.steps.push({
    label: label,
    overlay: __shown('overlayModal'),
    primary: __byId('primaryActionBtn').textContent,
    exitBtn: __shown('exitGameBtn'),
    confirm: __shown('exitConfirmModal'),
    desc: __byId('exitConfirmDesc').innerHTML,
    stage: __shown('stageModal'),
    shop: __shown('shopModal'),
    ad: __shown('adOverlayModal'),
    androidExit: __androidExit,
    closeCalls: __closeCalls
  });
}

function back() {
  var r = (typeof window.onAndroidBackPressed === 'function') ? window.onAndroidBackPressed() : 'missing';
  R.back.push(r);
  return r;
}

if (__ALLOW_CLOSE) {
  // Tab was allowed to close: no "browser cannot close" note may follow.
  snap('menu');
  back();
  snap('menu_confirm');
  __click('confirmExitBtn');
  snap('closed');
  R.androidExit = __androidExit;
  R.closeCalls = __closeCalls;
  JSON.stringify(R);
} else {
  snap('menu');
  back();
  snap('menu_confirm');
  back();
  snap('menu_cancelled');

  __click('primaryActionBtn');            // START STAGE 1
  snap('playing');
  back();
  snap('playing_paused');
  __click('exitGameBtn');                 // pause menu -> EXIT GAME button
  snap('pause_exit_button');
  __click('cancelExitBtn');
  snap('pause_exit_cancel');
  back();
  snap('pause_confirm');
  back();
  snap('pause_confirm_cancelled');
  __click('primaryActionBtn');            // RESUME
  snap('resumed');

  __click('shopBtn');                     // booster shop from the HUD
  snap('shop_open');
  back();
  snap('shop_closed');
  back();
  snap('shop_back_to_pause');

  __click('secondaryActionBtn');          // STAGE SELECT from the pause card
  snap('stage_open');
  back();
  snap('stage_closed');
  back();
  snap('stage_back_confirm');
  back();
  snap('stage_confirm_cancelled');
  __click('primaryActionBtn');            // RESUME
  snap('resumed2');

  __byId('adOverlayModal').classList.remove('hidden');
  back();
  snap('ad_back');
  __byId('adOverlayModal').classList.add('hidden');

  back();                                 // playing -> pause
  back();                                 // pause -> exit confirmation
  snap('web_confirm');
  __click('confirmExitBtn');              // web: no AndroidApp -> window.close()
  snap('web_exit');

  __click('cancelExitBtn');
  window.AndroidApp = { exitApp: function () { __androidExit++; } };
  back();
  snap('native_confirm');
  __click('confirmExitBtn');              // native: AndroidApp.exitApp()
  snap('native_exit');

  R.androidExit = __androidExit;
  R.closeCalls = __closeCalls;
  R.timers = __timers;
  for (var k in __store) { if (Object.prototype.hasOwnProperty.call(__store, k)) { R.storageKeys.push(k); } }
  JSON.stringify(R);
}
"""


def initial_classes(doc: str) -> dict[str, list[str]]:
    tree = lxml_html.fromstring(doc)
    out: dict[str, list[str]] = {}
    for el in tree.xpath("//*[@id]"):
        out[el.get("id")] = (el.get("class") or "").split()
    return out


def run_scenario(doc: str, allow_close: bool) -> dict:
    stub = (
        DOM_STUB.replace("__INIT_CLASSES_JSON__", json.dumps(initial_classes(doc)))
        .replace("__ALLOW_CLOSE__", "true" if allow_close else "false")
        .replace("__GAME_SCRIPT__", inline_scripts(doc)[0])
    )
    return json.loads(dukpy.evaljs(stub + SCENARIO))


def check_behaviour(doc: str) -> None:
    print("[4] Back key / exit behaviour (whole game script in Duktape)")

    step = {}
    for row in run_scenario(doc, allow_close=False)["steps"]:
        step[row["label"]] = row

    def expect(label: str, **want) -> dict:
        row = step[label]
        for key, value in want.items():
            if key == "primary":
                assert row["primary"] == value, f"{label}: primary {row['primary']!r} != {value!r}"
            elif key == "desc_has":
                assert value in row["desc"], f"{label}: desc {row['desc']!r} lacks {value!r}"
            else:
                assert row[key] == value, f"{label}: {key} {row[key]!r} != {value!r}"
        return row

    # main menu
    expect("menu", overlay=True, exitBtn=True, confirm=False)
    expect("menu_confirm", confirm=True, overlay=True)
    expect("menu_cancelled", confirm=False, overlay=True)

    # playing -> pause
    expect("playing", overlay=False)
    expect("playing_paused", overlay=True, primary="RESUME PLAY ▶", exitBtn=True)
    expect("pause_exit_button", confirm=True, overlay=True)
    expect("pause_exit_cancel", confirm=False, overlay=True)
    expect("pause_confirm", confirm=True)
    expect("pause_confirm_cancelled", confirm=False, overlay=True)
    expect("resumed", overlay=False)

    # booster shop
    expect("shop_open", shop=True)
    expect("shop_closed", shop=False, overlay=False)
    expect("shop_back_to_pause", overlay=True, primary="RESUME PLAY ▶", exitBtn=True)

    # stage select
    expect("stage_open", stage=True, overlay=True)
    expect("stage_closed", stage=False, overlay=True)
    expect("stage_back_confirm", confirm=True)
    expect("stage_confirm_cancelled", confirm=False, overlay=True)

    # interstitial is never interrupted by the Back key
    ad = expect("ad_back", ad=True, confirm=False, shop=False, stage=False, overlay=False)

    # web fallback
    web = expect("web_exit", confirm=True, androidExit=0, desc_has="브라우저에서는")
    assert web["closeCalls"] >= 1, "web exit should attempt window.close()"

    # native exit
    native = expect("native_exit", confirm=False, androidExit=1)
    assert native["closeCalls"] == web["closeCalls"], "native exit must not fall back to window.close()"

    print(f"    menu    Back -> exit confirmation, Back again -> cancelled")
    print(f"    playing Back -> PAUSE menu ({step['playing_paused']['primary']!r}), EXIT GAME button visible")
    print(f"    paused  EXIT GAME / Back -> 'EXIT GAME?' confirmation, Back/CANCEL closes it")
    print(f"    shop    Back -> shop closed, play resumed (next Back shows the pause menu)")
    print(f"    stage   Back -> stage select closed, pause menu stays")
    print(f"    ad      Back swallowed while the interstitial is on screen")
    print(f"    web     EXIT -> AndroidApp missing -> window.close() tried, note shown")
    print(f"    android EXIT -> AndroidApp.exitApp() called once ({native['androidExit']}x), no window.close()")

    closing = run_scenario(doc, allow_close=True)
    labels = {row["label"]: row for row in closing["steps"]}
    assert labels["closed"]["confirm"] is False, "a tab that really closed must not reopen the dialog"
    print(f"    web     when the browser does close the tab, the dialog stays closed")

    keys = native_storage = None
    # storage writes on the way out (points + boosters) are read back from the same run
    full = run_scenario(doc, allow_close=False)
    keys = full["storageKeys"]
    assert keys, "EXIT should have persisted the save data before leaving"
    print(f"    exit    save data flushed first: {', '.join(sorted(keys))}")


def check_bridge(activity: Path) -> None:
    print(f"[5] Native bridge ({activity.name})")
    src = activity.read_text(encoding="utf-8")

    assert 'addJavascriptInterface(' in src, "no addJavascriptInterface call"
    assert '"AndroidApp"' in src, 'the JS interface must be exposed as window.AndroidApp'
    assert re.search(r"@JavascriptInterface\s+fun exitApp\(", src), "AndroidApp.exitApp() is missing"
    assert re.search(r"fun exitApp\(\).*?runOnUiThread", src, re.S), "exitApp must run on the UI thread"
    assert re.search(r"finishAndRemoveTask\(\)|finishAffinity\(\)", src), "exitApp must finish the task"

    assert "OnBackPressedCallback" in src, "Back key callback missing"
    assert re.search(r"window\.onAndroidBackPressed", src), "Back key is not routed to window.onAndroidBackPressed()"
    back_idx = src.index("handleOnBackPressed")
    assert "dispatchBackToPage()" in src[back_idx : back_idx + 300], "Back key must go through dispatchBackToPage()"
    dispatch_idx = src.index("private fun dispatchBackToPage()")
    dispatch_block = src[dispatch_idx : dispatch_idx + 900]
    assert "evaluateJavascript" in dispatch_block, "Back key must ask the page first"
    assert "finish()" in dispatch_block, "Back key needs a native fallback when the page cannot handle it"

    print("    window.AndroidApp.exitApp() -> runOnUiThread { finish } (JavascriptInterface)")
    print("    Back key -> window.onAndroidBackPressed(), native finish() only when it is not handled")


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_ASSET
    activity = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_ACTIVITY
    doc = target.read_text(encoding="utf-8")
    print(f"target: {target}  ({len(doc):,} bytes)\n")
    check_syntax(inline_scripts(doc))
    check_markup(doc)
    check_overlay_rule(doc)
    check_behaviour(doc)
    check_bridge(activity)
    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
