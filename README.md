# Probabilistic Forecasting of Wind and Solar Generation and Its Decision Value

Course project (Mathematical Engineering, Multidisciplinary Design Project).

**Research question:** Do calibrated probabilistic forecast intervals reduce the imbalance cost of day-ahead bidding compared with a single point forecast?

Main case: hourly wind generation in Türkiye. Second case: solar generation (daytime hours only). Data: EPIAS Transparency Platform (generation, day-ahead price, imbalance prices) and Open-Meteo weather forecasts (ECMWF IFS single runs). Models: simple baselines, linear quantile regression and LightGBM quantile models, with and without weather forecasts, quantile-level conformal calibration, and a decision simulation of the imbalance cost of day-ahead bids.

This is a course project and a retrospective analysis. It is not a real trading system and gives no investment advice.

## Quick start

**To look at the results, open `reports/site/index.html` with a double click.** The page opens in the browser at once; nothing has to be installed. If the project came as a zip, unpack it into a folder of your own first.

The dashboard and the tests need Python 3.11 or newer (the project uses 3.13), but no data download and no account. Run the commands in a terminal in the repository root (the folder of this file). Windows:

```
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m streamlit run app/Summary.py
.venv\Scripts\python -m pytest
```

If `py` is not found, use `python` in the first command. The third command opens the dashboard in the browser (Ctrl+C in the terminal stops it), the fourth runs the tests (about 4 minutes).

On macOS and Linux use `python3 -m venv .venv` and `.venv/bin/python`; on macOS, LightGBM also needs `brew install libomp`. In the sections below, `python` and `streamlit` are those of this environment.

## Data

The `data/` folder is **not** in this repository. It is handed over as a separate folder, `wind-solar-forecast-data`: copy the folder `data` from there into this folder (next to this README), and every step below except the three downloads runs. A step that does not find its data stops with a message that says so.

To download the data again instead: the EPIAS downloads need an account of the Transparency Platform; copy `.env.example` to `.env` and fill in `EPTR_USERNAME` and `EPTR_PASSWORD`. `.env` is never committed. The weather API needs no key, but its daily limit spreads the weather download over about 2 days (`docs/DATA_NOTES.md`, section 14.2).

