"""Placeholders of src/site/content.md and the saved cells they are read from (D-56).

Every `{group.name}` in content.md is resolved here from cells of CSV files under reports/:
a cell is (file, row selector, column), the selector must match exactly one row, and the value
is only formatted, never estimated. No result number is written in this module. The files are
read with src/app/dashboard_data.read_report; the sentences reuse the helpers of
src/app/dashboard_story.py, so the site and the dashboard say the same thing.

Number formats as in Progress Report 2 and the dashboard: cost reductions and cost changes
with 2 decimals, coverage with 1 decimal, TL with a thousands separator (2 decimals for one
hour), MWh with 1 decimal, tau with 3 decimals; correlations with 3 decimals (THESIS_NOTES).

A placeholder whose fixed text states a direction ("lower", "raised", "more") checks the sign of
its cell and stops the build if the saved result says the opposite.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from src.app import dashboard_data as dd
from src.app import dashboard_story as story
from src.site import explore

ROOT = dd.ROOT
TEST_YEAR = 2026

RUN_INFO = dd.TEST_DIR / "run_info.csv"
ZERO_PRICE_HOURS = dd.POSTHOC_DIR / "solar_zero_price_hours.csv"
TAU_RELATION = dd.POSTHOC_DIR / "wind_tau_relation.csv"
WIND_DECISION = dd.hourly_path("decision", "wind")
WORKED_TIME = dd.WORKED_HOUR.isoformat()  # '2025-08-01T02:00:00+03:00'
# the baselines of reports/test/forecast_quality.csv (docs/FORECAST_SETUP.md section 3)
BASELINES = ("last_value", "same_hour_d2", "same_hour_d7", "climatology")
LGBM_B = "lightgbm_B_cal"  # LightGBM with weather forecasts, calibrated: the quantiles of our rule
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")


def reduction(x: float) -> str:
    """Cost reduction or change, 2 decimals: 0.0752834 -> '7.53%'."""
    return story.pct(x)


def coverage(x: float) -> str:
    """Coverage, 1 decimal: 0.647825 -> '64.8%'."""
    return story.pct(x, 1)


def tau(x: float) -> str:
    return f"{x:.3f}"


def mwh(x: float) -> str:
    return f"{x:,.1f}"


def tl(x: float) -> str:
    return f"{x:,.2f}"


def count(x: float) -> str:
    if float(x) != int(x):
        raise ValueError(f"not a count: {x}")
    return f"{int(x):,}"


def corr(x: float) -> str:
    return f"{x:.3f}"


def day_text(ts: pd.Timestamp) -> str:
    return f"{ts.day} {MONTHS[ts.month - 1]} {ts.year}"


def hour_text(value: str) -> str:
    """'2025-08-01T02:00:00+03:00' -> '1 August 2025 at 02:00 (Türkiye time)'."""
    ts = pd.Timestamp(value).tz_convert(dd.TZ)
    return f"{day_text(ts)} at {ts:%H:%M} (Türkiye time)"


def hour_title(value: str) -> str:
    """'2025-08-01T02:00:00+03:00' -> '1 August 2025, 02:00' (chart title)."""
    ts = pd.Timestamp(value).tz_convert(dd.TZ)
    return f"{day_text(ts)}, {ts:%H:%M}"


def period_text(first: str, last: str) -> str:
    """'2026-01-01', '2026-09-30' -> '1 January to 30 September 2026'."""
    a, b = pd.Timestamp(first), pd.Timestamp(last)
    start = day_text(a) if a.year != b.year else f"{a.day} {MONTHS[a.month - 1]}"
    return f"{start} to {day_text(b)}"


@dataclass(frozen=True)
class Cell:
    """One value of a saved CSV: the row where every `where` column equals its value (compared
    as text) and the column `column`."""

    file: Path  # relative to the repository root, under reports/
    where: tuple[tuple[str, str], ...]
    column: str

    def selector(self) -> str:
        return ", ".join(f"{k} = {v}" for k, v in self.where)

    def read(self, root: Path = ROOT, frames: dict[Path, pd.DataFrame] | None = None) -> Any:
        frames = {} if frames is None else frames
        if self.file not in frames:
            frames[self.file] = dd.read_report(self.file, root)
        frame = frames[self.file]
        mask = pd.Series(True, index=frame.index)
        for col, value in self.where:
            mask &= frame[col].astype(str) == str(value)
        rows = frame.loc[mask, self.column]
        if len(rows) != 1:
            raise ValueError(f"{self.file} [{self.selector()}] {self.column}: {len(rows)} rows")
        value = rows.iloc[0]
        if pd.isna(value):
            raise ValueError(f"{self.file} [{self.selector()}] {self.column}: empty")
        return value.item() if hasattr(value, "item") else value


def cell(file: Path, where: Mapping[str, object], column: str) -> Cell:
    return Cell(file, tuple((k, str(v)) for k, v in where.items()), column)


def comparison(key: str, column: str) -> Cell:
    """A column of one of the five main comparisons (src/app/dashboard_story.py)."""
    return cell(dd.COMPARISONS, story.MAIN_COMPARISONS[key][1], column)


def quality(case: str, method: str, column: str) -> Cell:
    return cell(dd.FORECAST_QUALITY, {"case": case, "method": method}, column)


def worked(item: str, column: str = "value") -> Cell:
    return cell(dd.WORKED_EXAMPLE, {"item": item}, column)


def wind_hour(column: str) -> Cell:
    return cell(WIND_DECISION, {"time": WORKED_TIME}, column)


def totals(case: str, arm: str, column: str) -> Cell:
    return cell(dd.DECISION_TOTALS, {"family": "lightgbm", "case": case, "track": "B",
                                     "arm": arm}, column)


Render = Callable[[dict[str, Any], Path], str]


@dataclass(frozen=True)
class Placeholder:
    key: str
    cells: dict[str, Cell]
    render: Render
    how: str  # how the text is formed from the cells
    files: tuple[Path, ...] = ()  # read as a whole, for a value that is not one cell


def require(ok: bool, message: str) -> None:
    """Stop the build when the fixed text of content.md would contradict a saved result."""
    if not ok:
        raise ValueError(f"content.md would be wrong: {message}")


def positive_reduction(v: dict[str, Any], _root: Path) -> str:
    require(v["reduction"] > 0, "the text says 'lower ... cost'")
    return reduction(v["reduction"])


def verdict(v: dict[str, Any], _root: Path) -> str:
    return story.reading(str(v["category"]), bool(v["fragile"]))


def cost_increase(v: dict[str, Any], _root: Path) -> str:
    require(v["reduction"] < 0, "the text says the cost was 'raised'")
    return reduction(-v["reduction"])


def verdict_cells(key: str) -> dict[str, Cell]:
    y = TEST_YEAR
    return {"category": comparison(key, f"category_1d_{y}"),
            "fragile": comparison(key, f"fragile_{y}")}


# reading of a comparison -> what it did to the cost, for '... the cost'
EFFECT = {"supported": "lowered", "contradicted": "raised",
          "no clear difference": "made no clear difference to"}


def effect(v: dict[str, Any], _root: Path) -> str:
    require(not v["fragile"], "the text gives this reading without the word 'fragile'")
    return EFFECT[str(v["category"])]


def window(days: int) -> dict[str, Cell]:
    """The sensitivity run of our wind rule with another window behind tau-hat."""
    where = {"analysis": "tau_window", "setting": f"{days} days", "family": "lightgbm",
             "case": "wind", "track": "B"}
    return {name: cell(dd.SENSITIVITY, where, f"{column}_{TEST_YEAR}") for name, column in
            (("reduction", "reduction"), ("low", "reduction_ci_low"),
             ("high", "reduction_ci_high"))}


def window_reduction(v: dict[str, Any], _root: Path) -> str:
    require(v["low"] <= 0 <= v["high"], "the text says 'each 95% interval includes zero'")
    return reduction(v["reduction"])


def primary_sentence(v: dict[str, Any], _root: Path) -> str:
    red = v["reduction"]
    return (f"In the {dd.PERIODS[TEST_YEAR]}, our rule {story.cut_or_raised(red)} the wind "
            f"imbalance cost by {story.amount(red)} against the point-forecast bid (95% "
            f"interval of the reduction {reduction(v['low'])} to {reduction(v['high'])}, "
            f"1-day blocks; reading: {verdict(v, _root)}).")


def decomposition(case: str) -> Render:
    """The sentence of the dashboard's cost-saving page (dashboard_story.cost_answer)."""
    def render(_v: dict[str, Any], root: Path) -> str:
        return story.cost_answer(dd.read_report(dd.DECISION_TOTALS, root),
                                 dd.read_report(dd.COMPARISONS, root), case, TEST_YEAR)
    return render


