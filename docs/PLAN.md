# PLAN

Working plan for the project (about 12 weeks, individual). If the advisor's weekly structure conflicts with this plan, the advisor's structure wins. Update the status column as work progresses.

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
| 1. Data | 1-2 | Wind, solar and PTF for 2020 to today saved as raw and clean CSV; missing-hour report; coverage-check figure; weather source decision | Not started |
| 2. Baselines | 3-4 | Metrics table for persistence and SARIMA. **Checkpoint 1 (week 4)** | Not started |
| 3. Probabilistic models | 5-6 | Quantile regression and LightGBM; pinball loss and coverage comparison (wind) | Not started |
| 4. Calibration | 7-8 | Conformal calibration; end-to-end wind version. **Checkpoint 2 (week 8)** | Not started |
| 5. Decision and solar | 9-10 | Decision simulation; solar case (daytime hours) | Not started |
| 6. Results and report | 11-12 | Sensitivity analysis; dashboard; report draft (**checkpoint 3, week 11**); code repository and README | Not started |

## Stage 1 task list (draft)

- [ ] Python environment and dependencies
- [ ] `src/data/fetch_epias.py`: monthly chunks, resumable, row-count validation
- [ ] `src/data/clean.py`: timezone-aware index, missing-hour flags, no silent filling
- [ ] Missing-hour report
- [ ] Solar coverage-check figure (`rt-gen` vs `uevm`)
- [ ] Decide solar target series (D-04)
- [ ] Choose weather source and test access

## Evaluation

- Probabilistic quality: pinball loss, approximate CRPS, coverage, mean interval width
- Validation: rolling-origin (time ordered)
- Baselines: persistence (same hour previous day / previous week), seasonal naive, SARIMA
- Probabilistic models: quantile regression, LightGBM with quantile loss
- Decision outcome: total imbalance cost difference versus point-forecast bidding, with sensitivity analysis

## Risks

- Weather leakage (use forecasts or lagged features only)
- Capacity growth and solar coverage jumps (normalize by visible capacity, choose windows carefully)
- Conformal prediction on time series is not exactly valid (use rolling calibration window, monitor coverage)
- Simplified settlement rules (state this in the report)

## Milestones from the advisor

To be filled in (midterm and jury dates are open, see D-15).
