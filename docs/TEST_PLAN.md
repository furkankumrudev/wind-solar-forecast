# TEST PLAN (pre-registration)

Written on 2026-11-26, **before any 2026 data was read for evaluation, tuning or training** (D-38). Committed on its own so that its content can be compared with the test results later. Content given by the student; wording and the listed details by Claude Code. Points marked **(confirmed by the student on 2026-11-26)** were filled in by Claude Code and confirmed by the student before the test was run; they must not be changed after the test has been run.

## 1. Scope

- Test period (D-30): wind 2026-01-01 to 2026-09-30 (273 days, 272 used); solar 2026-01-01 to 2026-08-31 (243 days, 242 used; `sun_uevm` is empty in 2026-09). The day 2026-06-12 (main weather run missing) is removed from both tracks (D-26).
- The test year is evaluated **once** (D-38). Results are reported as **test results**, in separate tables from the validation results of 2025 (D-45).
- 2026 is a different price regime: the 0.97 / 1.03 imbalance price rule fails from 2026-01-01 00:00 and the 2026 rule is not understood (DATA_NOTES 10.2, 11; D-23). Costs are computed from the delivered hourly prices, as in 2025 (D-46). The τ window of the first days of 2026 uses prices of December 2025.
- This is a backward-looking course analysis under simplified settlement rules (D-46), not a trading system.

## 2. Hypotheses

### 2.1 Primary hypothesis

**Wind, LightGBM, track B: the total imbalance cost of the bid at the calibrated τ quantile (arm `tau_cal`) is lower than the total imbalance cost of the bid at the median of the uncalibrated distribution (arm `median_uncal`).**

- Measure: percentage reduction = 1 − cost(`tau_cal`) / cost(`median_uncal`), over all evaluated hours of the test period; also the difference in TL and EUR.
- Interval: 95 percent paired bootstrap over delivery days, blocks of 1 day (main), 1000 resamples, seed 20251125 (D-46). Sensitivity: blocks of 7 consecutive evaluated days.
- Reading rule **(confirmed by the student on 2026-11-26)**: supported if the lower end of the 95 percent interval (1-day blocks) is above 0; contradicted if the upper end is below 0; otherwise "no clear difference". The same rule is applied to the interval with 7-day blocks; if the two block sizes give different categories, the result is additionally labelled **"fragile"**. The result is reported as it comes out, whichever it is.

### 2.2 Secondary hypotheses

Reported with the same measure and intervals. They are secondary: no correction for multiple comparisons is made, and they are not used to reinterpret the primary result.

1. **Contribution of the calibration:** cost(`tau_cal`) − cost(`tau_uncal`), wind, LightGBM B.
2. **Decision value of the weather forecast:** track B against track A long in the same arm (`tau_cal`; also all other arms), wind, LightGBM, on common hours (difference B − A long, reduction 1 − B / A long).
3. **Solar case:** the primary comparison and comparisons 1 and 2 for solar daytime hours, LightGBM B (main) and A long.
4. **Robustness to the model family:** the primary comparison and comparisons 1 to 3 with the linear quantile regression (B and A long).

All arms of D-46 are reported for every model (`median_uncal`, `tau_uncal`, `tau_cal`, `oracle_cal` as an upper bound only, `median_cal`).

## 3. Frozen choices

Nothing below is changed after the 2026 data have been read.