def decomposition_cells(case: str) -> dict[str, Cell]:
    y = TEST_YEAR
    cal, rule = story.CALIBRATION_KEY[case], story.RULE_KEY[case]
    return {"tau_step": totals(case, "tau_uncal", f"reduction_vs_median_uncal_{y}"),
            "calibration": comparison(cal, f"reduction_{y}"),
            "calibration_category": comparison(cal, f"category_1d_{y}"),
            "calibration_fragile": comparison(cal, f"fragile_{y}"),
            "rule": comparison(rule, f"reduction_{y}"),
            "rule_category": comparison(rule, f"category_1d_{y}"),
            "rule_fragile": comparison(rule, f"fragile_{y}")}


def lgbm_vs_best_baseline(v: dict[str, Any], _root: Path) -> str:
    best = min(v[b] for b in BASELINES)
    red = 1 - v["lgbm"] / best
    require(red > 0, "the text says the pinball loss was 'lower than the best baseline'")
    return reduction(red)


def uncal_lower_clause(v: dict[str, Any], _root: Path) -> str:
    """A clause for the end of the pinball takeaway when the uncalibrated quantiles had the
    lower pinball loss; nothing (the clause is left out) when they did not."""
    if v["uncal"] < v["cal"]:
        return (f"; in {TEST_YEAR} the uncalibrated version was lower still "
                f"({mwh(v['uncal'])} MWh)")
    return ""


