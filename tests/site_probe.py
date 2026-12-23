"""Headless-browser check of the static site (D-58), used by tests/test_site.py and by hand.

A copy of the page gets one extra script that, after the page has loaded, visits every view of
the menu (#/ the story, #/data, #/about) and reports, as JSON in a <pre id="probe"> element:

- the window width, and per view: which views are shown, the text length, the page height, the
  menu link marked current and the document title;
- horizontal overflow (document wider than the window) with the Chart, Table and Sources tabs
  of every block open, and with every Wind | Solar switch on solar (those of the chapters and
  those of the Data view's More results), and the elements that stick out;
- per chapter with a Wind | Solar switch: the text of the takeaways shown with solar and with
  wind;
- the Data view: a click on a picture opens the dialog with the chart block (the chart of the
  cover comes without its reader of hours); Previous and Next go through all of them; the More
  results entries are closed on arrival, a route to one (or to a block in it) opens it, a
  focused summary shows an outline and opens its entry, and a table wider than its frame fades
  at the right edge until it is scrolled to its end (the explorer: tests/test_site_data.py);
- the story: the figure column of the pinball chapter (sticky or not, where it stands when its
  takeaway is read), and which chart marks stay undimmed when the takeaway is read and when the
  first text step is read;
- keyboard focus: a focused menu link and the handle of the one-hour figure show an outline or
  ring.

Edge (or Chrome) runs it with --headless --dump-dom; the JSON is read from the dumped DOM.
Headless Edge does not make a window narrower than about 500 px, so the page is opened in an
iframe of the wanted width (its media queries follow the iframe) inside a wrapper page; the
probe posts its JSON to the wrapper. Screenshots use the same wrapper and are cropped.

    python -m tests.site_probe reports/site/index.html 390     # prints the JSON
"""

from __future__ import annotations

