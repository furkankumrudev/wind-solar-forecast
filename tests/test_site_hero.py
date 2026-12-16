"""The opening figure of the site (src/site/hero.py, docs/SITE_DESIGN.md, D-58).

Its numbers are the values of reports/presentation/worked_example.csv, which agree with the hour
in the hourly decision file; in a headless browser, the bid and cost the page shows at every
handle position (keyboard, drag, snap to τ̂) equal src.decision.costs.quantile_at and
imbalance_cost; at τ̂ and 0.5 they are the CSV values. The note under the figure gives the bid
of the pre-registered comparison (the uncalibrated median) and the cost difference from the
hourly decision file. The median dot keeps a contrast of at least 3:1 on white; both labels of
the grey bar carry TL/MWh and do not meet. The page loads nothing from outside, overflows
nothing at 1280 and 390 px and uses the embedded Literata, whose subsets hold every character
the page shows.
"""

from __future__ import annotations

import base64
import csv
import html
import json
import re
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.app import dashboard_data as dd
from src.decision import costs
from src.site import build_site as bs
from src.site import hero
from src.site import placeholders as ph
from tests import site_probe

ROOT = dd.ROOT
BROWSER = site_probe.browser()
needs_browser = pytest.mark.skipif(BROWSER is None, reason="no Edge or Chrome")


@pytest.fixture(scope="module")
def page() -> str:
    return site_probe.built_page()


def worked() -> dict[str, str]:
    with open(ROOT / dd.WORKED_EXAMPLE, encoding="utf-8", newline="") as fh:
        return {r["item"]: r["value"] for r in csv.DictReader(fh)}


def decision_row() -> dict[str, str]:
    with open(ROOT / dd.hourly_path("decision", "wind"), encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r["time"] == dd.WORKED_HOUR.isoformat()]
    assert len(rows) == 1
    return rows[0]


W = worked()
LEVELS = hero.LEVELS
Q = pd.DataFrame([[float(W[f"cal_q{lv}"]) for lv in LEVELS]],
                 columns=[float(lv) for lv in LEVELS])
Y = float(W["y_realized"])


def python_bid(tau: float) -> float:
    """src.decision.costs.quantile_at, and a bid below zero set to zero (simulate, D-46)."""
    bid, _ = costs.quantile_at(Q, pd.Series([tau], index=Q.index))
    return max(float(bid.iloc[0]), 0.0)


def python_cost(bid: float) -> float:
    one = pd.Series([1.0])
    return float(costs.imbalance_cost(Y * one, bid * one, float(W["ptf"]) * one,
                                      float(W["imb_price_pos"]) * one,
                                      float(W["imb_price_neg"]) * one).iloc[0])


def hero_part(page: str) -> str:
    return re.search(r'<section class="hero".*?</section>', page, flags=re.DOTALL).group(0)


# ---------------------------------------------------------------- the file


def test_embedded_data_is_the_csv(page: str) -> None:
    raw = re.search(r'<script type="application/json" id="hour-data">(.*?)</script>', page,
                    flags=re.DOTALL).group(1)
    data = json.loads(raw)
    assert data["hour"] == dd.WORKED_HOUR.isoformat()
    assert data["levels"] == LEVELS == [f"{x:.2f}" for x in np.arange(5, 96, 5) / 100]
    assert data["items"] == {k: W[k] for k in data["items"]}  # strings as written in the CSV
    assert {f"cal_q{lv}" for lv in LEVELS} | {"y_realized", "c_surplus", "c_short",
                                               "tau_hat"} <= set(data["items"])


def test_worked_example_agrees_with_the_hourly_files() -> None:
    fan, dec = dd.read_case("wind")
    table = dd.worked_example_comparison(dd.read_worked_example(), fan, dec)
    assert table["match"].all(), table[~table["match"]]


def live_text(page: str) -> dict[str, str]:
    p = re.search(r'<p class="live" id="live"[^>]*>(.*?)</p>', page, flags=re.DOTALL).group(1)
    return {m.group(1): html.unescape(m.group(2))
            for m in re.finditer(r'data-out="(\w+)">([^<]*)<', p)}


def test_text_before_the_script_is_the_csv_at_tau_hat(page: str) -> None:
    d = decision_row()
    t = live_text(page)
    assert t["tau"] == ph.tau(float(W["tau_hat"])) == ph.tau(float(d["tau_hat"]))
    assert t["bid"] == ph.mwh(float(W["bid_tau_hat"])) == ph.mwh(float(d["bid_tau_cal"]))
    assert t["cost"] == ph.tl(float(W["cost_tau_hat"])) == ph.tl(float(d["cost_tau_cal"]))
    assert t["gap"] == ph.mwh(float(W["surplus_tau_hat"]))
    assert float(W["shortfall_tau_hat"]) == 0 and t["side"] == "more"
    assert t["price"] == ph.tl(float(W["c_surplus"]))