| Item | Frozen choice | Source |
|---|---|---|
| Forecast origin and information set | D-1 10:00 Europe/Istanbul; observed values up to the hour labelled D-1 09:00; calendar; weather of the main run | D-21, D-30 |
| Weather run | D-2 12 UTC (main). D-1 00 UTC only as a sensitivity run | D-24 |
| Features | As in 2025 per track (lags D-1 09:00, 08:00, 07:00, D-2, D-7; calendar; solar elevation; weather with the shifts of D-28, Hatay excluded for wind, no cloud cover) | D-28, D-29, D-32, D-40 |
| Normalization | Visible capacity: 99th percentile of the last 365 days known at the origin; `uevm` capacity from months up to M-2 | D-31, D-33, D-36 |
| Solar target and daytime hours | `sun_uevm`; an hour of day is daytime in a month if the monthly mean `rt-gen` solar profile at that hour is at least 10 percent of the monthly peak | D-20, D-22 |
| Quantile levels | 19 levels 0.05 to 0.95; sorted after prediction and after calibration | D-34, D-40, D-41 |
| Linear quantile regression | Specification of D-40 | D-40 |
| LightGBM | Setting and number of trees per level of `reports/models/lightgbm/chosen_params.csv`: wind A long 0.1 / 15 leaves / 20 rows per leaf; wind B 0.1 / 63 / 200; solar A long 0.1 / 63 / 200; solar B 0.1 / 63 / 20. Setting and trees per level are frozen; no new tuning in the retraining **(confirmed by the student on 2026-11-26)** | D-47 |
| Calibration, wind | Rolling window ending on D-2, chosen on 2025 by the pinball rule: linear QR A long 60 days, hours ± 1; linear QR B 180 days, ± 1; LightGBM A long 60 days, ± 1; LightGBM B 180 days, ± 1. For A long the chosen window did not lower the 2025 pinball loss (DATA_NOTES 21.3, 23.3); it stays the chosen window by D-41 **(confirmed by the student on 2026-11-26)** | D-41, D-42 |
| Calibration, solar | Chosen on 2025 by the pinball rule over rolling, seasonal and union windows (DATA_NOTES 24.2): linear QR A long seasonal (D one year earlier ± 45 days), own hour; linear QR B seasonal, own hour; LightGBM A long union of seasonal and the 30-day window ending at the M-2 cutoff, own hour; LightGBM B seasonal, own hour. Seasonal window details: calendar year, ± 45 days (91 days, both ends included), cut at the M-2 end, hours without residuals stay uncalibrated **(confirmed by the student on 2026-11-26)** | D-48 |
| Calibration, all models | Every model uses the window chosen on 2025 by the pinball rule. No "use uncalibrated" fallback is applied to any model in the test: the calibrated arms are always calibrated, also for wind A long **(confirmed by the student on 2026-11-26)** | D-41, D-48 |
| τ estimate | Per delivery hour, from the means of `c_short` and `c_surplus` over the last 30 whole days up to D-2; clipping rules of D-46 | D-23, D-43, D-46 |
| Bid | Linear interpolation between the calibrated sorted quantiles at τ, τ clipped to 0.05 to 0.95; bids below 0 set to 0 | D-43, D-46 |
| Settlement | Simplified, national total as one price-taking seller | D-46 |
| Bootstrap | Paired, over delivery days, 1-day blocks (main) and 7-day blocks, 1000 resamples, seed 20251125 | D-46 |
| Gap days | Days with missing or partial main-run weather removed from evaluation of both tracks | D-26 |

## 4. Test procedure

1. Retrain every model (linear QR and LightGBM, tracks A long and B, wind and solar) on training plus validation data (D-37). End of training: the origin of 2026-01-01 (2025-12-31 10:00); for the solar target the `uevm` cutoff of that origin (months up to 2025-10). Track B training starts on 2024-03-16.
2. Calibration residuals (D-41): blocked cross-prediction with monthly blocks and 7-day buffers over training plus validation, the same method as on 2025; for days after the end of training, the out-of-sample residuals of the retrained model. Windows follow the information set (D-42): wind up to D-2, solar up to the end of month M-2.
3. Forecast every delivery day of the test period once with the retrained model; evaluate once. No rolling retraining inside 2026 (rolling-origin evaluation inside the test year stays open, FORECAST_SETUP).
4. Run the decision simulation of D-46 on the test hours with the frozen choices.
5. After the test, **no choice is changed**. If anything is changed (a bug fix, a different setting), the original result stays in the report, and the changed result is reported separately and labelled as a post-test change, with the reason.
6. Before the test, the code that reads 2026 is reviewed and committed; the commit hash of the test run is recorded with the results.

## 5. Tables and figures to report

Test results (2026), each next to but separate from the validation results (2025):

