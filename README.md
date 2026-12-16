# Probabilistic Forecasting of Wind and Solar Generation and Its Decision Value

Course project (Mathematical Engineering, Multidisciplinary Design Project).

**Research question:** Do calibrated probabilistic forecast intervals reduce the imbalance cost of day-ahead bidding compared with a single point forecast?

Main case: hourly wind generation in Türkiye. Second case: solar generation (daytime hours only). Data: EPIAS Transparency Platform (generation, day-ahead price, imbalance prices) and Open-Meteo weather forecasts (ECMWF IFS single runs). Models: simple baselines, linear quantile regression and LightGBM quantile models, with and without weather forecasts, quantile-level conformal calibration, and a decision simulation of the imbalance cost of day-ahead bids.

This is a course project and a retrospective analysis. It is not a real trading system and gives no investment advice.

## Setup

```
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
copy .env.example .env   # then fill in EPTR_USERNAME and EPTR_PASSWORD (EPIAS account)
```

`.env` holds the EPIAS credentials and is never committed. The weather API needs no key.

## Data

The `data/` folder is **not** in this repository (raw downloads, intermediate files and the hourly master table are ignored by git). All data are rebuilt with the scripts, in this order:

```
python -m src.data.fetch_epias --services gen mcp imb lep cons uevm --start 2020-01 --end 2026-09
python -m src.data.fetch_epias --services kgup eak --start 2020-01 --end 2026-09
python -m src.data.fetch_weather --start 2024-03 --end 2026-09
python -m src.data.build_master
python -m src.features.build_features
python -m src.models.run_baselines
python -m src.models.run_linear_quantile
python -m src.models.run_lightgbm
python -m src.models.run_calibration --family linear
python -m src.models.run_calibration --family lightgbm
python -m src.decision.simulate
python -m src.evaluation.crossing_depth
python -m src.models.run_solar_seasonal
python -m src.decision.sensitivity
python -m src.evaluation.run_test --period validation
python -m src.evaluation.run_test --period test      # the single test run (D-38)
python -m src.evaluation.run_test --combine
python -m src.evaluation.deviation_1     # Deviation 1 of the test plan
python -m src.evaluation.posthoc         # post-hoc diagnostics, not pre-registered
python -m src.evaluation.posthoc_price   # post-hoc: solar residuals at PTF <= 1, not pre-registered
python -m src.evaluation.reproduce_preregistered  # rerun 2025 and 2026, compare with the saved results (D-51)
python -m src.evaluation.solver_stall    # stall rule of the solver on the Deviation 1 levels (D-51)
```

Downloads are saved as monthly raw files and checked by row count (`reports/data_audit/fetch_log.csv`). Results (tables and figures) are written to `reports/`, which is in the repository. Until the end of the project, the model scripts read data up to 2025 only; the test year 2026 is used once at the end (`docs/DECISIONS.md`, D-38).

## Dashboard

A read-only Streamlit dashboard (D-52 to D-55) shows the saved results. It needs only the environment of the setup above (`streamlit` is in `requirements.txt`) and the files under `reports/`, which are in the repository; it does not need `data/` or `.env`.

```
streamlit run app/Summary.py
```