import functools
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
window.addEventListener("load", function () { setTimeout(main, 50); });
function main() {
  var d = document, de = d.documentElement, out = {width: window.innerWidth, routes: {}};
  function all(s, r) { return Array.prototype.slice.call((r || d).querySelectorAll(s)); }
  function shown(el) { return !!el && el.getClientRects().length > 0; }
  /* the content of a closed <details> keeps its boxes (content-visibility: hidden) */
  function visible(el) { return !!el && (el.checkVisibility ? el.checkVisibility() : shown(el)); }
  function text(el) { return el.textContent.replace(/\s+/g, " ").trim(); }
  function go(hash) {
    history.replaceState(null, "", hash);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  }
  function offenders() {
    var w = de.clientWidth, bad = [];
    all("body *").forEach(function (el) {
      if (bad.length >= 6 || !shown(el) || el.closest(".table-wrap") || el.closest("dialog"))
        return;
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
  function takeaways(c) {
    return all(".takeaway", c).filter(shown).map(function (t) { return text(t.querySelector("p")); });
  }
  var links = all(".masthead nav a[data-route]");
  out.menu_routes = links.map(function (a) { return a.getAttribute("data-route"); });
  out.menu_hrefs = links.map(function (a) { return a.getAttribute("href"); });
  out.links_shown = links.filter(shown).length;
  links.forEach(function (a) {
    var r = a.getAttribute("data-route");
    go(a.getAttribute("href"));
    var view = d.querySelector('.view[data-route="' + r + '"]');
    var res = {
      shown: all(".view").filter(shown).map(function (v) { return v.getAttribute("data-route"); }),
      text: view ? view.innerText.trim().length : 0,
      height: de.scrollHeight,
      current: (d.querySelector(".masthead nav a[aria-current=page]") || {}).textContent || "",
      title: d.title, overflow: {}};
    /* More results: closed on arrival; opened here so the overflow checks see their blocks */
    var entries = all("details.more-entry", view);
    res.entries = entries.length;
    res.entries_open = entries.filter(function (e) { return e.open; }).length;
    res.bodies_shown = entries.filter(function (e) { return visible(e.querySelector(".more-body")); }).length;
    entries.forEach(function (e) { e.open = true; });
    ["table", "sources", "chart"].forEach(function (t) {
      all("input.t-" + t).forEach(function (i) { i.checked = true; });
      res.overflow[t] = overflow();
    });
    var chapters = all(".chapter[data-show]", view);
    res.switches = chapters.length;
    chapters.forEach(function (c) { c.querySelector('.case-switch button[data-case="solar"]').click(); });
    res.solar_shown = chapters.filter(function (c) {
      return shown(c.querySelector('figure[data-case="solar"]')) &&
        !shown(c.querySelector('figure[data-case="wind"]')) &&
        c.querySelector('button[data-case="solar"]').getAttribute("aria-pressed") === "true";
    }).length;
    var boxes = all("[data-show]", view).filter(function (b) { return !b.classList.contains("chapter"); });
    res.more_switches = boxes.length;  // Wind | Solar switches of the Data view
    boxes.forEach(function (b) { b.querySelector('.case-switch button[data-case="solar"]').click(); });
    res.more_solar = boxes.filter(function (b) {
      var solar = all(':is(figure, .year)[data-case="solar"]', b);
      return solar.length > 0 && solar.every(shown) &&
        !all(':is(figure, .year)[data-case="wind"]', b).some(shown);
    }).length;
    res.overflow.solar = overflow();
    boxes.forEach(function (b) { b.querySelector('.case-switch button[data-case="wind"]').click(); });
    var texts = chapters.map(function (c) {
      return {id: c.id, grp: c.querySelector(".figure-col[id]").id, solar: takeaways(c)}; });
    chapters.forEach(function (c) { c.querySelector('.case-switch button[data-case="wind"]').click(); });
    chapters.forEach(function (c, k) { texts[k].wind = takeaways(c); });
    res.switch_takeaways = texts;
    entries.forEach(function (e) { e.open = false; });
    all("input.t-chart, .tabs input:first-of-type").forEach(function (i) { i.checked = true; });
    out.routes[r] = res;
  });

  go("#/data");
  var opener = d.querySelector('a[data-open="comparisons"]'), dlg = d.getElementById("chart-dialog");
  var cover = d.querySelector('a[data-open="days_wind"]');
  if (cover && dlg) {
    cover.click();
    out.cover_dialog = {open: dlg.open, chart: all("svg.marks", dlg).filter(shown).length,
      sliders: all("[role=slider], .reader, .hour-read", dlg).filter(shown).length,
      focusable: all("[tabindex]", dlg).length};
    dlg.close();
  }
  if (opener && dlg) {
    opener.click();
    var box = dlg.getBoundingClientRect();
    out.dialog = {open: dlg.open, uid: opener.getAttribute("data-open"),
      chart: all("svg.marks", dlg).filter(shown).length,
      takeaway: !!dlg.querySelector(".takeaway"), left: Math.round(box.left),
      right: Math.round(box.right), hash: location.hash,
      ids: all("[id]", dlg).map(function (n) { return n.id; })};
    dlg.close();
    out.dialog.closed = !dlg.open;
    /* Next through all the pictures, then back with the left arrow key */
    var turn = {next: dlg.querySelector('[data-turn="1"]'), prev: dlg.querySelector('[data-turn="-1"]')};
    var step = function () {
      var kinds = all(".case-switch button", dlg), seen = {};
      kinds.concat(kinds.length ? [] : [null]).forEach(function (b) {
        if (b) b.click();
        seen[b ? b.getAttribute("data-case") : "one"] = {
          title: all("figcaption", dlg).filter(shown).map(text), charts: all("svg.marks", dlg).filter(shown).length,
          takeaways: all(".takeaway", dlg).filter(shown).length, wide: dlg.scrollWidth - dlg.clientWidth};
      });
      return {link: dlg.querySelector(".dlg-page").getAttribute("href"), count: text(dlg.querySelector(".dlg-count")),
              first: turn.prev.disabled, last: turn.next.disabled, cases: seen};
    };
    d.querySelector("a[data-open]").click();
    out.dialog.steps = [step()];
    while (!turn.next.disabled && out.dialog.steps.length < 20) { turn.next.click(); out.dialog.steps.push(step()); }
    dlg.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowRight", bubbles: true}));
    out.dialog.after_last = step().link;
    dlg.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowLeft", bubbles: true}));
    out.dialog.back = step().link;
    dlg.close();
  }

  /* More results: a route to an entry or to a block in it opens that entry (and switches it
     to the block's case), the others stay closed; a summary takes the keyboard focus with a
     visible outline and opens its entry; a table wider than its frame fades at the right edge
     until it is scrolled to its end */
  function opened() {
    return all("details.more-entry").filter(function (e) { return e.open; }).map(function (e) { return e.id; });
  }
  function closeAll() { all("details.more-entry").forEach(function (e) { e.open = false; }); }
  out.more = {routes: {}};
  ["more-coverage", "res-reliability_all_solar", "res-posthoc_wind_check"].forEach(function (id) {
    closeAll();
    go("#/data/" + id);
    var box = d.getElementById(id).closest("details");
    out.more.routes[id] = {open: opened(), show: box.getAttribute("data-show"),
                           body: visible(box.querySelector(".more-body")),
                           target: visible(d.getElementById(id))};
  });
  closeAll();
  go("#/data");
  var first = d.querySelector("details.more-entry"), sum = first.querySelector("summary");
  sum.focus();
  var scs = getComputedStyle(sum);
  out.more.focus = {summary: sum === d.activeElement, tab_index: sum.tabIndex,
                    visible: sum.matches(":focus-visible"),
                    outline: scs.outlineStyle + " " + scs.outlineWidth};
  sum.click();  // what Enter and Space do on a focused summary
  out.more.focus.opened = first.open;
  sum.click();
  out.more.focus.closed = !first.open;
  closeAll();
  go("#/data/more-forecast_quality");
  var frame = d.querySelector("#res-forecast_quality .table-frame"), wrap = frame.querySelector(".table-wrap");
  function after() { return getComputedStyle(frame, "::after").display; }
  out.more.fade = {wider: wrap.scrollWidth > wrap.clientWidth + 1, start: frame.classList.contains("scrolls"),
                   start_after: after()};
  wrap.scrollLeft = wrap.scrollWidth;
  wrap.dispatchEvent(new Event("scroll"));  // no frames are drawn, so no scroll event comes
  out.more.fade.end = frame.classList.contains("scrolls");
  out.more.fade.end_after = after();
  wrap.scrollLeft = 0;
  wrap.dispatchEvent(new Event("scroll"));
  out.more.fade.back = frame.classList.contains("scrolls");
  all("details.more-entry").forEach(function (e) { e.open = true; });
  window.dispatchEvent(new Event("resize"));  // the same update as on resize
  var frames = all(".table-frame").filter(shown);
  out.more.fade.frames = frames.length;
  out.more.fade.wrong = frames.filter(function (f) {
    var w = f.querySelector(".table-wrap");
    return f.classList.contains("scrolls") !== (w.scrollWidth - w.clientWidth - w.scrollLeft > 1);
  }).map(function (f) { return f.closest("[id]").id; });
  out.more.fade.fading = frames.filter(function (f) { return f.classList.contains("scrolls"); }).length;
  closeAll();

  go("#/");
  window.scrollTo(0, 0);
  var ch = d.getElementById("fig-pinball_wind").closest(".chapter");
  var col = ch.querySelector(".figure-col"), tk = ch.querySelector('.takeaway[data-case="wind"]');
  function kept() {
    var svg = all("svg.marks", ch).filter(shown)[0];
    if (!svg) return null;
    return {kept: all(".role-mark > [aria-label]", svg).filter(function (m) {
              return !m.classList.contains("dim"); }).map(function (m) {
              return m.getAttribute("aria-label"); }),
            dimmed: all(".dim", svg).length};
  }
  /* headless with virtual time draws no frames, so the IntersectionObserver never reports:
     after each scroll a resize event runs the same update of the active step */
  function settle() { window.dispatchEvent(new Event("resize")); }
  tk.querySelector("p").scrollIntoView({block: "center"});  // the text, not its room below
  settle();
  setTimeout(function () {
    out.story = {position: getComputedStyle(col).position, top: getComputedStyle(col).top,
                 col_top: col.getBoundingClientRect().top, chapter_top: ch.getBoundingClientRect().top,
                 active: ch.getAttribute("data-active"), takeaway_step: tk.getAttribute("data-step"),
                 at_takeaway: kept()};
    ch.querySelector(".step p").scrollIntoView({block: "center"});
    settle();
    setTimeout(function () {
      out.story.active_text = ch.getAttribute("data-active");
      out.story.at_text = kept();
      window.scrollTo(0, 0);
      var first = links[0];
      first.focus();
      var cs = getComputedStyle(first);
      out.focus = {link: first === d.activeElement, visible: first.matches(":focus-visible"),
                   outline: cs.outlineStyle + " " + cs.outlineWidth};
      var plot = d.getElementById("plot");
      plot.focus();
      var ring = plot.querySelector(".ring");
      out.focus.plot = plot === d.activeElement;
      out.focus.plot_visible = plot.matches(":focus-visible");
      out.focus.ring = ring ? getComputedStyle(ring).visibility : "none";
      out.focus.plot_outline = getComputedStyle(plot).outlineStyle;
      parent.postMessage(JSON.stringify(out), "*");
    }, 400);
  }, 400);
}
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


TIMEOUTS = (20, 40, 60)  # seconds given to a headless run, one per attempt


@functools.cache
def built_page() -> str:
    """The site as src.site.build_site builds it, built once per test run (the files
    tests/test_site*.py share it; the build-twice test builds its own)."""
    from src.site import build_site

    return build_site.build()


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
    """Open `src` (a file in `tmp`, with its #route) in an iframe of width x height. A run takes
    about two seconds, but headless Edge now and then does not exit, mostly when several start
    at the same time: it is then stopped and run again with a new profile and more time."""
    outer = tmp / "wrapper.html"
    outer.write_text(wrapper(src, width, height), encoding="utf-8")
    for attempt, seconds in enumerate(TIMEOUTS, 1):
        cmd = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
               "--no-default-browser-check", f"--user-data-dir={tmp / f'profile{attempt}'}",
               f"--window-size={max(width, 500) + 40},{height + 40}",
               "--virtual-time-budget=5000", *extra, outer.as_uri()]
        try:
            return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=seconds, check=False)
        except subprocess.TimeoutExpired:
            if attempt == len(TIMEOUTS):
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
        run = headless(exe, tmp, "site.html", width, height, ["--dump-dom"])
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
    width = int(sys.argv[2]) if len(sys.argv) > 2 else 390
    result = probe(page.read_text(encoding="utf-8"), width)
    print(json.dumps(result, indent=1))
    if len(sys.argv) > 3:
        out = Path(sys.argv[3])
        out.mkdir(parents=True, exist_ok=True)
        for route, res in result["routes"].items():
            screenshot(page, "" if route == "story" else route, width, res["height"],
                       (out / f"{route}_{width}.png").resolve())


if __name__ == "__main__":
    main()