def test_fraction_is_the_window_means(page: str) -> None:
    s, k = float(W["mean_c_surplus_window"]), float(W["mean_c_short_window"])
    assert abs(s / (s + k) - float(W["tau_hat"])) < 1e-12
    frac = re.search(r'<math display="block" class="frac".*?</math>', page,
                     flags=re.DOTALL).group(0)
    assert re.findall(r"<mn>([^<]*)</mn>", frac) == [ph.tl(s), ph.tl(s), ph.tl(k),
                                                    ph.tau(float(W["tau_hat"]))]


def test_note_names_the_pre_registered_bid_with_the_csv_values(page: str) -> None:
    """The comparison of the test plan is the median of the uncalibrated forecast; the note
    gives its bid and the cost difference of this hour, read from the hourly decision file."""
    d = decision_row()
    diff = float(d["cost_tau_cal"]) - float(d["cost_median_uncal"])
    assert diff > 0  # 'the rule cost ... more'
    expected = (f"The pre-registered test compares the rule with the median of the "
                f"uncalibrated forecast ({ph.mwh(float(d['bid_median_uncal']))} MWh); in this "
                f"hour the rule cost {ph.tl(diff)} TL more than that bid.")
    notes = [html.unescape(re.sub(r"<[^>]+>", "", n)) for n in
             re.findall(r'<p class="fig-note">(.*?)</p>', hero_part(page), flags=re.DOTALL)]
    assert expected in notes
    # the dot at 0.5 is the median of this (calibrated) forecast, not that bid
    assert "median of this forecast" in bs.HERO_JS
    assert ph.mwh(float(W["bid_median"])) != ph.mwh(float(d["bid_median_uncal"]))


def test_answer_sentences_come_from_the_placeholders(page: str) -> None:
    text = html.unescape(re.sub(r"<[^>]+>", "", re.search(r'<p class="answer">(.*?)</p>',
                                                          page).group(1)))
    assert ph.resolve("primary.sentence_2026") in text
    assert (f"lowered the 2026 wind cost by {ph.resolve('weather_wind.reduction_2026')} "
            f"(reading: {ph.resolve('weather_wind.verdict_2026')})") in text
    assert (f"raised the 2026 cost by {ph.resolve('solar_cal.cost_increase_2026')} "
            f"(reading: {ph.resolve('solar_cal.verdict_2026')})") in text


def test_labels_and_notes_are_kept(page: str) -> None:
    assert "<i>Illustrative single hour, not evidence.</i>" in hero_part(page)
    assert html.escape(dd.DISCLAIMER, quote=False) in page
    assert 'Weather data by <a href="https://open-meteo.com/">Open-Meteo.com</a>' in page
    assert "CC BY 4.0" in page


def luminance(hex_color: str) -> float:
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str = "#ffffff") -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_median_dot_and_marks_keep_their_contrast() -> None:
    median = re.search(r"\.median\{fill:(#[0-9a-f]{6})", bs.CSS).group(1)
    assert median == "#807dba" and contrast(median) >= 3
    assert re.search(r"\.handle\.at-median\{fill:#807dba\}", bs.CSS)
    for mark in ("curve", "ruledot", "cut"):  # the lines and dots of the figure
        color = re.search(rf"\.{mark}\{{[^}}]*?(?:fill|stroke):(#[0-9a-f]{{6}})", bs.CSS).group(1)
        assert contrast(color) >= 3, (mark, color)
    assert contrast("#636363") >= 4.5  # graphite: small text


def test_bar_labels_have_their_unit_on_both_sides() -> None:
    assert '"too much " + fmt(Number(it.mean_c_surplus_window), 2) + " TL/MWh"' in bs.HERO_JS
    assert '"too little " + fmt(Number(it.mean_c_short_window), 2) + " TL/MWh"' in bs.HERO_JS