Run it from the repository root: Streamlit then also reads `.streamlit/config.toml` (viewer toolbar, no Deploy button) and prints the local address (by default http://localhost:8501). The entry page `app/Summary.py` appears as "Summary" in the sidebar.

Four pages in story order (D-55). Each asks a question, answers it in one sentence built from the saved files, shows one main chart (LightGBM B) and keeps everything else in closed "Details" sections. The bids have plain names (technical name in the tooltip): point-forecast bid (median) = `median_uncal`, our rule: τ̂ bid (calibrated) = `tau_cal`, τ̂ bid (uncalibrated) = `tau_uncal`, median bid (calibrated) = `median_cal`, perfect-foresight bound (not achievable) = `oracle_cal`.

- **Summary: did the τ̂ bid reduce imbalance cost?** Three cards of the 2026 pre-registered test (primary result, weather forecasts, solar calibration) and the five main comparisons with their 95% intervals. Details: the numbers and how to read the dashboard.
- **One hour step by step (2025 validation):** the cost ratio τ̂, the bids and the outcome of one hour (against the point-forecast bid and against the median of the same distribution), the forecast distribution of the hour with the bids read off it, and the day around it; default 2025-08-01 02:00, the hour of the worked example. Details: all bids of the hour, the worked example check and a view of up to 31 days.
- **Reliability (2025 and 2026):** reliability of the quantiles, uncalibrated and calibrated. Details: other models, monthly coverage, forecast quality, frozen calibration windows.
- **Cost saving (2025 and 2026):** total cost of the five bids. Details: all models and tracks, all pre-registered comparisons, sensitivity analyses, τ by hour, post-hoc diagnostics (labelled "post-hoc, not pre-registered") and an exploratory what-if of a fixed τ (2025 only).

Data scope: the hourly view covers the validation year 2025 only, LightGBM B, wind and solar (`reports/dashboard/`, written by `python -m src.app.export_dashboard_data`; solar uncalibrated only). The hourly outputs of 2026 were not stored, so 2026 is shown only through the saved summaries in `reports/test/` (DATA_NOTES 27.1).

Read-only: the dashboard reads only files under `reports/` (and the git HEAD for the commit id in the footer). It trains no model, produces no forecast and computes nothing for 2026. `tests/test_dashboard_app.py` runs every page and checks that no model code is loaded, even indirectly, and that no file is written. Code: `app/` (entry page, pages and a thin caching layer) and `src/app/` (data, sentence and chart functions).

## Project site

A static, single-file version of the main results for the CD (D-56, D-58; it may be replaced by a Streamlit story page): `reports/site/index.html`. Open it by double click in a browser; it works offline and loads nothing from outside the file (styles, the Literata fonts, the charts as inline SVG and the data of each chart as CSV are embedded). It has three views, shown one at a time by a small inline script from the address: `#/` the story (an interactive figure of one hour, then the chapters from the problem to the solar case and the limitations), `#/data` (every chart with its table, sources and CSV, the list of files read, and More results: all pre-registered comparisons, sensitivity analyses, τ by hour, monthly coverage, reliability of all models, forecast quality, frozen calibration windows and the post-hoc tables) and `#/about`. Rebuild it from the repository root:

```
python -m src.site.build_site
```

The text, including the chart titles, is `src/site/content.md`. Every result number in it is a placeholder read from a CSV under `reports/`; `src/site/placeholders.py` gives the file, row and column of each (`python -m src.site.placeholders` prints the table). The charts are the dashboard charts of `src/app/dashboard_charts.py`, drawn in the site's font and colours by `src/site/chart_theme.py` with `vl-convert-python` (the dashboard itself is unchanged); the hour of the opening figure is `src/site/hero.py`; the design is described in `docs/SITE_DESIGN.md`. Each chart has the tabs Chart, Table, Sources and Download CSV and a one-sentence takeaway built from the saved files. Like the dashboard, the builder trains no model and computes nothing for 2026; two builds from the same commit give the same file (`tests/test_site.py`, `tests/test_site_hero.py`). With Edge or Chrome installed, the tests also open the page headless at 1280, 1024, 768 and 390 px (no view wider than the window, switches, the dialog of the Data view, the sticky figure, focus, and the bid of the opening figure at every handle position against `src.decision.costs`); `python -m tests.site_probe reports/site/index.html 390 OUT_DIR` prints the same check and saves a screenshot of every view. The fonts are subsets of Literata (SIL Open Font License 1.1, `src/site/fonts/OFL.txt`); `python -m src.site.subset_fonts DIR` rebuilds them from the upstream font files in `DIR`.

## Layout

- `src/data/`: download, audits, master table, weather alignment.
- `src/features/`: information set at the forecast origin, capacity normalization, feature table.
- `src/models/`: baselines, linear quantile regression, LightGBM, calibration.
- `src/decision/`: imbalance cost and decision simulation.
- `src/evaluation/`: reliability and crossing of quantiles.
- `src/app/` and `app/`: export of the hourly dashboard data and the read-only dashboard.
- `src/site/`: static project site (page text, placeholders and builder).
- `tests/`: `pytest` tests (data checks, leakage, quantile order, decision functions).
- `reports/`: tables and figures produced by the scripts.
- `docs/`: `PLAN.md` (plan), `FORECAST_SETUP.md` (what is forecast, when and with which information), `DECISIONS.md` (decisions), `TEST_PLAN.md` (pre-registered test plan for 2026), `DATA_NOTES.md` (data notes and results), `AI_USAGE.md` (use of AI tools).

## Status

Validation year 2025: data, baselines, linear quantile regression, LightGBM, calibration, decision simulation, crossing size, seasonal calibration for solar and sensitivity analyses (tau window, weather run, solar daytime threshold) are done. Test year 2026: run once by `docs/TEST_PLAN.md` (`reports/test/`, DATA_NOTES section 25); Deviation 1 closed without a corrected result (D-50); post-hoc diagnostics and code safety checks in DATA_NOTES section 26. Modelling is closed. Read-only dashboard in `app/` (see Dashboard). Static project site prototype in `reports/site/` (see Project site). Not done yet: the report.

## Attribution

Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the underlying forecasts are ECMWF IFS runs. Changes made: forecasts were shifted in time to match the generation hours, averaged over locations and transformed (for example the cube of the wind speed); see `docs/DATA_NOTES.md` sections 13 to 17. Generation and price data from the EPIAS Transparency Platform.