def pinball_vs_baselines(case: str) -> dict[str, Cell]:
    y = TEST_YEAR
    return {"lgbm": quality(case, LGBM_B, f"pinball_mwh_{y}"),
            **{b: quality(case, b, f"pinball_mwh_{y}") for b in BASELINES}}


def worked_diff(v: dict[str, Any], _root: Path) -> str:
    diff = v["cost_rule"] - v["cost_point"]
    require(diff > 0, "the text says the rule cost 'more' in this hour")
    return tl(diff)


def git_commit(_v: dict[str, Any], root: Path) -> str:
    return dd.git_commit(root) or "unknown"


def year_placeholders(case: str) -> list[Placeholder]:
    """The sentence under the year of the explorer: a count of days, and the total of 2025."""
    arm = f"tau_{dd.WHATIF_KIND[case]}"  # the bid the explorer shows as ours
    files = (dd.hourly_path("decision", case),)
    how = f"count of days: sum of cost_{arm} of the day below the sum of cost_median_uncal"
    return [
        Placeholder(f"year.{case}_cheaper", {},
                    lambda _v, root: count(explore.cheaper_days(case, root)[0]), how, files),
        Placeholder(f"year.{case}_days", {},
                    lambda _v, root: count(explore.cheaper_days(case, root)[1]),
                    "count of days with a forecast", files),
        Placeholder(f"year.{case}_total",
                    {"reduction": totals(case, arm, "reduction_vs_median_uncal_2025")},
                    lambda v, _root: (f"{reduction(abs(v['reduction']))} "
                                      f"{'less' if v['reduction'] > 0 else 'more'}"),
                    "2 decimals; 'less' for a reduction, 'more' for an increase")]


def one(fmt: Callable[[Any], str]) -> Render:
    return lambda v, _root: fmt(v["value"])


