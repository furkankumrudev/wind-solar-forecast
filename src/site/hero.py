"""The opening figure of the site (docs/SITE_DESIGN.md, D-58): one wind hour that the reader can
bid on.

The hour of reports/presentation/worked_example.csv is embedded as JSON with its values as
written in the CSV; the page script draws the 19 calibrated quantiles and moves the bid along
them. Before the script runs, the page shows the CSV values at τ̂; the script computes the bid
and cost of every handle position from the embedded quantiles and prices as
src.decision.costs.quantile_at and imbalance_cost do (tests/test_site_hero.py compares them in
a browser). The headline, the notes, the intro and the 2026 answer are text of
src/site/content.md with placeholders.
"""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.app import dashboard_data as dd
from src.site import placeholders as ph

ROOT = dd.ROOT
FONT_DIR = Path("src/site/fonts")
FONTS = {"normal": ("literata-roman.woff2", "400 600"), "italic": ("literata-italic.woff2", "400")}
LEVELS = [f"{lv:.2f}" for lv in np.round(np.arange(0.05, 0.951, 0.05), 2)]
HOUR_ITEMS = ("ptf", "imb_price_pos", "imb_price_neg", "c_surplus", "c_short", "tau_hat",
              "mean_c_surplus_window", "mean_c_short_window", "window_first_day",
              "window_last_day", "y_realized", "bid_median", "bid_tau_hat", "cost_median",
              "cost_tau_hat", "surplus_tau_hat", "shortfall_tau_hat")

# ---------------------------------------------------------------- data


def hour_items(root: Path = ROOT) -> tuple[str, dict[str, str]]:
    """The hour of the worked example and its values, as written in worked_example.csv."""
    w = dd.read_worked_example(root)
    if w["hour"].nunique() != 1 or set(w["case"]) != {"wind"}:
        raise ValueError("worked_example.csv is not one wind hour")
    values = dict(zip(w["item"], w["value"], strict=True))
    keys = [*HOUR_ITEMS, *(f"cal_q{lv}" for lv in LEVELS)]
    missing = [k for k in keys if k not in values]
    if missing:
        raise ValueError(f"worked_example.csv has no {missing}")
    return str(w["hour"].iloc[0]), {k: str(values[k]) for k in keys}


def window_text(first: str, last: str) -> str:
    """'1–30 July 2025' (one month) or '28 June – 30 July 2025'."""
    a, b = pd.Timestamp(first), pd.Timestamp(last)
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day}–{b.day} {ph.MONTHS[a.month - 1]} {a.year}"
    return f"{ph.day_text(a)} – {ph.day_text(b)}"


def esc(text: str) -> str:
    return html.escape(text, quote=False)


TAU = '<i class="sym">τ</i>'
MATH_HAT = ('<mover accent="true"><mi mathvariant="normal" class="sym">τ</mi>'
            '<mo stretchy="false">ˆ</mo></mover>')


# ---------------------------------------------------------------- markup


def live_sentence(v: dict[str, str]) -> str:
    """The sentence beside the figure at τ̂, from the CSV values (the script rewrites it)."""
    y, bid = float(v["y_realized"]), float(v["bid_tau_hat"])
    surplus = y > bid
    gap = float(v["surplus_tau_hat"] if surplus else v["shortfall_tau_hat"])
    price = float(v["c_surplus"] if surplus else v["c_short"])
    return (f'<p class="live" id="live" data-tau="{v["tau_hat"]}" data-bid="{v["bid_tau_hat"]}" '
            f'data-cost="{v["cost_tau_hat"]}">'
            f'Bidding at {TAU} = <span class="num" data-out="tau">{ph.tau(float(v["tau_hat"]))}'
            f'</span> means offering <span class="num" data-out="bid">{ph.mwh(bid)}</span> MWh. '
            f"Generation came in at {ph.mwh(y)} MWh, "
            f'<span data-out="gap">{ph.mwh(gap)}</span> MWh '
            f'<span data-out="side">{"more" if surplus else "less"}</span> than the bid. '
            f'Each MWh <span data-out="each">{"beyond" if surplus else "short of"}</span> the bid '
            f'cost <span data-out="price">{ph.tl(price)}</span> TL in this hour, so '
            f'the hour cost <span class="num" data-out="cost">{ph.tl(float(v["cost_tau_hat"]))}'
            f"</span> TL.</p>")


def fraction(v: dict[str, str]) -> str:
    s, k = ph.tl(float(v["mean_c_surplus_window"])), ph.tl(float(v["mean_c_short_window"]))
    return ('<math display="block" class="frac" aria-label="tau-hat = '
            f'{s} / ({s} + {k}) = {ph.tau(float(v["tau_hat"]))}"><mrow>{MATH_HAT}<mo>=</mo>'
            f"<mfrac><mn>{s}</mn><mrow><mn>{s}</mn><mo>+</mo><mn>{k}</mn></mrow></mfrac>"
            f'<mo>=</mo><mn>{ph.tau(float(v["tau_hat"]))}</mn></mrow></math>')


