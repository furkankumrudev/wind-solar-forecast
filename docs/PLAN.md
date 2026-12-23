# PLAN

Working plan for the project (about 12 weeks, individual), with its state on 2026-12-24. If the advisor's weekly structure conflicts with this plan, the advisor's structure wins.

## Research question

Do calibrated probabilistic forecast intervals reduce the imbalance cost of day-ahead bidding compared with a single point forecast?

Main case: hourly wind generation in Türkiye. Second case: solar generation (daytime hours only).

## Scope order

1. End-to-end wind pipeline
2. Solar case
3. Dashboard
4. Polish

Do not start a stage before the previous one is finished.

## Stages

| Stage | Weeks | Done when | Status |
|---|---|---|---|
| 1. Data | 1-2 | Wind, solar and PTF for 2020 to today saved as raw and clean CSV; missing-hour report; coverage-check figure; weather source decision | **Done.** Raw monthly CSV files for 2020-01 to 2026-09 and one hourly master table; missing hours in `reports/data_audit/master_checks.csv`; solar coverage in `reports/data_audit/solar/`; weather from Open-Meteo, ECMWF IFS runs (D-24) |
| 2. Baselines | 3-4 | Metrics table for persistence and SARIMA. **Checkpoint 1 (week 4)** | **Done without SARIMA** (skipped, D-39). Four simple baselines in `reports/baselines/metrics.csv` |
| 3. Probabilistic models | 5-6 | Quantile regression and LightGBM; pinball loss and coverage comparison (wind) | **Done**, for wind and solar: `reports/models/linear_quantile/`, `reports/models/lightgbm/` |
| 4. Calibration | 7-8 | Conformal calibration; end-to-end wind version. **Checkpoint 2 (week 8)** | **Done.** Conformal correction per quantile level (D-41, D-42): `reports/models/calibration/`, `reports/models/calibration_lightgbm/` |
| 5. Decision and solar | 9-10 | Decision simulation; solar case (daytime hours) | **Done.** `reports/decision/`; seasonal calibration for solar (D-48) in `reports/models/calibration_solar_seasonal/` |
| 6. Results and report | 11-12 | Sensitivity analysis; dashboard; report draft (**checkpoint 3, week 11**); code repository and README | **Done**, apart from the report, which is a separate document. Sensitivity analyses in `reports/decision/sensitivity/`; the single test on 2026 in `reports/test/` (D-49); dashboard in `app/`; project page `reports/site/index.html` |

## Changes from the plan

- SARIMA was skipped (D-39).
- The approximate CRPS is not listed separately: computed from quantiles, it is twice the mean pinball loss over the levels, which is reported.
- A rolling-origin evaluation with repeated training was not done. The order in time is kept: training up to 2024, choices on 2025, training again with 2025 added (D-37), one test on 2026 (D-38). The windows behind the capacity, the calibration and the cost ratio move with the forecast day.
- The clean data are one hourly table (Parquet) instead of CSV files.
- Added: the test plan written before the models were run on 2026 (`docs/TEST_PLAN.md`, D-49), diagnostics after the test (labelled post-hoc) and the project page.

## Stage 1 task list

- [x] Python environment and dependencies (`requirements.txt`, D-16)
- [x] `src/data/fetch_epias.py`: monthly chunks, resumable, row-count validation
- [x] `src/data/build_master.py`: timezone-aware index, missing-hour flags, no silent filling
- [x] Missing-hour report (`reports/data_audit/master_checks.csv`)
- [x] Solar coverage-check figure, `rt-gen` vs `uevm` (`reports/data_audit/solar/solar_monthly.png`)
- [x] Decide solar target series (D-04): `uevm` (D-22)
- [x] Choose weather source and test access: Open-Meteo (D-24)

## Evaluation

- Probabilistic quality: pinball loss, coverage, mean interval width, reliability of the quantiles (D-44)
- Validation: time ordered, never shuffled (D-10)
- Baselines: last known value, same hour two days and one week earlier, climatology
- Probabilistic models: quantile regression, LightGBM with quantile loss
- Decision outcome: total imbalance cost difference versus point-forecast bidding, with sensitivity analysis

## Risks

- Weather leakage (use forecasts or lagged features only)
- Capacity growth and solar coverage jumps (normalize by visible capacity, choose windows carefully)
- Conformal prediction on time series is not exactly valid (use rolling calibration window, monitor coverage)
- Simplified settlement rules (state this in the report)

## Milestones from the advisor

The midterm and jury dates are not recorded in this repository (D-15).
