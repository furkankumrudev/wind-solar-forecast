Site: Wind and solar forecast value

=== story | The story

# Do honest forecast ranges make cheaper bids?

Subtitle: Probabilistic forecasting of wind and solar generation in Türkiye and the decision value of prediction intervals

Byline: Furkan Kumru, advised by Doç. Dr. Melih Çınar

Course: Multidisciplinary Design Project, Department of Mathematical Engineering, Yıldız Technical University, Fall 2026–2027

[CHART: forecast range, our bid and realized generation, wind, five days]
Title: Five days of wind: the range, the bid, the outcome

Findings: What the 2026 test showed

- For wind, our bidding rule lowered the imbalance cost by **{primary.reduction_2026}** against the point-forecast bid ({primary.verdict_2026}).
- Calibration made the wind ranges more honest: the 80% range held {cov.wind_cal_2026} of hours instead of {cov.wind_uncal_2026}. It {wind_cal.effect_2026} the cost.
- Adding weather forecasts to the model lowered the wind cost by **{weather_wind.reduction_2026}** ({weather_wind.verdict_2026}).
- For solar, our rule {solar_rule.effect_2026} the cost, and calibration raised it by **{solar_cal.cost_increase_2026}** ({solar_cal.verdict_2026}).

How to read: The words in italics are the readings of the test plan, fixed before the test ([chapter 5](#/story/the-test-did-the-rule-save-money)).

## How it works

A wind or solar producer has to fix tomorrow's bid today. This project forecasts a range of outcomes for every hour, corrects its probabilities, and bids the point that balances the cost of producing too much against the cost of producing too little. The approach was then tested once, on data the models had never seen, to find out whether it lowers the imbalance cost.

[STEP forecast 3] Forecast a range
For every hour of tomorrow, the models give 19 quantiles, from 5% to 95%, using weather forecasts available at bidding time.

[STEP calibrate 4] Make the probabilities honest
Conformal calibration shifts each quantile so that, for example, an 80% range really contains about 80% of outcomes.

[STEP bid 2] Bid the right quantile
The bid is the quantile τ̂ set by recent surplus and shortfall costs, not the middle of the forecast.

[STEP test 5] Test it once
Every comparison and the rule for reading it were written down first. Then came a single test on 2026.

## 1. The problem: a bid made a day too early

A producer that sells in the day-ahead market fixes its bid for each hour of tomorrow today, before anyone knows exactly how strong the wind or the sun will be. When the plant produces more or less than it bid, the difference is settled at imbalance prices, and that difference costs money. A single best-guess forecast does not tell the producer how far off it might be. This project asks whether a forecast that gives a range of outcomes, with honest probabilities, leads to cheaper bids.

[SCHEMATIC: bid line, realized generation, surplus area above the bid and shortfall area below it; labelled "schematic, no data"]
Title: When the bid misses: surplus and shortfall

## 2. The bidding rule: bid a quantile, not the middle

When a surplus MWh and a missing MWh cost different amounts, the best bid is not the middle of the forecast. It is the level below which a share τ of outcomes fall. The share comes from two costs, c_surplus for a MWh beyond the bid and c_short for a MWh short of it:

[FORMULA]

This is the classic newsvendor rule. If a shortfall costs more than a surplus, τ is below 0.5 and the rule bids below the median; if a surplus costs more, it bids above. The true costs of an hour are known only after delivery, so the rule estimates τ̂ from the average costs of the same hour over the 30 days that end two days before delivery.

[ONE HOUR]
Note: The pre-registered test compares the rule with the median of the uncalibrated forecast ({we.bid_point} MWh); in this hour the rule cost {we.diff_vs_point} TL more than that bid.

[DETAILS] The same hour with the point-forecast bid

[CHART: one-hour forecast curve with the two bids, worked example hour, wind]
Title: The rule in one hour: {we.hour} (wind)

[TAKEAWAY] On {we.datetime}, τ̂ = {we.tau_hat}, so the rule bid {we.bid_tau} MWh instead of the point-forecast bid of {we.bid_point} MWh. Generation came in at {we.realized} MWh, and in this hour the rule cost {we.diff_vs_point} TL more. One hour is only an illustration; the rule aims at a lower cost over many hours.

## 3. The forecasts: 19 quantiles for every hour

At 10:00 on the day before delivery, the models forecast 19 quantiles, from the 5% to the 95% level, for each hour of the next day. Simple baselines (persistence, seasonal naive and climatology) are compared with linear quantile regression and LightGBM, each without weather inputs (track A) and with ECMWF weather forecasts from Open-Meteo (track B). Generation is scaled by a rolling estimate of capacity, so the growth of the fleet does not dominate the models. All model settings were chosen on 2025 data. The models were then trained again on all data available before 2026, and 2026 was used for a single final test.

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

## 5. The test: did the rule save money?

Every comparison, its statistic and the rule for reading it were written down and committed before the models were run on 2026. Each result is read as supported, contradicted, no clear difference or fragile, using 95% intervals from a paired bootstrap over blocks of days.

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

## 8. Limitations

- The analysis replays history; no real bids were placed.
- Market rules are simplified: costs come from the published hourly prices, and other settlement details are not modelled.
- There is one test period ({test.period}); other years may behave differently.
- The saving depends on the window behind τ̂. With 7, 14 or 60 days instead of 30 days, the 2026 cost reduction for wind is {window.reduction_7_2026}, {window.reduction_14_2026} or {window.reduction_60_2026}, and each 95% interval includes zero ([sensitivity analyses](#/data/more-sensitivity)).
- Two choices about the weather data, which forecast hour belongs to which generation hour and which wind locations to use, were made with tables that also covered 2026. In 2024 and in 2025 alone, the tables point to the same choices.
- τ̂ follows the general cost level more than hour-to-hour changes: its hourly correlation with the realized τ* was low ({posthoc.corr_2025} in 2025, {posthoc.corr_2026} in 2026; post-hoc).
- The 2026 hourly forecasts were not stored, so the hourly views show 2025 only.
- Weather inputs are forecasts issued at 12:00 UTC two days before delivery, as they would be available at bidding time; some days have no weather forecast.

=== data | Data

Intro: Pick a day of 2025 and see what was forecast, what was bid and what it cost.

## Any day of 2025

Each column is a day and each row an hour: the darker, the more was generated. The bars below show which of the two bids cost less that day, and by how much. Click a day, or drag across the year.

[EXPLORER]
- wind: On {year.wind_cheaper} of {year.wind_days} days our bid cost less than the point-forecast bid. Over the whole year it cost {year.wind_total}.
- solar: Before calibration, our bid cost less than the point-forecast bid on {year.solar_cheaper} of {year.solar_days} days. Over the whole year it cost {year.solar_total}.

## Charts

Open a chart to see it large, with its table, its sources and its CSV file.

[PICTURE days_wind] Five days of wind
What was forecast, bid and generated, hour by hour.

[PICTURE worked_hour] One hour, two bids
How the rule reads its bid off a forecast.

[PICTURE pinball_wind] Forecast error
Every method in 2025 and 2026, from simple baselines to LightGBM.

[PICTURE reliability_wind] Are the probabilities right?
The forecast ranges before and after calibration.

[PICTURE comparisons] Five key results
Each cost reduction with its 95% interval.

[PICTURE totals_wind] Where the saving came from
The total cost of five bids, two years.

## More results

Tables and charts that the story leaves out. Click a line to open it.

[MORE RESULTS]

## Source files

Every number on this site comes from these files under `reports/`.

[DATA FILES]

=== about | About

Intro: Nobody can order wind or sunshine, yet their electricity is sold a day ahead. This project forecasts tomorrow’s wind and solar generation in Türkiye as a range with probabilities, and asks whether bidding with that range costs less than bidding with a single number.

[MAP]
- note: Weather forecasts are read for five places: three for wind (black) and two for solar (ochre). The models forecast the generation of the whole country, treated as one seller.

## One day of bids, from weather forecast to cost

[TIMELINE]
Title: Three days of wind, drawn to scale
- weather: The weather forecast that the models read starts at this hour.
- bid: The models give a range for every hour of the next day, and the bids are fixed. What the wind will do is still unknown.
- delivery: The turbines run. In each hour, generation ends up above or below the bid.
- cost: The difference is settled at imbalance prices. This is the cost the project tries to lower.

## Seven years of data, one final test

[YEARS]
Title: Mean generation by month
- train: The models learn from these years. Those with weather forecasts start in March 2024, where the archive of the forecasts begins.
- validation: The settings of the models and of the bidding rule are chosen on this year. Then the models learn again, with 2025 included.
- test: The test plan is written first. Then the models meet 2026 once, up to September for wind and August for solar.

## Words used here

[WORDS]
- Day-ahead bid: The amount of electricity a seller promises for an hour of tomorrow, in megawatt-hours (MWh).
- Imbalance cost: What the difference between the bid and the generation costs.
- Point-forecast bid: The middle (median) of the forecast. It uses one number and ignores the range.
- Quantile: A level with a probability. Generation should stay below the 95% quantile in 95% of hours.
- 80% range: The range that should hold the outcome in 80% of hours.
- Calibration: Correcting the probabilities of a forecast with its own past errors.
- τ̂ (tau hat): The quantile our rule bids, estimated from the surplus and shortfall costs of the 30 days before the bid.
- Pinball loss: The error of all quantiles taken together. Lower is better.
- Track A, track B: The models without and with weather forecasts.
- Pre-registered: Written down before the test, so that the result cannot change the question.


## Who made it

Furkan Kumru, advised by Doç. Dr. Melih Çınar. A Multidisciplinary Design Project at the Department of Mathematical Engineering, Yıldız Technical University, Fall 2026–2027.

## What it is not

{site.disclaimer} The bids were never placed; the project replays past days with published prices.

## Check a number

Under every chart, Sources names the files and Download CSV gives the values. The test plan is `docs/TEST_PLAN.md`, fixed in commit 93472ba. Code version of this page: {git.commit}.

## Try the dashboard

It shows the whole forecast of any hour of 2025 and what a different quantile would have cost. It runs on your own computer: `streamlit run app/Summary.py`.

## Sources and licences

- Generation and prices: EPİAŞ Transparency Platform.
- Weather forecasts: ECMWF IFS. Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Outline of Türkiye: Natural Earth, public domain.
- Typeface: Literata, SIL Open Font License.

## Cite this work

Kumru, F. (2026). Probabilistic Forecasting of Wind and Solar Generation in Türkiye and the Decision Value of Prediction Intervals. Multidisciplinary Design Project, Department of Mathematical Engineering, Yıldız Technical University.

=== footer

A student project that looks back at past data. It is not investment advice.

[Sources and licences](#/about/sources-and-licences)