def numbers_table(hour: str, v: dict[str, str], root: Path) -> str:
    """Every number of the figure with its item in worked_example.csv."""
    rows = [(f"Quantile {lv} (calibrated)", f"cal_q{lv}", ph.mwh(float(v[f"cal_q{lv}"])), "MWh")
            for lv in LEVELS]
    rows += [
        ("Realized generation", "y_realized", ph.mwh(float(v["y_realized"])), "MWh"),
        ("Day-ahead price (PTF)", "ptf", ph.tl(float(v["ptf"])), "TL/MWh"),
        ("Positive imbalance price", "imb_price_pos", ph.tl(float(v["imb_price_pos"])),
         "TL/MWh"),
        ("Negative imbalance price", "imb_price_neg", ph.tl(float(v["imb_price_neg"])),
         "TL/MWh"),
        ("Cost of a MWh beyond the bid", "c_surplus", ph.tl(float(v["c_surplus"])), "TL/MWh"),
        ("Cost of a MWh short of the bid", "c_short", ph.tl(float(v["c_short"])), "TL/MWh"),
        ("Mean cost beyond the bid, window", "mean_c_surplus_window",
         ph.tl(float(v["mean_c_surplus_window"])), "TL/MWh"),
        ("Mean cost short of the bid, window", "mean_c_short_window",
         ph.tl(float(v["mean_c_short_window"])), "TL/MWh"),
        ("τ̂", "tau_hat", ph.tau(float(v["tau_hat"])), ""),
        ("Bid at τ̂", "bid_tau_hat", ph.mwh(float(v["bid_tau_hat"])), "MWh"),
        ("Cost at τ̂", "cost_tau_hat", ph.tl(float(v["cost_tau_hat"])), "TL"),
        ("Bid at the median of this forecast", "bid_median", ph.mwh(float(v["bid_median"])),
         "MWh"),
        ("Cost at the median of this forecast", "cost_median", ph.tl(float(v["cost_median"])),
         "TL"),
    ]
    body = "".join(f'<tr><th scope="row">{esc(a)}</th><td><code>{esc(b)}</code></td>'
                   f'<td class="n">{c}</td><td>{esc(d)}</td></tr>' for a, b, c, d in rows)
    csv = base64.b64encode((root / dd.WORKED_EXAMPLE).read_bytes()).decode("ascii")
    return ('<details class="sources"><summary>Numbers and sources for this hour</summary>'
            f"<p>All values of the hour {esc(hour)} are read from "
            f"<code>{dd.WORKED_EXAMPLE.as_posix()}</code>; the same hour is in "
            f"<code>{dd.hourly_path('decision', 'wind').as_posix()}</code> and "
            f"<code>{dd.hourly_path('fan', 'wind').as_posix()}</code>. "
            f'<a download="worked_example.csv" href="data:text/csv;base64,{csv}">'
            "Download the CSV</a>.</p>"
            '<div class="table-wrap"><table><thead><tr><th scope="col">Value</th>'
            '<th scope="col">Item</th><th scope="col" class="n">Number</th>'
            '<th scope="col">Unit</th></tr></thead>'
            f"<tbody>{body}</tbody></table></div></details>")


def font_faces(root: Path = ROOT) -> str:
    faces = []
    for style, (name, weight) in FONTS.items():
        data = base64.b64encode((root / FONT_DIR / name).read_bytes()).decode("ascii")
        faces.append(f'@font-face{{font-family:"Literata";font-style:{style};'
                     f"font-weight:{weight};font-display:block;"
                     f'src:url(data:font/woff2;base64,{data}) format("woff2")}}')
    return "\n".join(faces)


def hour_data(root: Path = ROOT) -> str:
    hour, v = hour_items(root)
    return json.dumps({"hour": hour, "levels": LEVELS, "items": v}, ensure_ascii=False,
                      separators=(",", ":"))


def hero_html(h1: str, subtitle: str, note: str, intro: str, answer: str,
              root: Path = ROOT) -> str:
    """The first screen: headline, subtitle, the figure of one hour with its readout and notes,
    the intro and the 2026 answer. Text arguments are HTML."""
    hour, v = hour_items(root)
    window = window_text(v["window_first_day"], v["window_last_day"])
    s = ph.tl(float(v["mean_c_surplus_window"]))
    k = ph.tl(float(v["mean_c_short_window"]))
    hhmm = pd.Timestamp(hour).strftime("%H:%M")
    return f"""<section class="hero" aria-labelledby="title"><div class="wrap hero-grid">
<h1 id="title" tabindex="-1">{h1}</h1>
<p class="subtitle">{subtitle}</p>
<figure class="hour" aria-labelledby="hour-title">
<div class="plot-col"><div id="plot"><p class="nojs">The figure needs JavaScript; its numbers are in the table under “Numbers and sources for this hour”.</p></div>
<p class="fig-note">The grey bar splits the axis in proportion to the mean costs at {hhmm} on {esc(window)} of producing one MWh too much ({s} TL) and too little ({k} TL); the split is τ̂. Drag across the figure, or select it and use the arrow keys, to move the bid.</p>
<p class="fig-note">{note}</p></div>
<figcaption class="readout">
<h2 class="hour-title" id="hour-title">One hour of wind</h2>
<p class="when">{esc(ph.hour_title(hour))}, Türkiye time. LightGBM with weather forecasts, calibrated quantiles, 2025 <i>validation</i>. <i>Illustrative single hour, not evidence.</i></p>
{live_sentence(v)}
<p class="aside">One hour is only an illustration; the rule aims at a lower cost over many hours.</p>
<p class="frac-note">So the rule bids at</p>
{fraction(v)}
{numbers_table(hour, v, root)}
</figcaption>
</figure>
<p class="lede">{intro}</p>
<p class="answer">{answer}</p>
</div></section>"""