def _placeholders() -> dict[str, Placeholder]:
    y = TEST_YEAR
    items = [
        Placeholder("primary.reduction_2026",
                    {"reduction": comparison("wind_rule", f"reduction_{y}")},
                    positive_reduction, "reduction, 2 decimals; must be positive"),
        Placeholder("primary.verdict_2026", verdict_cells("wind_rule"), verdict,
                    "reading with 1-day blocks, ', fragile' if fragile"),
        Placeholder("wind_cal.effect_2026", verdict_cells("wind_calibration"), effect,
                    "the reading in words"),
        Placeholder("solar_rule.effect_2026", verdict_cells("solar_rule"), effect,
                    "the reading in words"),
        Placeholder("weather_wind.reduction_2026",
                    {"reduction": comparison("wind_weather", f"reduction_{y}")},
                    positive_reduction, "reduction, 2 decimals; must be positive"),
        Placeholder("weather_wind.verdict_2026", verdict_cells("wind_weather"), verdict,
                    "reading with 1-day blocks, ', fragile' if fragile"),
        Placeholder("solar_cal.cost_increase_2026",
                    {"reduction": comparison("solar_calibration", f"reduction_{y}")},
                    cost_increase, "minus the reduction, 2 decimals; reduction must be negative"),
        Placeholder("solar_cal.verdict_2026", verdict_cells("solar_calibration"), verdict,
                    "reading with 1-day blocks, ', fragile' if fragile"),
        Placeholder("solar_cal.cost_change_2026",
                    {"reduction": comparison("solar_calibration", f"reduction_{y}")},
                    lambda v, _root: story.signed(-v["reduction"]),
                    "cost change = −reduction, signed, 2 decimals (+: cost rose), as in the "
                    "decomposition sentence"),
        Placeholder("we.datetime", {"value": worked("tau_hat", "hour")}, one(hour_text),
                    "hour of the worked example, Türkiye time"),
        Placeholder("we.hour", {"value": worked("tau_hat", "hour")}, one(hour_title),
                    "hour of the worked example, for the chart title"),
        Placeholder("we.tau_hat", {"value": worked("tau_hat")}, one(lambda x: tau(float(x))),
                    "3 decimals"),
        Placeholder("we.bid_tau", {"value": worked("bid_tau_hat")},
                    one(lambda x: mwh(float(x))), "MWh, 1 decimal (arm tau_cal)"),
        Placeholder("we.bid_point", {"value": wind_hour("bid_median_uncal")}, one(mwh),
                    "MWh, 1 decimal (arm median_uncal, the point-forecast bid)"),
        Placeholder("we.realized", {"value": worked("y_realized")},
                    one(lambda x: mwh(float(x))), "MWh, 1 decimal"),
        Placeholder("we.diff_vs_point",
                    {"cost_rule": wind_hour("cost_tau_cal"),
                     "cost_point": wind_hour("cost_median_uncal")},
                    worked_diff, "cost_rule − cost_point, TL, 2 decimals; must be positive"),
        Placeholder("pinball.lgbm_b_wind_2026", {"value": quality("wind", LGBM_B,
                                                                  f"pinball_mwh_{y}")},
                    one(mwh), "MWh, 1 decimal (LightGBM B, calibrated)"),
        Placeholder("pinball.lgbm_b_vs_best_baseline_2026", pinball_vs_baselines("wind"),
                    lgbm_vs_best_baseline,
                    "1 − lgbm / (lowest of the four baselines), 2 decimals; must be positive"),
        Placeholder("pinball.lgbm_b_solar_2026", {"value": quality("solar", LGBM_B,
                                                                   f"pinball_mwh_{y}")},
                    one(mwh), "MWh, 1 decimal (LightGBM B, calibrated, solar)"),
        Placeholder("pinball.lgbm_b_vs_best_baseline_solar_2026", pinball_vs_baselines("solar"),
                    lgbm_vs_best_baseline,
                    "1 − lgbm / (lowest of the four solar baselines), 2 decimals; must be "
                    "positive"),
        Placeholder("pinball.uncal_lower_solar_2026",
                    {"cal": quality("solar", LGBM_B, f"pinball_mwh_{y}"),
                     "uncal": quality("solar", "lightgbm_B_uncal", f"pinball_mwh_{y}")},
                    uncal_lower_clause,
                    "'; in 2026 the uncalibrated version was lower still (uncal MWh, 1 "
                    "decimal)' if uncal < cal, else empty"),
        Placeholder("cov.wind_uncal_2026",
                    {"value": quality("wind", "lightgbm_B_uncal", f"coverage_80_{y}")},
                    one(coverage), "1 decimal"),
        Placeholder("cov.wind_cal_2026",
                    {"value": quality("wind", "lightgbm_B_cal", f"coverage_80_{y}")},
                    one(coverage), "1 decimal"),
        Placeholder("cov.solar_uncal_2026",
                    {"value": quality("solar", "lightgbm_B_uncal", f"coverage_80_{y}")},
                    one(coverage), "1 decimal"),
        Placeholder("cov.solar_cal_2026",
                    {"value": quality("solar", "lightgbm_B_cal", f"coverage_80_{y}")},
                    one(coverage), "1 decimal"),
        Placeholder("primary.sentence_2026",
                    {"reduction": comparison("wind_rule", f"reduction_{y}"),
                     "low": comparison("wind_rule", f"reduction_ci_low_1d_{y}"),
                     "high": comparison("wind_rule", f"reduction_ci_high_1d_{y}"),
                     **verdict_cells("wind_rule")},
                    primary_sentence, "sentence; reductions with 2 decimals"),
        Placeholder("decomposition.wind_2026", decomposition_cells("wind"),
                    decomposition("wind"),
                    "dashboard_story.cost_answer; steps as cost changes (+: cost rose)"),
        Placeholder("decomposition.solar_2026", decomposition_cells("solar"),
                    decomposition("solar"),
                    "dashboard_story.cost_answer; steps as cost changes (+: cost rose)"),
        Placeholder("posthoc.zero_hours_2025",
                    {"value": cell(ZERO_PRICE_HOURS, {"month": "all", "year": 2025},
                                   "hours_ptf_le_1")}, one(count), "count"),
        Placeholder("posthoc.zero_hours_2026",
                    {"value": cell(ZERO_PRICE_HOURS, {"month": "all", "year": 2026},
                                   "hours_ptf_le_1")}, one(count), "count"),
        Placeholder("posthoc.corr_2025",
                    {"value": cell(TAU_RELATION, {"year": 2025}, "pearson")}, one(corr),
                    "Pearson, 3 decimals"),
        Placeholder("posthoc.corr_2026",
                    {"value": cell(TAU_RELATION, {"year": 2026}, "pearson")}, one(corr),
                    "Pearson, 3 decimals"),
        *(Placeholder(f"window.reduction_{days}_2026", window(days), window_reduction,
                      "reduction, 2 decimals; its 95% interval must include zero")
          for days in (7, 14, 60)),
        *(p for case in explore.CASES for p in year_placeholders(case)),
        Placeholder("test.period",
                    {"first": cell(RUN_INFO, {"period": "2026 (test)"}, "first_day"),
                     "last": cell(RUN_INFO, {"period": "2026 (test)"}, "last_day")},
                    lambda v, _root: period_text(v["first"], v["last"]), "first to last day"),
        Placeholder("site.disclaimer", {}, lambda _v, _root: dd.DISCLAIMER,
                    "the disclaimer of the dashboard (src/app/dashboard_data.DISCLAIMER)"),
        Placeholder("git.commit", {}, git_commit,
                    "short id of the checked-out commit, read from .git (not a CSV)"),
    ]
    return {p.key: p for p in items}


