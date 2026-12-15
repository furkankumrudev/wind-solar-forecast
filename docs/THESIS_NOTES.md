# THESIS_NOTES

Points to carry into the final report (thesis). Each point names its source in the repository. These are notes for the student, not report text: the wording of the report stays with the student (CLAUDE.md, rule 7).

## 1. "34.5 MWh (504.5 to 470.1)" in Progress Report 2

Post-hoc diagnostic 1 of Progress Report 2 (`reports/YTU_Progress_Report_2.pdf`) reads: "Calibration cut wind pinball loss at τ̂ by 34.5 MWh (504.5 to 470.1 MWh)". It is the drop of the mean pinball loss at the estimated τ from `tau_uncal` to `tau_cal` (LightGBM B, wind, 2026). Label: post-hoc, not pre-registered.

Saved values (`reports/test/posthoc/recompute_display_margins.csv`, from `wind_pinball.csv` and `wind_differences.csv`):

| Shown | Saved value | Quantity |
|---|---|---|
| 504.5 | 504.547 | mean pinball at estimated τ, `tau_uncal` |
| 470.1 | 470.095 | mean pinball at estimated τ, `tau_cal` |
| 34.5 | −34.4517 | `tau_cal − tau_uncal` |

34.5 is the rounded difference of the saved values; the difference of the two rounded values shown in the same sentence is 34.4 (DATA_NOTES 27.2). A reader who subtracts the numbers in brackets gets 34.4. To decide by the student: the final report should use one consistent form, for example the difference of the shown values, more decimals for all three numbers, or a note that the difference is computed before rounding.

## 2. 2026 hourly outputs were not stored (limitation)

`src/evaluation/run_test.py` kept only the summary tables of the single test run of 2026; the hourly forecasts, bids and costs of 2026 were not saved, and the test is not run again (D-38, D-52, D-53). Consequences (DATA_NOTES 27.1):

- The dashboard shows 2026 only through the saved summaries in `reports/test/` (forecast quality, reliability, monthly coverage, decision totals, comparisons, sensitivity, τ by hour). Its hourly view covers the validation year 2025 only.
- An hourly view of 2026 would need a new run that was not pre-registered.
- The post-hoc recomputation (`reports/test/posthoc/`) cannot be checked hour by hour against the pre-registered run; it agrees with the pre-registered results only at the saved precision (DATA_NOTES 27.2).

The calibrated hourly solar quantiles of the frozen seasonal window (D-48) were not saved either, so the hourly solar view shows uncalibrated quantiles only (D-53).

## 3. 504.5 lies close to a rounding boundary

From `reports/test/posthoc/recompute_display_margins.csv` (DATA_NOTES 27.2): the saved value 504.547 is 0.003 MWh from the boundary 504.55. Of the five quoted numbers that depend on the forecasts it has the smallest margin factor, 4.5 (the other four 11 to 72); the margin factor is the relative distance to the boundary divided by the largest relative difference that the saved cost checks of 2026 cannot resolve. The hourly forecasts of the pre-registered run were not saved (point 2), so it is not verified whether 504.5 would read 504.6 with the forecasts of the pre-registered run. The margin factor is an indication, not a bound. If the report keeps one decimal for this number, this closeness can be stated next to it.

## 4. Exploratory what-if: a fixed τ against the τ̂ rule (2025, wind)

Label: Exploratory, 2025 validation only, not pre-registered. The fixed τ is chosen after seeing the 2025 outcomes.

Text given by the student: "Exploratory what-if (2025 wind, LightGBM B, calibrated): a fixed τ in about 0.60–0.65 for all hours gives a lower 2025 total than the τ̂ rule; chosen after seeing outcomes, not pre-registered; relates to the weak hourly correlation of τ̂ and τ* (DATA_NOTES / posthoc)."

Measured on 2026-12-15 with `src.app.dashboard_data.fixed_tau_curve` on `slider_grid()` (τ from 0.05 to 0.95 in steps of 0.01, the levels of the dashboard slider) and `src.app.dashboard_data.tau_hat_total`; wind, LightGBM B, calibrated quantiles, 2025, 8,616 hours, from the exported hourly files in `reports/dashboard/`:

| Quantity | Value |
|---|---|
| τ̂ rule (`tau_hat_total`) | 2,522,376,591 TL; equals the saved total of `tau_cal` (2.52238e+09, `reports/test/validation_2025/totals.csv`) at 6 significant digits |
| Lowest total of a fixed τ (`fixed_tau_curve`) | τ = 0.62: 2,472,917,102 TL |
| Difference to the τ̂ rule | −49,459,489 TL (−1.96%) |
| Fixed τ with a lower total than the τ̂ rule | 0.56 to 0.68 (13 levels of the grid) |

The measured range (0.56 to 0.68) is wider than the "about 0.60–0.65" of the text above; every level from 0.60 to 0.65 is inside it.

Hourly correlation of the estimated and the realized τ, wind 2025: Pearson 0.110 (saved 0.110461), `reports/test/posthoc/wind_tau_relation.csv`, DATA_NOTES 26.2 (post-hoc, not pre-registered).

These what-if numbers are computed by the functions above and are not yet saved in a file under `reports/`. If they go into the report, a script should write them there first (CLAUDE.md, rule 2).

## 5. Worked-example hour: two references for "the median bid"

Hour 2025-08-01 02:00, wind, LightGBM B (label: illustrative single hour, not evidence). The bid of our rule (`tau_cal`) is compared with two different median bids in the repository:

| Reference | Bid (MWh) | Cost (TL) | Our rule minus reference (TL) | Source |
|---|---|---|---|---|
| Our rule, `tau_cal` | 5,624.746 | 139,774.43 | – | `reports/presentation/worked_example.csv` (`bid_tau_hat`, `cost_tau_hat`); `reports/dashboard/` hourly decision file (`bid_tau_cal`, `cost_tau_cal`) |
| Median of the same calibrated distribution, `median_cal` | 5,827.294 | 120,329.85 | +19,444.58 | `worked_example.csv` (`bid_median`, `cost_median`, `cost_tau_hat_minus_cost_median` = 19,444.5776); hourly decision file (`bid_median_cal`, `cost_median_cal`) |
| Point-forecast bid, uncalibrated median, `median_uncal` | 5,643.559 | 137,968.38 | +1,806.05 | hourly decision file (`bid_median_uncal`, `cost_median_uncal`); not in `worked_example.csv` |

Realized generation 7,080.73 MWh. Progress Report 2, Section 5.2 and Table 5.1, uses the calibrated median (5,827.3 MWh, 120,329.85 TL; "paid +19,444.58 TL more"; bid 202.55 MWh below the median). The primary hypothesis (TEST_PLAN 2.1) compares `tau_cal` with the uncalibrated median `median_uncal`. The dashboard (one-hour page, outcome card) shows both. Which reference the thesis uses for this hour is the student's decision.