The data and the model results are rebuilt with these scripts, in this order. Start them as modules from the repository root, as written here, not by file path:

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
python -m src.evaluation.posthoc         # post-hoc diagnostics, not pre-registered
python -m src.evaluation.posthoc_price   # post-hoc: solar residuals at PTF <= 1, not pre-registered
python -m src.evaluation.reproduce_preregistered  # rerun 2025 and 2026, compare with the saved results (D-51)
python -m src.evaluation.solver_stall    # stall rule of the solver on the Deviation 1 levels (D-51)
```

`python -m src.evaluation.deviation_1` (Deviation 1 of the test plan) is left out on purpose: its saved tables in `reports/test/deviation_1/` come from the solver before D-51 (commit 9aefcd6) and are kept as they are; with the current solver it writes different tables (`docs/DATA_NOTES.md`, section 26.4).

Downloads are saved as monthly raw files and checked by row count (`reports/data_audit/fetch_log.csv`). Results (tables and figures) are written to `reports/`, which is in the repository. Until the end of the project, the model scripts read data up to 2025 only; the test year 2026 is used once at the end (`docs/DECISIONS.md`, D-38).

## Dashboard

A read-only Streamlit dashboard (D-52 to D-55, D-60) shows the saved results. It needs only the environment of the quick start (`streamlit` is in `requirements.txt`) and the files under `reports/`, which are in the repository; it does not need `data/` or `.env`.

```
streamlit run app/Summary.py
```

Run it from the repository root: Streamlit then also reads `.streamlit/config.toml` (dark theme, viewer toolbar, no Deploy button, no e-mail question at the first start) and prints the address, by default http://127.0.0.1:8501, which works only on the computer that runs the dashboard (D-63). The entry page `app/Summary.py` appears as "Summary" in the sidebar.

Four pages in story order (D-55). Each asks a question, answers it in one sentence built from the saved files, shows one main chart (LightGBM B) and keeps everything else in closed "Details" sections, which are computed only while they are open. The choice between wind and solar is kept from page to page. The bids have plain names (technical name in the tooltip): point-forecast bid (median) = `median_uncal`, our rule: τ̂ bid (calibrated) = `tau_cal`, τ̂ bid (uncalibrated) = `tau_uncal`, median bid (calibrated) = `median_cal`, perfect-foresight bound (not achievable) = `oracle_cal`.

- **Summary: did the τ̂ bid reduce imbalance cost?** Three cards of the 2026 pre-registered test (primary result, weather forecasts, solar calibration) and the five main comparisons with their 95% intervals. Details: the numbers and how to read the dashboard (key terms, labels, colors, data scope).
- **One hour step by step (2025 validation):** the cost ratio τ̂, the bids and the outcome of one hour (against the point-forecast bid and against the median of the same distribution), the forecast distribution of the hour with the bids read off it, and the day around it; default 2025-08-01 02:00, the hour of the worked example. A slider moves through the hours of the day, and the menu "Example hours" opens the worked example and the hours of 2025 with the largest saving and the largest extra cost against the point-forecast bid. Details: all bids of the hour, a view of up to 31 days, the worked example check and the sources of the hourly data.
- **Reliability (2025 and 2026):** the share of hours inside the 80% and 90% intervals, before and after calibration, and the reliability of the quantiles. Details: other models, monthly coverage, forecast quality, frozen calibration windows.
- **Cost saving (2025 and 2026):** the effect of bidding at τ̂, of the calibration and of both steps together, and the total cost of the five bids. Details: all models and tracks, all pre-registered comparisons, sensitivity analyses, τ by hour, post-hoc diagnostics (labelled "post-hoc, not pre-registered") and an exploratory what-if of a fixed τ (2025 only).

Data scope: the hourly view covers the validation year 2025 only, LightGBM B, wind and solar (`reports/dashboard/`, written by `python -m src.app.export_dashboard_data`; solar uncalibrated only). The hourly outputs of 2026 were not stored, so 2026 is shown only through the saved summaries in `reports/test/` (DATA_NOTES 27.1).

Read-only: the dashboard reads only files under `reports/` (and the git HEAD for the commit id in the footer). It trains no model, produces no forecast and computes nothing for 2026. `tests/test_dashboard_app.py` runs every page and checks that no model code is loaded, even indirectly, and that no file is written. Code: `app/` (entry page, pages and a thin caching layer) and `src/app/` (data, sentence and chart functions).

## Project site

`reports/site/index.html` presents the main results on one page (D-56, D-58, D-61, D-62). Open it with a double click: it works offline and loads nothing from outside the file. It has three views:

- **The story:** the question, five days of wind and the findings of the 2026 test, the method in four steps, then eight chapters from the problem to the limitations. In chapter 2 the reader moves the bid of one hour and sees its cost. Printed, the story takes about ten A4 pages.
- **Data:** any day of 2025 with its forecast, bids, generation and cost; the main charts; the results the story leaves out (all pre-registered comparisons, sensitivity analyses, τ by hour, monthly coverage, reliability of all models, forecast quality, calibration windows, post-hoc tables); the files read.
- **About:** the weather places on a map, one day of bids on a line of time, seven years of generation, the words used, sources and licences.

Each chart has the tabs Chart, Table, Sources and Download CSV. Rebuild the page from the repository root:

```
python -m src.site.build_site
```

The text is `src/site/content.md`. Every result number in it is a placeholder read from a CSV under `reports/`; `python -m src.site.placeholders` prints the file, row and column of each. The charts are those of `src/app/dashboard_charts.py`, redrawn in the site's font and colours by `src/site/chart_theme.py`. Like the dashboard, the builder trains no model and computes nothing for 2026, and two builds from the same commit give the same file. The design is described in `docs/SITE_DESIGN.md`.

With Edge or Chrome installed, the tests (`tests/test_site*.py`) also open the page at four window widths and compare what it shows with the saved files, for example every day of 2025 and every position of the bid in chapter 2. `python -m tests.site_probe reports/site/index.html 390 OUT_DIR` runs the layout check alone and saves a picture of every view.

The font is a subset of Literata (SIL Open Font License 1.1, `src/site/fonts/OFL.txt`; `python -m src.site.subset_fonts DIR` rebuilds it from the upstream files in `DIR`). The outline of Türkiye is from Natural Earth (public domain).

## Layout

- `src/data/`: download, audits, master table, weather alignment.
- `src/features/`: information set at the forecast origin, capacity normalization, feature table.
- `src/models/`: baselines, linear quantile regression, LightGBM, calibration.
- `src/decision/`: imbalance cost and decision simulation.
- `src/evaluation/`: reliability and crossing of quantiles.
- `src/app/` and `app/`: export of the hourly dashboard data and the read-only dashboard.
- `src/site/`: project site (page text, placeholders, figures and builder).
- `tests/`: `pytest` tests (data checks, leakage, quantile order, decision functions).
- `reports/`: tables and figures produced by the scripts; `reports/environment/` lists the package versions of the model runs.
- `docs/`: `PLAN.md` (plan), `FORECAST_SETUP.md` (what is forecast, when and with which information), `DECISIONS.md` (decisions), `TEST_PLAN.md` (pre-registered test plan for 2026), `DATA_NOTES.md` (data notes and results), `DATA_DICTIONARY.md` (columns of the master table), `THESIS_NOTES.md` (notes for the report), `SITE_DESIGN.md` (design of the project site), `AI_USAGE.md` (use of AI tools).

## Status

Validation year 2025: data, baselines, linear quantile regression, LightGBM, calibration, decision simulation, crossing size, seasonal calibration for solar and sensitivity analyses (tau window, weather run, solar daytime threshold) are done. Test year 2026: run once by `docs/TEST_PLAN.md` (`reports/test/`, DATA_NOTES section 25); Deviation 1 closed without a corrected result (D-50); post-hoc diagnostics and code safety checks in DATA_NOTES section 26. Modelling is closed. Read-only dashboard in `app/` (see Dashboard). Project site in `reports/site/` (see Project site). The report is a separate document.

## Attribution

Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the underlying forecasts are ECMWF IFS runs. Changes made: forecasts were shifted in time to match the generation hours, averaged over locations and transformed (for example the cube of the wind speed); see `docs/DATA_NOTES.md` sections 13 to 17. Generation and price data from the EPIAS Transparency Platform.
