"""Headless-browser check of the static site (D-57), used by tests/test_site.py and by hand.

A copy of the page gets one extra script that, after the page has loaded, visits every route
(#/home, #/problem, ...) and reports, as JSON in a <pre id="probe"> element:

- the window width, and per route: which pages are shown, the text length and the page height;
- horizontal overflow (document wider than the window) with the Chart, Table and Sources tabs
  of every block open, and with every Wind | Solar switch on solar, and the elements that
  stick out;
- per Wind | Solar switch: the text of the takeaways shown with solar and with wind;
- the menu: shown or folded behind the 'Menu' button, and after a click on the button;
- the Data page: a click on a chart card opens the dialog with the chart block.

Edge (or Chrome) runs it with --headless --dump-dom; the JSON is read from the dumped DOM.
Headless Edge does not make a window narrower than about 500 px, so the page is opened in an
iframe of the wanted width (its media queries follow the iframe) inside a wrapper page; the
probe posts its JSON to the wrapper. Screenshots use the same wrapper and are cropped.

    python -m tests.site_probe reports/site/index.html 375     # prints the JSON
"""

from __future__ import annotations

import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROBE = r"""
<script>
window.addEventListener("load", function () { setTimeout(function () {
  var d = document, de = d.documentElement, out = {width: window.innerWidth, routes: {}};
  function all(s, r) { return Array.prototype.slice.call((r || d).querySelectorAll(s)); }
  function shown(el) { return !!el && el.getClientRects().length > 0; }
  function go(hash) {
    history.replaceState(null, "", hash);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  }
  function offenders() {
    var w = de.clientWidth, bad = [];
    all("body *").forEach(function (el) {
      if (bad.length >= 6 || !shown(el) || el.closest(".table-wrap")) return;
      var r = el.getBoundingClientRect();
      if (r.right > w + 1 || r.left < -1) {
        bad.push(el.tagName.toLowerCase() + "." + (el.className.baseVal === undefined ?
          el.className : el.className.baseVal) + " [" + Math.round(r.left) + ", " +
          Math.round(r.right) + "]");
      }
    });
    return bad;
  }
  function overflow() {
    return {scroll: de.scrollWidth, client: de.clientWidth, wide: offenders()};
  }
  function takeaways(g) {  // shown takeaways of a switch: inside it or right after it
    var boxes = all(":scope > .takeaway", g), next = g.nextElementSibling;
    if (next && next.classList.contains("takeaway")) boxes.push(next);
    return boxes.filter(shown).map(function (t) {
      return t.querySelector("p").textContent.replace(/\s+/g, " ").trim(); });
  }
  var routes = all(".site-nav a[data-route]").map(function (a) {
    return a.getAttribute("data-route"); });
  out.menu_routes = routes;
  routes.forEach(function (r) {
    go("#/" + r);
    var page = d.querySelector('.page[data-route="' + r + '"]');
    var res = {
      shown: all(".page").filter(shown).map(function (p) {
        return p.getAttribute("data-route"); }),
      text: page ? page.innerText.trim().length : 0,
      height: de.scrollHeight,
      current: (d.querySelector(".menu a[aria-current=page]") || {}).textContent || "",
      title: d.title, overflow: {}};
    ["table", "sources", "chart"].forEach(function (t) {
      all("input.t-" + t).forEach(function (i) { i.checked = true; });
      res.overflow[t] = overflow();
    });
    var groups = all(".switch-group", page);
    res.switches = groups.length;
    groups.forEach(function (g) {
      var b = g.querySelector('.case-switch button[data-case="solar"]');
      if (b) b.click();
    });
    res.solar_shown = groups.filter(function (g) {
      return shown(g.querySelector('figure[data-case="solar"]')) &&
        !shown(g.querySelector('figure[data-case="wind"]')); }).length;
    res.overflow.solar = overflow();
    var texts = groups.map(function (g) { return {id: g.id, solar: takeaways(g)}; });
    groups.forEach(function (g) {
      var b = g.querySelector('.case-switch button[data-case="wind"]');
      if (b) b.click();
    });
    groups.forEach(function (g, k) { texts[k].wind = takeaways(g); });
    res.switch_takeaways = texts;
    out.routes[r] = res;
  });
  go("#/" + routes[0]);
  var nav = d.querySelector(".site-nav"), button = d.querySelector(".menu-button");
  function links() { return all(".site-nav a").filter(shown).length; }
  out.menu = {nav_shown: shown(nav), button_shown: shown(button), links_shown: links()};
  if (shown(button)) {
    button.click();
    out.menu.after_click = {nav_shown: shown(nav), links_shown: links(),
      expanded: button.getAttribute("aria-expanded"), overflow: overflow()};
    button.click();
    out.menu.after_second_click = {nav_shown: shown(nav)};
  }
  go("#/data");
  var card = d.querySelector("a.data-card"), dlg = d.getElementById("chart-dialog");
  if (card && dlg) {
    card.click();
    var box = dlg.getBoundingClientRect();
    out.dialog = {open: dlg.open, figure: shown(dlg.querySelector("figure img")),
      takeaway: !!dlg.querySelector(".takeaway"), left: Math.round(box.left),
      right: Math.round(box.right), hash: location.hash};
    dlg.close();
    out.dialog.closed = !dlg.open;
  }
  parent.postMessage(JSON.stringify(out), "*");
}, 0); });
</script>
"""

CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/microsoft-edge", "/usr/bin/google-chrome", "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)


def browser() -> str | None:
    """Edge or Chrome: $SITE_BROWSER, a usual install path or the PATH."""
    env = os.environ.get("SITE_BROWSER")
    if env and Path(env).is_file():
        return env
    for c in CANDIDATES:
        if Path(c).is_file():
            return c
    for name in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chrome"):
        if found := shutil.which(name):
            return found
    return None


def wrapper(src: str, width: int, height: int) -> str:
    """A page with `src` in an iframe of width x height; a message from the iframe is written
    into <pre id="probe">."""
    return ('<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
            '<body style="margin:0;background:#fff">'
            f'<iframe src="{src}" style="display:block;border:0;width:{width}px;'
            f'height:{height}px"></iframe><script>window.addEventListener("message", '
            'function (e) { var p = document.createElement("pre"); p.id = "probe"; '
            "p.textContent = e.data; document.body.appendChild(p); });</script></body></html>")


def headless(exe: str, tmp: Path, src: str, width: int, height: int,
             extra: list[str]) -> subprocess.CompletedProcess[str]:
    """Open `src` (a file in `tmp`, with its #route) in an iframe of width x height. Headless
    Edge now and then does not exit: after 60 s it is stopped and run once more with a new
    profile."""
    outer = tmp / "wrapper.html"
    outer.write_text(wrapper(src, width, height), encoding="utf-8")
    for attempt in (1, 2):
        cmd = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
               "--no-default-browser-check", f"--user-data-dir={tmp / f'profile{attempt}'}",
               f"--window-size={max(width, 500) + 40},{height + 40}",
               "--virtual-time-budget=5000", *extra, outer.as_uri()]
        try:
            return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=60, check=False)
        except subprocess.TimeoutExpired:
            if attempt == 2:
                raise
    raise AssertionError("unreachable")


def find_browser(exe: str | None) -> str:
    exe = exe or browser()
    if exe is None:
        raise RuntimeError("no Edge or Chrome found (set SITE_BROWSER)")
    return exe


def probe(page_html: str, width: int, exe: str | None = None, height: int = 800) -> dict:
    """Run the probe on a copy of the page in a window of the given width."""
    exe = find_browser(exe)
    if "</body>" not in page_html:
        raise ValueError("page without </body>")
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        (tmp / "site.html").write_text(page_html.replace("</body>", PROBE + "</body>", 1),
                                       encoding="utf-8")
        run = headless(exe, tmp, "site.html#/home", width, height, ["--dump-dom"])
    start = run.stdout.find('<pre id="probe">')
    if start < 0:
        raise RuntimeError(f"probe gave no result: {run.stderr[-800:]}")
    end = run.stdout.index("</pre>", start)
    return json.loads(html.unescape(run.stdout[start + len('<pre id="probe">'):end]))


def screenshot(page: Path, route: str, width: int, height: int, out: Path,
               exe: str | None = None) -> None:
    """PNG of one route at width x height (the full page when height is its height)."""
    from PIL import Image

    exe = find_browser(exe)
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        shutil.copyfile(page, tmp / "site.html")
        headless(exe, tmp, f"site.html#/{route}", width, height, [f"--screenshot={out}"])
    with Image.open(out) as im:
        im.crop((0, 0, width, height)).save(out)


def main() -> None:
    """python -m tests.site_probe PAGE WIDTH [OUT_DIR]: print the probe; with OUT_DIR also
    save a full-page screenshot of every route."""
    page = Path(sys.argv[1])
    width = int(sys.argv[2]) if len(sys.argv) > 2 else 375
    result = probe(page.read_text(encoding="utf-8"), width)
    print(json.dumps(result, indent=1))
    if len(sys.argv) > 3:
        out = Path(sys.argv[3])
        out.mkdir(parents=True, exist_ok=True)
        for route, res in result["routes"].items():
            screenshot(page, route, width, res["height"], out / f"{route}_{width}.png")


if __name__ == "__main__":
    main()
