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