PLACEHOLDERS: dict[str, Placeholder] = _placeholders()


def read_cells(key: str, root: Path = ROOT,
               frames: dict[Path, pd.DataFrame] | None = None) -> dict[str, Any]:
    return {name: c.read(root, frames) for name, c in PLACEHOLDERS[key].cells.items()}


def resolve(key: str, root: Path = ROOT,
            frames: dict[Path, pd.DataFrame] | None = None) -> str:
    if key not in PLACEHOLDERS:
        raise KeyError(f"placeholder {{{key}}} has no source in src/site/placeholders.py")
    p = PLACEHOLDERS[key]
    return p.render(read_cells(key, root, frames), root)


def resolve_all(keys: list[str], root: Path = ROOT) -> dict[str, str]:
    frames: dict[Path, pd.DataFrame] = {}
    return {k: resolve(k, root, frames) for k in keys}


def source_table(root: Path = ROOT) -> pd.DataFrame:
    """One row per cell: placeholder, file, selector, column, raw value and the text shown."""
    frames: dict[Path, pd.DataFrame] = {}
    rows = []
    for key, p in PLACEHOLDERS.items():
        text = resolve(key, root, frames)
        cells = p.cells or {"": None}
        for name, c in cells.items():
            rows.append({"placeholder": key, "cell": name,
                         "file": (c.file.as_posix() if c else
                                  ", ".join(f.as_posix() for f in p.files) or ".git (HEAD)"),
                         "selector": c.selector() if c else "",
                         "column": c.column if c else "",
                         "value": c.read(root, frames) if c else "", "how": p.how,
                         "text": text})
    return pd.DataFrame(rows)


def main() -> None:
    """Print the placeholder-source table."""
    import sys

    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  # τ̂ and − on Windows
    table = source_table().drop(columns=["how"])
    with pd.option_context("display.max_rows", None, "display.max_colwidth", 70,
                           "display.width", 250):
        print(table.to_string(index=False))


if __name__ == "__main__":
    main()