def test_fonts_are_embedded_subsets_with_their_licence(page: str) -> None:
    faces = re.findall(r'@font-face\{font-family:"Literata";font-style:(\w+);.*?'
                       r"base64,([A-Za-z0-9+/=]+)\)", page)
    assert [s for s, _ in faces] == ["normal", "italic"]
    for (_, data), (name, _) in zip(faces, hero.FONTS.values(), strict=True):
        file = (ROOT / hero.FONT_DIR / name).read_bytes()
        assert file[:4] == b"wOF2"
        assert data == base64.b64encode(file).decode("ascii")
    licence = (ROOT / hero.FONT_DIR / "OFL.txt").read_text(encoding="utf-8")
    assert "SIL Open Font License, Version 1.1" in licence
    assert len(page.encode("utf-8")) < 1_500_000


def shown_characters(page: str) -> set[str]:
    """Characters of the text of the page and of its charts (not of scripts, styles, data URIs
    or attributes)."""
    body = re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.DOTALL)
    text = html.unescape(re.sub(r"<[^>]+>", "", body))
    return set(text) - set("\n\r\t")


def test_font_subsets_have_every_character_of_the_site(page: str) -> None:
    import brotli  # noqa: F401  reading WOFF2 needs it (requirements.txt)
    from fontTools.ttLib import TTFont

    chars = shown_characters(page)
    for js_text in ("Generation came in at ", "median of this forecast", "beyond the bid",
                    "short of the bid", "too much ", "too little ", "Quantile level ", "τˆ−"):
        chars |= set(js_text)
    assert {"τ", "ˆ", "Ç", "ı", "İ", "Ş", "−", "–"} <= chars
    for name, _ in hero.FONTS.values():
        cmap = TTFont(ROOT / hero.FONT_DIR / name).getBestCmap()
        missing = sorted(c for c in chars if ord(c) not in cmap and c not in "  ")
        assert missing == [], (name, missing)


# ---------------------------------------------------------------- in the browser

