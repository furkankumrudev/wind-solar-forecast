# Forecast setup

Defines what is forecast, when, with which information, against which baselines, on which periods and with which metrics. Recorded as D-30 (refines D-21 and D-25). Code: `src/features/info_set.py` (information set and candidate features), `src/models/baselines.py` (baselines), `src/features/periods.py` (periods, `reports/forecast_setup/periods.csv`). Tests: `tests/test_info_set.py`, `tests/test_baselines.py`, `tests/test_periods.py`. No model has been trained and no baseline has been run on real data yet.

Labels used below:

- **[verified]**: checked in the data or in code output of this project.
- **[assumption]**: used as true, but not checked.
- **[open]**: not decided yet.

## 1. Forecast origin and target

| Item | Definition | Status |
|---|---|---|
| Origin | D-1 10:00 Europe/Istanbul (D-21) | [assumption]: the real day-ahead gate closure time is not verified |
| Target | Delivery day D, hours 00 to 23 (24 values per day) | [verified] as a definition |
| Horizon | 14 to 37 hours after the origin (hour label 00:00 of D to 23:00 of D) | [verified] (arithmetic, `test_origin_and_horizon`) |
| Time zone | All timestamps carry the `+03:00` offset, so one day is always 24 hours | [verified] in the data (DATA_NOTES 3, 10.1) |
| Wind target | `wind_rt` (`rt-gen` wind), all 24 hours (D-03) | [verified] series is complete for 2020-01 to 2026-09 |
| Solar target | `sun_uevm` (`uevm` solar), daytime hours of D-20 only (D-22) | D-22 and D-20 are provisional |
| Unit | MWh per hour | [assumption], not verified (DATA_NOTES 16.2) |
| Normalization | Visible capacity; the window is not chosen (D-18 (d), DATA_NOTES 17.2) | [open] |

## 2. Information set at the origin

### 2.1 Known at the origin

| Information | Rule | Status |
|---|---|---|
| Observed series (`wind_rt`, `sun_rt`, `sun_uevm`, `consumption`) | Values with hour label up to D-1 09:00 | [assumption], see the risks below |
| Weather forecast | Main run D-2 12 UTC (`d2_12z`), the run used for delivery day D (D-24) | [assumption] about availability: ECMWF disseminates the 12 UTC run at 20:45 to 21:12 local on D-2, about 13 hours before the origin; the Open-Meteo availability time of a 12 UTC run was not observed (DATA_NOTES 13.1) |
| Weather hour alignment | Radiation (shortwave, direct) k = −1; wind speed, wind direction, temperature k = 0 (D-28) | Accepted (provisional); cloud cover [open] |
| Weather locations | Wind: Çanakkale, İzmir, Balıkesir (D-29, Hatay excluded); solar: Konya, Şanlıurfa | Accepted (provisional) |
| Calendar | Hour, month and day of week of the delivery hour | [verified]: derived from the timestamp only |

Risks of the "up to D-1 09:00" rule:

1. **Hour label.** Whether the EPIAS hour label means the start or the end of the hour is not verified (D-28). If the label is the start, the hour labelled 09:00 ends exactly at the origin and could not yet be published at 10:00. [assumption]
2. **Publication delay of `rt-gen`.** Not verified. The rule assumes that real-time generation is published within the hour. [assumption]
3. **Publication delay of `uevm`.** `uevm` is settlement data. D-04 calls it "delayed", and the 2026-09 file was empty when it was downloaded (DATA_NOTES 3, 6). If `uevm` appears only days or weeks after delivery, then lagged `sun_uevm` values (the solar baselines (i) to (iii) and the lag features of the solar case) **use information that is not known at the origin**. The delay itself is **not verified**. Possible ways out, not chosen: use lagged `sun_rt` as a proxy for the lag features; use only lags beyond the publication delay; or state the limitation in the report. [open]

### 2.2 Not known at the origin (never used as features)

The code refuses these sources (`info_set.is_forbidden`, `check_feature`):

| Information | Reason | Status |
|---|---|---|
| Hours 10:00 to 23:00 of D-1 and all hours of D, of every series | After the origin | [verified] by definition; checked by the tests |
| Realized weather (ERA5, observations) | Observed after the hour; ERA5 is published about 5 days late (D-24) | [verified] (DATA_NOTES 12) |
| Ex-post costs `ex_post_c_short`, `ex_post_c_surplus` and their relative versions | Computed from delivered prices (D-09, D-23) | [verified] by definition |
| Imbalance prices (`imb_price_pos`, `imb_price_neg`), `smf`, `system_status` | Known after delivery. Publication time for past hours not verified. Excluded as features | [assumption] |
| `ptf` (and USD, EUR, `ptf_imb`) | `ptf` of D is set when the day-ahead market clears, which is after the origin if the gate closure is later than 10:00 (not verified). Past prices are known but not needed as features for generation, so all price columns are refused | [assumption] |
| `kgup` | Notified at the opening of the balancing market; publication time not found (D-18 (a), D-19). Late-information reference only | [verified] that the time is not documented in the sources read |
| `eak` | Exploration only (D-18 (b)) | Decided |
| `load_plan` | Publication time relative to the origin not verified. Excluded until verified | [assumption] |
| Weather run D-1 00 UTC (`d1_00z`) | Publication time is borderline for the origin (D-24, DATA_NOTES 13.1). Allowed only in the sensitivity run (`allow_sensitivity_run=True`) | [assumption] |
| `missing_*` flags | Data-quality flags of the delivery hour | Decided |

