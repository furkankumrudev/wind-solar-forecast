Site: Wind & Solar Forecast Value

Tagline: YTÜ · Mathematical Engineering

=== home | Home

Kicker: Multidisciplinary design project · YTÜ Mathematical Engineering

# Do honest forecast ranges make cheaper bids?

Subtitle: Probabilistic forecasting of wind and solar generation in Türkiye and the decision value of prediction intervals

Intro: A wind or solar producer has to fix tomorrow's bid today. This project forecasts a range of outcomes for every hour, corrects its probabilities, and bids the point that balances the cost of producing too much against the cost of producing too little. The approach was then tested once, on data the models had never seen, to find out whether it lowers the imbalance cost.

[BUTTON #/problem] Read the story

[BUTTON-OUTLINE #/results] See the results

> Retrospective analysis of historical data. Not a trading system or investment advice.

## Key numbers, 2026 test

[CARD wind] {primary.reduction_2026} lower imbalance cost for wind in the 2026 test, using our bidding rule instead of the point-forecast bid. Reading: {primary.verdict_2026}.

[CARD wind] {weather_wind.reduction_2026} lower wind cost when weather forecasts are added to the model. Reading: {weather_wind.verdict_2026}.

[CARD solar] Calibrating the solar forecasts raised the 2026 solar cost by {solar_cal.cost_increase_2026}. Reading: {solar_cal.verdict_2026}.

## How it works

[STEP] Forecast a range
For every hour of tomorrow, the models give 19 quantiles, from 5% to 95%, using weather forecasts available at bidding time.

[STEP] Make the probabilities honest
Conformal calibration shifts each quantile so that, for example, an 80% range really contains about 80% of outcomes.

[STEP] Bid the right quantile
The bid is the quantile τ̂ set by recent surplus and shortfall costs, not the middle of the forecast.

## Featured charts

[FEATURED results comparisons] Five key results with 95% intervals
The pre-registered comparisons of the 2026 test, each with its interval and reading.

[FEATURED problem worked_hour] The rule in one hour
How τ̂ turns the forecast of one hour into a bid, and what that bid cost.

[FEATURED forecasts reliability_wind] Are the wind forecast probabilities right?
How often the outcome fell below each forecast quantile, before and after calibration.

[FEATURED results what-did-not-work-solar] What did not work: solar
How the solar case differed from the wind result, and what the post-hoc diagnostics show.

=== problem | The problem

Intro: Why a single best guess is not enough when tomorrow's bid has to be fixed today, and which bid the costs call for.

## 1. The problem: a bid made a day too early

A producer that sells in the day-ahead market fixes its bid for each hour of tomorrow today, before anyone knows exactly how strong the wind or the sun will be. When the plant produces more or less than it bid, the difference is settled at imbalance prices, and that difference costs money. A single best-guess forecast does not tell the producer how far off it might be. This project asks whether a forecast that gives a range of outcomes, with honest probabilities, leads to cheaper bids.

[SCHEMATIC: bid line, realized generation, surplus area above the bid and shortfall area below it; labelled "schematic, no data"]
Title: When the bid misses: surplus and shortfall

## 2. The bidding rule: bid a quantile, not the middle

When a surplus MWh and a missing MWh cost different amounts, the best bid is not the middle of the forecast. It is the level below which a share τ of outcomes fall, with τ = c_surplus / (c_surplus + c_short). This is the classic newsvendor rule. If a shortfall costs more than a surplus, τ is below 0.5 and the rule bids below the median; if a surplus costs more, it bids above. The true costs of an hour are known only after delivery, so the rule estimates τ̂ from the average costs of the same hour over the 30 days that end two days before delivery.

[CHART: one-hour forecast curve with the two bids, worked example hour, wind]
Title: The rule in one hour: {we.hour} (wind)

[TAKEAWAY] On {we.datetime}, τ̂ = {we.tau_hat}, so the rule bid {we.bid_tau} MWh instead of the point-forecast bid of {we.bid_point} MWh. Generation came in at {we.realized} MWh, and in this hour the rule cost {we.diff_vs_point} TL more. One hour is only an illustration; the rule aims at a lower cost over many hours.

=== forecasts | Forecasts

Intro: How the models forecast a range for every hour of tomorrow, and how the probabilities of that range were checked and corrected.

## 3. The forecasts: 19 quantiles for every hour

At 10:00 on the day before delivery, the models forecast 19 quantiles, from the 5% to the 95% level, for each hour of the next day. Simple baselines (persistence, seasonal naive and climatology) are compared with linear quantile regression and LightGBM, each without weather inputs (track A) and with ECMWF weather forecasts from Open-Meteo (track B). Generation is scaled by a rolling estimate of capacity, so the growth of the fleet does not dominate the models. All settings were chosen on 2025 data; 2026 was kept aside for a single final test.

[CHART: pinball loss by method, wind, 2025 validation and 2026 test]
Title: Forecast error by method (wind)
Solar title: Forecast error by method (solar)

[TAKEAWAY] In 2026, LightGBM with weather forecasts had a pinball loss of {pinball.lgbm_b_wind_2026} MWh, {pinball.lgbm_b_vs_best_baseline_2026} lower than the best wind baseline.

[TAKEAWAY SOLAR] In 2026, LightGBM with weather forecasts had a pinball loss of {pinball.lgbm_b_solar_2026} MWh, {pinball.lgbm_b_vs_best_baseline_solar_2026} lower than the best solar baseline{pinball.uncal_lower_solar_2026}.

## 4. Calibration: making the probabilities honest

A forecast range is only useful if its probabilities are right: an 80% range should contain the outcome in about 80% of hours. The raw model ranges were too narrow. Each quantile was corrected with conformal calibration, using recent forecast errors in a rolling window for wind and the same season of the previous year for solar. The calibration windows were frozen before the 2026 test.

[CHART: reliability, LightGBM B, wind, uncalibrated vs calibrated, 2025 dashed / 2026 solid]
Title: Are the wind forecast probabilities right?
Solar title: Are the solar forecast probabilities right?

[TAKEAWAY] In 2026, the 80% range of the wind model covered {cov.wind_uncal_2026} of hours before calibration and {cov.wind_cal_2026} after (target 80%). For solar it went from {cov.solar_uncal_2026} to {cov.solar_cal_2026}.

=== results | Results

Intro: What the single test on the 2026 data showed: the pre-registered results, where the saving came from, and what did not work.

## 5. The test: did the rule save money?

Every comparison, its statistic and the rule for reading it were written down and committed before the 2026 data were used. Each result is read as supported, contradicted, no clear difference or fragile, using 95% intervals from a paired bootstrap over blocks of days.

[CHART: five key comparisons with 95% intervals, 2025 pale / 2026 solid]
Title: Five key results with 95% intervals

[TAKEAWAY] {primary.sentence_2026}

## 6. Where the saving came from

The total cost can be split into two steps: moving the bid from the median to τ̂, and calibrating the forecast quantiles. The perfect-foresight bound bids at the realized τ*, which is known only after delivery; it is not a strategy, it shows how much room is left.

[CHART: total cost of the five bids, LightGBM B, wind, 2025 pale / 2026 solid]
Title: Total imbalance cost of the five bids (wind)
Solar title: Total imbalance cost of the five bids (solar)

[TAKEAWAY] {decomposition.wind_2026}

[TAKEAWAY SOLAR] {decomposition.solar_2026}

## 7. What did not work: solar

For solar the picture is different. In 2026, calibration raised the cost instead of lowering it, and the rule was not clearly better than the point-forecast bid. Diagnostics run after the test, and not pre-registered, show that this happened together with a change in the sign of the solar forecast errors and many more hours with near-zero prices. They do not show which of these caused the result.

[CHART: reliability, LightGBM B, solar, uncalibrated vs calibrated]
Title: Are the solar forecast probabilities right?

[TAKEAWAY] Calibration changed the 2026 solar cost by {solar_cal.cost_change_2026} ({solar_cal.verdict_2026}), and the 80% range of the solar model covered {cov.solar_cal_2026} of hours after calibration against {cov.solar_uncal_2026} before. Hours with a price of at most 1 TL/MWh: {posthoc.zero_hours_2025} in 2025 and {posthoc.zero_hours_2026} in 2026 (post-hoc).

=== data | Data

Intro: Every chart on this site, with the numbers behind it. Each chart has a table, its source files and a CSV download.

## Charts

[CHART INDEX]

## Data files

The files under `reports/` that the charts and numbers of this site are read from.

[DATA FILES]

=== about | About

Intro: Who made this project, what it cannot show, and how every number on this site can be checked.

## About this project

This site summarises a Multidisciplinary Design Project in the Department of Mathematical Engineering at Yıldız Technical University (Fall 2026–2027). The research question is whether calibrated probabilistic prediction intervals reduce the imbalance cost of day-ahead bids compared with a single point forecast. The main case is hourly wind generation in Türkiye; the second case is solar generation in daylight hours.

## People

Author: Furkan Kumru (25058604). Advisor: Doç. Dr. Melih Çınar.

## 8. Limitations

- The analysis replays history; no real bids were placed.
- Market rules are simplified: costs come from the published hourly prices, and other settlement details are not modelled.
- There is one test period ({test.period}); other years may behave differently.
- τ̂ follows the general cost level more than hour-to-hour changes: its hourly correlation with the realized τ* was low ({posthoc.corr_2025} in 2025, {posthoc.corr_2026} in 2026; post-hoc).
- The 2026 hourly forecasts were not stored, so the hourly views show 2025 only.
- Weather inputs are forecasts issued two days before delivery (D−2 12 UTC), as they would be available at bidding time; some days have no weather forecast.

## 9. Explore further

The interactive dashboard lets you pick any hour of 2025 and see the forecast, the two bids and their cost, and check every result behind this site. It runs locally with `streamlit run app/Summary.py` (see README).

## 10. Data, methods and sources

- Generation, day-ahead prices and imbalance prices: EPİAŞ Transparency Platform.
- Weather forecasts: ECMWF IFS through Open-Meteo. Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Methods: quantile regression, gradient-boosted trees (LightGBM), quantile rearrangement, conformal calibration, paired block bootstrap. Full references are in the thesis.
- Reproducibility: every number on this site is read from the files in reports/ by src/site/build_site.py, code version {git.commit}. The test plan was fixed in advance in docs/TEST_PLAN.md (commit 93472ba).

## Cite this work

Kumru, F. (2026). Probabilistic Forecasting of Wind and Solar Generation in Türkiye and the Decision Value of Prediction Intervals. Multidisciplinary Design Project, Department of Mathematical Engineering, Yıldız Technical University.

=== footer

## Project

- Furkan Kumru (25058604)
- Advisor: Doç. Dr. Melih Çınar
- Multidisciplinary Design Project, Department of Mathematical Engineering, Yıldız Technical University, Fall 2026–2027

## Data

- Generation, day-ahead prices and imbalance prices: EPİAŞ Transparency Platform.
- Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Every chart with its numbers: [Data](#/data).

## Note

- Retrospective course-project analysis. Not a trading system or investment advice.
- Code version {git.commit}. Built from the files under `reports/` by `python -m src.site.build_site`; it works offline.