PROBE = r"""
<script>
(function () {
  function wait() {
    if (document.documentElement.getAttribute("data-hero") !== "ready") return setTimeout(wait, 30);
    setTimeout(run, 30);
  }
  function run() {
    var plot = document.getElementById("plot"), live = document.getElementById("live");
    var svg = plot.querySelector("svg");
    function state() {
      var t = {};
      live.querySelectorAll("[data-out]").forEach(function (e) {
        t[e.getAttribute("data-out")] = e.textContent; });
      return {tau: live.getAttribute("data-tau"), bid: live.getAttribute("data-bid"),
              cost: live.getAttribute("data-cost"), text: t,
              now: plot.getAttribute("aria-valuenow"),
              valuetext: plot.getAttribute("aria-valuetext"),
              handle: plot.querySelector(".handle").getAttribute("class"), gap: gapCheck()};
    }
    function outside() {  // svg text drawn outside the svg box
      var r = svg.getBoundingClientRect(), bad = [];
      svg.querySelectorAll("text").forEach(function (t) {
        if (t.style.display === "none") return;
        var b = t.getBoundingClientRect();
        if (b.width && (b.left < r.left - 0.5 || b.right > r.right + 0.5)) bad.push(t.textContent);
      });
      return bad;
    }
    function gapCheck() {  // what the gap label meets (null: not shown)
      var t = svg.querySelector("text.gap-label");
      if (!t || t.style.display === "none") return null;
      var r = t.getBBox(), bad = [];
      function inside(px, py) {
        return px >= r.x && px <= r.x + r.width && py >= r.y && py <= r.y + r.height; }
      function segment(a, b, name) {
        for (var i = 0; i <= 50; i++) {
          if (inside(a[0] + (b[0] - a[0]) * i / 50, a[1] + (b[1] - a[1]) * i / 50)) {
            bad.push(name); return; }
        }
      }
      var pts = svg.querySelector("polyline.curve").getAttribute("points").trim().split(/\s+/)
        .map(function (p) { return p.split(",").map(Number); });
      for (var i = 1; i < pts.length; i++) segment(pts[i - 1], pts[i], "curve");
      svg.querySelectorAll("line.realized, line.bidline").forEach(function (l) {
        segment([+l.getAttribute("x1"), +l.getAttribute("y1")],
                [+l.getAttribute("x2"), +l.getAttribute("y2")], l.getAttribute("class")); });
      svg.querySelectorAll("text").forEach(function (o) {
        if (o === t || o.style.display === "none") return;
        var q = o.getBBox();
        if (r.x < q.x + q.width && q.x < r.x + r.width && r.y < q.y + q.height &&
            q.y < r.y + r.height) bad.push("text: " + o.textContent);
      });
      svg.querySelectorAll("circle.median, circle.ruledot, circle.handle").forEach(function (c) {
        var cx = +c.getAttribute("cx"), cy = +c.getAttribute("cy"), rad = +c.getAttribute("r");
        if (cx + rad > r.x && cx - rad < r.x + r.width && cy + rad > r.y && cy - rad < r.y + r.height)
          bad.push(c.getAttribute("class")); });
      return {text: t.textContent, bad: bad};
    }
    function key(k) {
      plot.dispatchEvent(new KeyboardEvent("keydown", {key: k, bubbles: true, cancelable: true}));
    }
    function pointer(type, tau) {
      var r = svg.getBoundingClientRect();
      var x0 = +svg.getAttribute("data-x0"), x1 = +svg.getAttribute("data-x1");
      plot.querySelector(".hit").dispatchEvent(new PointerEvent(type, {
        clientX: r.left + x0 + tau * (x1 - x0), clientY: r.top + 80, pointerId: 1,
        bubbles: true, isPrimary: true, pointerType: "mouse", button: 0,
        buttons: type === "pointerup" ? 0 : 1}));
    }
    var bars = Array.prototype.filter.call(svg.querySelectorAll("text.lab"), function (t) {
      return /^too (much|little) /.test(t.textContent); }).map(function (t) {
      var b = t.getBoundingClientRect();
      return {text: t.textContent, left: b.left, right: b.right, top: b.top, bottom: b.bottom}; });
    var median = svg.querySelector("circle.median");
    var out = {initial: state(), role: plot.getAttribute("role"), bars: bars,
               median_fill: getComputedStyle(median).fill,
               min: plot.getAttribute("aria-valuemin"), max: plot.getAttribute("aria-valuemax")};
    var de = document.documentElement, wide = de.scrollWidth - de.clientWidth, bad = [];
    plot.focus();
    key("Home");
    out.steps = [state()];
    for (var i = 0; i < 300; i++) {
      var before = plot.getAttribute("aria-valuenow");
      key("ArrowRight");
      if (plot.getAttribute("aria-valuenow") === before) break;
      out.steps.push(state());
      wide = Math.max(wide, de.scrollWidth - de.clientWidth);
      bad = bad.concat(outside());
    }
    key("End"); out.end = state();
    key("PageDown"); out.pagedown = state();
    pointer("pointerdown", 0.2); pointer("pointermove", 0.45); pointer("pointermove", 0.702);
    pointer("pointerup", 0.702); out.drag = state();
    pointer("pointermove", 0.3); out.after_up = state();
    var th = Number(JSON.parse(document.getElementById("hour-data").textContent).items.tau_hat);
    pointer("pointerdown", th + 0.004); pointer("pointerup", th + 0.004); out.snap = state();
    out.overflow = wide; out.outside = bad;
    out.resources = performance.getEntriesByType("resource").map(function (e) { return e.name; });
    out.fonts = [];
    document.fonts.forEach(function (f) { out.fonts.push([f.family, f.style, f.status]); });
    out.body_font = getComputedStyle(document.body).fontFamily;
    parent.postMessage(JSON.stringify(out), "*");
  }
  if (document.readyState === "complete") wait(); else addEventListener("load", wait);
})();
</script>
"""


def probe(page: str, width: int) -> dict:
    exe = site_probe.find_browser(BROWSER)
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        (tmp / "site.html").write_text(page.replace("</body>", PROBE + "</body>", 1),
                                       encoding="utf-8")
        run = site_probe.headless(exe, tmp, "site.html", width, 900, ["--dump-dom"])
    start = run.stdout.find('<pre id="probe">')
    if start < 0:
        raise RuntimeError(f"probe gave no result: {run.stderr[-800:]}")
    end = run.stdout.index("</pre>", start)
    return json.loads(html.unescape(run.stdout[start + len('<pre id="probe">'):end]))


WIDTHS = [1280, 1024, 768, 390]


@pytest.fixture(scope="module", params=WIDTHS, ids=[f"{w}px" for w in WIDTHS])
def browser_run(request: pytest.FixtureRequest, page: str) -> dict:
    if BROWSER is None:
        pytest.skip("no Edge or Chrome")
    return probe(page, request.param)


def check_state(s: dict) -> None:
    """The shown bid and cost are the Python values at the shown tau."""
    tau, bid, cost = float(s["tau"]), float(s["bid"]), float(s["cost"])
    assert bid == python_bid(tau)  # the same operations in the same order
    assert cost == pytest.approx(python_cost(bid), rel=1e-12, abs=1e-6)
    surplus = Y > bid
    assert s["text"] == {
        "tau": ph.tau(tau), "bid": ph.mwh(bid), "gap": ph.mwh(abs(Y - bid)),
        "side": "more" if surplus else "less", "each": "beyond" if surplus else "short of",
        "price": ph.tl(float(W["c_surplus"] if surplus else W["c_short"])),
        "cost": ph.tl(cost)}
    assert s["now"] == s["tau"]
    assert s["valuetext"] == f"tau {ph.tau(tau)}, bid {ph.mwh(bid)} MWh, cost {ph.tl(cost)} TL"


