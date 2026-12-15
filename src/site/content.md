# Probabilistic forecasting of wind and solar generation in Türkiye and the decision value of prediction intervals

Do calibrated forecast ranges lower the imbalance cost of day-ahead bids? A retrospective course project.

Furkan Kumru (25058604) · Advisor: Doç. Dr. Melih Çınar · Department of Mathematical Engineering, Yıldız Technical University · Multidisciplinary Design Project, Fall 2026–2027

> Retrospective analysis of historical data. Not a trading system or investment advice.

## Key insights

[CARD] {primary.reduction_2026} lower imbalance cost for wind in the 2026 test, using our bidding rule instead of the point-forecast bid. Reading: {primary.verdict_2026}.

[CARD] {weather_wind.reduction_2026} lower wind cost when weather forecasts are added to the model. Reading: {weather_wind.verdict_2026}.

[CARD] Calibrating the solar forecasts raised the 2026 solar cost by {solar_cal.cost_increase_2026}. Reading: {solar_cal.verdict_2026}.

## 1. The problem: a bid made a day too early

A producer that sells in the day-ahead market fixes its bid for each hour of tomorrow today, before anyone knows exactly how strong the wind or the sun will be. When the plant produces more or less than it bid, the difference is settled at imbalance prices, and that difference costs money. A single best-guess forecast does not tell the producer how far off it might be. This project asks whether a forecast that gives a range of outcomes, with honest probabilities, leads to cheaper bids.

[SCHEMATIC: bid line, realized generation, surplus area above the bid and shortfall area below it; labelled "schematic, no data"]
Title: When the bid misses: surplus and shortfall

## 2. The bidding rule: bid a quantile, not the middle

When a surplus MWh and a missing MWh cost different amounts, the best bid is not the middle of the forecast. It is the level below which a share τ of outcomes fall, with τ = c_surplus / (c_surplus + c_short). This is the classic newsvendor rule. If a shortfall costs more than a surplus, τ is below 0.5 and the rule bids below the median; if a surplus costs more, it bids above. The true costs of an hour are known only after delivery, so the rule estimates τ̂ from the average costs of the same hour over the 30 days that end two days before delivery.

[CHART: one-hour forecast curve with the two bids, worked example hour, wind]
Title: The rule in one hour: {we.hour} (wind)

[TAKEAWAY] On {we.datetime}, τ̂ = {we.tau_hat}, so the rule bid {we.bid_tau} MWh instead of the point-forecast bid of {we.bid_point} MWh. Generation came in at {we.realized} MWh, and in this hour the rule cost {we.diff_vs_point} TL more. One hour is only an illustration; the rule aims at a lower cost over many hours.

## 3. The forecasts: 19 quantiles for every hour

At 10:00 on the day before delivery, the models forecast 19 quantiles, from the 5% to the 95% level, for each hour of the next day. Simple baselines (persistence, seasonal naive and climatology) are compared with linear quantile regression and LightGBM, each without weather inputs (track A) and with ECMWF weather forecasts from Open-Meteo (track B). Generation is scaled by a rolling estimate of capacity, so the growth of the fleet does not dominate the models. All settings were chosen on 2025 data; 2026 was kept aside for a single final test.

[CHART: pinball loss by method, wind, 2025 validation and 2026 test]
Title: Forecast error by method (wind)

[TAKEAWAY] In 2026, LightGBM with weather forecasts had a pinball loss of {pinball.lgbm_b_wind_2026} MWh, {pinball.lgbm_b_vs_best_baseline_2026} lower than the best wind baseline.

## 4. Calibration: making the probabilities honest

A forecast range is only useful if its probabilities are right: an 80% range should contain the outcome in about 80% of hours. The raw model ranges were too narrow. Each quantile was corrected with conformal calibration, using recent forecast errors in a rolling window for wind and the same season of the previous year for solar. The calibration windows were frozen before the 2026 test.

[CHART: reliability, LightGBM B, wind, uncalibrated vs calibrated, 2025 dashed / 2026 solid]
Title: Are the wind forecast probabilities right?

[TAKEAWAY] In 2026, the 80% range of the wind model covered {cov.wind_uncal_2026} of hours before calibration and {cov.wind_cal_2026} after (target 80%). For solar it went from {cov.solar_uncal_2026} to {cov.solar_cal_2026}.

## 5. The test: did the rule save money?

Every comparison, its statistic and the rule for reading it were written down and committed before the 2026 data were used. Each result is read as supported, contradicted, no clear difference or fragile, using 95% intervals from a paired bootstrap over blocks of days.

[CHART: five key comparisons with 95% intervals, 2025 pale / 2026 solid]
Title: Five key results with 95% intervals

[TAKEAWAY] {primary.sentence_2026}

## 6. Where the saving came from

The total cost can be split into two steps: moving the bid from the median to τ̂, and calibrating the forecast quantiles. The perfect-foresight bound bids at the realized τ*, which is known only after delivery; it is not a strategy, it shows how much room is left.

[CHART: total cost of the five bids, LightGBM B, wind, 2025 pale / 2026 solid]
Title: Total imbalance cost of the five bids (wind)

[TAKEAWAY] {decomposition.wind_2026}

## 7. What did not work: solar

For solar the picture is different. In 2026, calibration raised the cost instead of lowering it, and the rule was not clearly better than the point-forecast bid. Diagnostics run after the test, and not pre-registered, show that this happened together with a change in the sign of the solar forecast errors and many more hours with near-zero prices. They do not show which of these caused the result.

[CHART: reliability, LightGBM B, solar, uncalibrated vs calibrated]
Title: Are the solar forecast probabilities right?

[TAKEAWAY] {decomposition.solar_2026} Hours with a price of at most 1 TL/MWh: {posthoc.zero_hours_2025} in 2025 and {posthoc.zero_hours_2026} in 2026 (post-hoc).

## 8. Limitations

- The analysis replays history; no real bids were placed.
- Market rules are simplified: costs come from the published hourly prices, and other settlement details are not modelled.
- There is one test period ({test.period}); other years may behave differently.
- τ̂ follows the general cost level more than hour-to-hour changes: its hourly correlation with the realized τ* was low ({posthoc.corr_2025} in 2025, {posthoc.corr_2026} in 2026; post-hoc).
- The 2026 hourly forecasts were not stored, so the hourly views show 2025 only.
- Weather inputs are forecasts issued two days before delivery (D−2 12 UTC), as they would be available at bidding time; some days have no weather forecast.

## 9. Explore further

The interactive dashboard lets you pick any hour of 2025 and see the forecast, the two bids and their cost, and check every result behind this page. It runs locally with `streamlit run app/Summary.py` (see README).

## 10. Data, methods and sources

- Generation, day-ahead prices and imbalance prices: EPİAŞ Transparency Platform.
- Weather forecasts: ECMWF IFS through Open-Meteo. Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Methods: quantile regression, gradient-boosted trees (LightGBM), quantile rearrangement, conformal calibration, paired block bootstrap. Full references are in the thesis.
- Reproducibility: every number on this page is read from the files in reports/ by src/site/build_site.py, code version {git.commit}. The test plan was fixed in advance in docs/TEST_PLAN.md (commit 93472ba).

## Cite this work

Kumru, F. (2026). Probabilistic Forecasting of Wind and Solar Generation in Türkiye and the Decision Value of Prediction Intervals. Multidisciplinary Design Project, Department of Mathematical Engineering, Yıldız Technical University.