1. Forecast quality per method (baselines, linear QR A long and B, LightGBM A long and B; wind and solar): MAE, RMSE, pinball loss, coverage and width of the 80 and 90 percent intervals, reliability deviation, crossing share before sorting.
2. Reliability diagrams before and after calibration.
3. Monthly coverage of the 80 and 90 percent intervals.
4. Decision totals by arm: cost in TL and EUR, cost per MWh, share of PTF revenue, reduction against `median_uncal`, hours with bids set to 0, τ clipping share.
5. Paired bootstrap table (1-day and 7-day blocks) for the primary and secondary comparisons.
6. Figure: cost reduction against `median_uncal` with 95 percent intervals.
7. Monthly reduction (table and figure) and reduction by system status.
8. Track B against track A long in the same arm (table and figure).
9. Distribution of the estimated and the oracle τ (figure, summary table, mean by hour).
10. Checks: cost identity, hours with zero or negative prices, missing τ, gap days removed, number of evaluated hours and days.
11. Sensitivity analyses repeated on 2026, reported as secondary: τ window 7, 14, 60 days; weather run D-1 00 UTC; solar daytime threshold 5 and 20 percent.

## 6. Deviations

Deviations from this plan after the test was run (commit `5f5b74b`). The text of sections 1 to 5 is unchanged. Rule for every deviation: **the pre-registered (uncorrected) result stays the official result.** A corrected result is reported next to it only as a robustness check; the official result does not change even if the reading category of the check differs.

### Deviation 1 (2026-11-26): solver of the linear quantile regression

- **What happened.** In the test retraining, the interior-point solver of the linear quantile regression (`src/models/quantile_regression.py`, limit 100 iterations, tolerance 1e-8 on the relative duality gap gap / (1 + |objective|)) stopped at its limit without reaching the tolerance in 17 of 437 levels (12 of 23 models; all of them cross-prediction block models, the fixed model converged) of linear QR wind track B, and in 18 of 437 levels (11 of 23 models, including the fixed model) of the refit of linear QR wind track B for the weather-run sensitivity analysis (D-1 00 UTC). Largest relative gap at the limit: 2.8e-04 (main) and 3.0e-03 (weather run). All other linear fits of the test converged. In all runs on 2025 every model converged.
- **Why.** Not a coding error in the test pipeline: a numerical limit of the solver. For the levels checked, the relative gap and the check loss no longer decrease after iteration 100, and with more iterations the iterates overflow (the solver has no safeguard against non-finite iterates).
- **What was done (decided by the student).** The iteration limit was raised to 500 for the affected models only. Result: every affected level broke down numerically (non-finite duality gap and coefficients) after more than 100 and at most 129 iterations (35 of 35 levels). There is therefore **no valid result with the limit 500**, and none is reported. As a diagnostic reference, every affected level was also solved with an exact LP solver (HiGHS, default tolerances): relative excess of the check loss of the pre-registered fit at most 4.1e-04 (main) and 2.0e-03 (weather run); mean absolute difference of the predictions on the forecast rows at most 38 MWh (main) and 55 MWh (weather run). In 7 of 35 levels the pre-registered fit has a lower check loss than the HiGHS solution (down to −1.5e-05 relative), so the reference is exact only to about that level.
- **What changed.** No result. The official result of secondary hypothesis 4 (and of the weather-run sensitivity row of linear QR wind B) is the pre-registered one. Code: optional solver limit with the default 100, reporting of the true relative gap and of non-finite fits, an exact LP function used only as a diagnostic (DATA_NOTES 26). A corrected robustness result is **open**: the method is to be decided by the student.
- **Closed (2026-11-26, decided by the student).** No corrected result is produced; the pre-registered result is the official result, and the solver status is reported as a limitation. Reason, from the exact LP reference (HiGHS): relative excess of the check loss of the pre-registered fits at most 4.1e-04 (main) and 2.0e-03 (weather run), mean absolute prediction difference at most 38 MWh (main) and 55 MWh (weather run), true relative duality gaps at the limit at most 2.8e-04 (main) and 3.0e-03 (weather run) (D-50).
