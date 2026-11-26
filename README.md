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

## Layout

- `src/data/`: download, audits, master table, weather alignment.
- `src/features/`: information set at the forecast origin, capacity normalization, feature table.
- `src/models/`: baselines, linear quantile regression, LightGBM, calibration.
- `src/decision/`: imbalance cost and decision simulation.
- `src/evaluation/`: reliability and crossing of quantiles.
- `tests/`: `pytest` tests (data checks, leakage, quantile order, decision functions).
- `reports/`: tables and figures produced by the scripts.
- `docs/`: `PLAN.md` (plan), `FORECAST_SETUP.md` (what is forecast, when and with which information), `DECISIONS.md` (decisions), `TEST_PLAN.md` (pre-registered test plan for 2026), `DATA_NOTES.md` (data notes and results), `AI_USAGE.md` (use of AI tools).

## Status

Validation year 2025: data, baselines, linear quantile regression, LightGBM, calibration, decision simulation, crossing size, seasonal calibration for solar and sensitivity analyses (tau window, weather run, solar daytime threshold) are done. Test year 2026: run once by `docs/TEST_PLAN.md` (`reports/test/`, DATA_NOTES section 25); Deviation 1 closed without a corrected result (D-50); post-hoc diagnostics and code safety checks in DATA_NOTES section 26. Modelling is closed. Not done yet: the dashboard and the report.

## Attribution

Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the underlying forecasts are ECMWF IFS runs. Changes made: forecasts were shifted in time to match the generation hours, averaged over locations and transformed (for example the cube of the wind speed); see `docs/DATA_NOTES.md` sections 13 to 17. Generation and price data from the EPIAS Transparency Platform.