@needs_browser
def test_every_handle_position_matches_python(browser_run: dict) -> None:
    steps = browser_run["steps"]
    taus = [float(s["tau"]) for s in steps]
    tau_hat = float(W["tau_hat"])
    assert taus == sorted([k / 100 for k in range(5, 96)] + [tau_hat])  # 0.05..0.95 and τ̂
    assert browser_run["min"] == "0.05" and browser_run["max"] == "0.95"
    for s in [*steps, browser_run["initial"], browser_run["drag"], browser_run["snap"]]:
        check_state(s)
    assert browser_run["end"]["tau"] == "0.95"
    assert browser_run["pagedown"]["tau"] == "0.85"


@needs_browser
def test_handle_at_tau_hat_and_median_shows_the_csv(browser_run: dict) -> None:
    d = decision_row()
    by_tau = {float(s["tau"]): s for s in browser_run["steps"]}
    at_rule, at_median = by_tau[float(W["tau_hat"])], by_tau[0.5]
    assert browser_run["initial"]["tau"] == at_rule["tau"]  # the page opens at τ̂
    assert "at-rule" in at_rule["handle"] and "at-median" in at_median["handle"]
    for s, bid_item, cost_item, arm in ((at_rule, "bid_tau_hat", "cost_tau_hat", "tau_cal"),
                                        (at_median, "bid_median", "cost_median", "median_cal")):
        assert float(s["bid"]) == pytest.approx(float(W[bid_item]), abs=1e-9)
        assert float(s["cost"]) == pytest.approx(float(W[cost_item]), rel=1e-12)
        assert s["text"]["bid"] == ph.mwh(float(W[bid_item])) == ph.mwh(float(d[f"bid_{arm}"]))
        assert s["text"]["cost"] == ph.tl(float(W[cost_item])) == ph.tl(float(d[f"cost_{arm}"]))


@needs_browser
def test_drag_moves_the_bid_and_snaps_to_tau_hat(browser_run: dict) -> None:
    assert browser_run["drag"]["tau"] == "0.7"
    assert browser_run["after_up"]["tau"] == "0.7"  # moving without a button does nothing
    assert float(browser_run["snap"]["tau"]) == float(W["tau_hat"])
    assert browser_run["role"] == "slider"


@needs_browser
def test_bar_labels_and_median_dot_in_the_browser(browser_run: dict) -> None:
    bars = browser_run["bars"]
    assert [b["text"] for b in bars] == [
        f"too much {ph.tl(float(W['mean_c_surplus_window']))} TL/MWh",
        f"too little {ph.tl(float(W['mean_c_short_window']))} TL/MWh"]
    left, right = bars
    assert left["right"] < right["left"] or left["bottom"] <= right["top"]  # they do not meet
    assert browser_run["median_fill"] == "rgb(128, 125, 186)"


@needs_browser
def test_nothing_loaded_from_outside_nothing_sticks_out(browser_run: dict) -> None:
    assert [r for r in browser_run["resources"] if not r.startswith("data:")] == []
    assert browser_run["overflow"] <= 0
    assert browser_run["outside"] == []
    assert ["Literata", "normal", "loaded"] in browser_run["fonts"]
    assert ["Literata", "italic", "loaded"] in browser_run["fonts"]
    assert browser_run["body_font"].startswith("Literata")


@needs_browser
def test_gap_label_meets_nothing(browser_run: dict) -> None:
    """At every handle position the label of the gap between bid and generation meets neither
    the curve, the realized and bid lines, another label nor a dot; it is shown at most
    positions (it is left out only where no free place is found)."""
    states = browser_run["steps"]
    shown = [s["gap"] for s in states if s["gap"] is not None]
    assert all(g["bad"] == [] for g in shown), [g for g in shown if g["bad"]]
    assert len(shown) >= 0.6 * len(states)
    gaps = {s["tau"]: s["gap"]["text"] for s in states if s["gap"] is not None}
    at_rule = gaps.get(browser_run["initial"]["tau"])
    assert at_rule in (f"{ph.mwh(float(W['surplus_tau_hat']))} MWh beyond the bid",
                       f"{ph.mwh(float(W['surplus_tau_hat']))} MWh")