## 3. Baselines

All baselines are in `src/models/baselines.py`. Each one reads only hour labels up to D-1 09:00 (`test_baselines_ignore_data_after_origin`: every value after D-1 09:00 is set to 1e9 and the forecast for D does not change).

| Baseline | Definition | Notes |
|---|---|---|
| (i) Last value | Value at D-1 09:00, used for all 24 hours of D (`last_value`) | For solar, 09:00 is a daytime hour in some months only, so (i) is weak for solar by construction |
| (ii) Same hour, D-2 | Value at the same hour two days earlier (`same_hour(..., 2)`) | |
| (iii) Same hour, D-7 | Value at the same hour one week earlier (`same_hour(..., 7)`) | Data start on 2020-01-01, so the first days of 2020 have no value for (i) to (iii) (up to 7 days for (iii)) |
| (iv) Climatology | Mean by calendar month and hour of the training period (`fit_climatology`, `climatology`) | Refuses a training period that ends after the origin. In raw MWh, a 2020 to 2024 climatology is biased low for 2026 because yearly means grow (DATA_NOTES 16.2). Whether baselines work on raw or normalized values is [open] (D-18 (d)) |

**Why "same hour yesterday" (D-1) is not used.** At the origin (D-1 10:00), only hours 00 to 09 of D-1 are known. For delivery hours 10 to 23 the same hour of D-1 is still in the future, so a D-1 persistence would use data that is not yet observed. A mixed version (D-1 for hours 00 to 09, D-2 for hours 10 to 23) would compare forecasts of different ages inside one day. Therefore D-2 is the shortest same-hour lag. The code refuses `days_back = 1` (`test_same_hour_of_previous_day_is_refused`).

**Probabilistic baseline.** For each point baseline: errors `actual − forecast` on the delivery hours of the training period, their empirical quantiles, added to the point forecast (`error_quantiles`, `quantile_forecast`; quantiles are sorted so they do not cross).

- Grouping by hour of day (the default in the code) or pooled: [open]
- Quantile levels: the proposal is 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95. [open]
- Errors are in the same scale as the forecast (raw or normalized). [open]
- With raw MWh, errors from 2020 to 2024 are smaller than errors at 2026 capacity, so the intervals would be too narrow. This is not verified on forecasts yet.

## 4. Periods

From `reports/forecast_setup/periods.csv` (`python -m src.features.periods`):

| Track | Train | Validation | Test, wind | Test, solar |
|---|---|---|---|---|
| A (no weather) | 2020-01-01 to 2024-12-31 (1,827 days) | 2025 (365 days, 359 used) | 2026-01-01 to 2026-09-30 (273 days, 272 used) | 2026-01-01 to 2026-08-31 (243 days, 242 used) |
| B (with weather) | 2024-03-16 to 2024-12-31 (291 days) | 2025 (365 days, 359 used) | as track A | as track A |

- **The solar test ends in 2026-08** because `sun_uevm` is empty in 2026-09. [verified] (DATA_NOTES 3)
- **Track B starts on 2024-03-16**, not 2024-03-01: the first downloaded main run is 2024-03-14 12 UTC, which serves delivery day 2024-03-16. [verified] in `data/raw/weather`
- **Track B training has no January and no February.** It covers 2024-03-16 to 2024-12-31 only. [verified] from the dates; the effect on the model is not known.
- **Known weather gap days (D-26)**, main run, from `reports/data_audit/weather_known_gaps.csv`:
  - 2025-08-06 to 2025-08-11 (6 days) and 2026-06-12 (1 day) [verified].
  - They are removed from the validation and test of **both** tracks.
  - They are removed from the training of track B (no gap day lies in that period).
  - Track A may train on them (none lies in 2020 to 2024).
  - In the sensitivity run (`d1_00z`) the same rule applies to the gap days of that run.
- **Refines D-25.** D-25 trained both tracks through 2025. Here 2025 is the validation year, and the training periods end in 2024. Whether the final model is refit on train plus validation before the test: [open]
- Tuning uses only the validation year. The test year is used once per model. Rolling-origin evaluation inside the test year is [open] (CLAUDE.md 6).

## 5. Metrics

| Metric | Definition | Notes |
|---|---|---|
| MAE | Mean of the absolute error over evaluated hours | Point forecast. The median (0.5 quantile) for probabilistic models; [open] which point is used |
| RMSE | Square root of the mean squared error | Point forecast |
| Pinball loss | Mean over hours and quantile levels of the quantile loss | Levels as in section 3 [open] |
| Interval coverage | Share of hours where the actual value lies in the central interval | Proposal: 80 percent (0.1 to 0.9) and 90 percent (0.05 to 0.95) intervals [open] |
| Interval width | Mean of upper minus lower bound | Same intervals |

- Evaluated hours: wind all 24 hours; solar daytime hours of D-20.
- Days: those of section 4.
- Results per track and target, and per year where the period spans more than one year.
- Scale (MWh or normalized): [open].
- The decision metric (imbalance cost, D-23) belongs to the decision stage and is not part of this setup.
