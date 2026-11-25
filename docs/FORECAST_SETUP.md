# Forecast setup

Defines what is forecast, when, with which information, against which baselines, on which periods and with which metrics. Recorded as D-30 (refines D-21 and D-25), with D-31 to D-45. Code: `src/features/info_set.py` (information set and candidate features), `src/models/baselines.py` (baselines), `src/features/periods.py` (periods, `reports/forecast_setup/periods.csv`). Tests: `tests/test_info_set.py`, `tests/test_baselines.py`, `tests/test_periods.py`. The baselines and the linear quantile regression (tracks A, A short, B) were run on the validation year 2025 only (`src/models/run_baselines.py`, `src/models/run_linear_quantile.py`, DATA_NOTES 18.2, 19, 20). The quantile-level conformal calibration (D-41, D-42) was run on the validation year 2025 only (`src/models/run_calibration.py`, DATA_NOTES 21); no window has been chosen yet.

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
| Normalization | 99th percentile of the last 365 days, fixed per delivery day at the origin (D-31, `src/features/capacity.py`). Models work on the normalized scale; evaluation and decision in MWh (D-36) | Decided (provisional) |

## 2. Information set at the origin

### 2.1 Known at the origin

| Information | Rule | Status |
|---|---|---|
| Observed series (`wind_rt`, `sun_rt`, `consumption`) | Values with hour label up to D-1 09:00 | [assumption], see the risks below |
| `sun_uevm` (solar target) | Only months up to M-2 when the origin lies in month M; used for the target capacity and as training target, never as a lag (D-33) | [assumption], based on two observations |
| Weather forecast | Main run D-2 12 UTC (`d2_12z`), the run used for delivery day D (D-24) | [assumption] about availability: ECMWF disseminates the 12 UTC run at 20:45 to 21:12 local on D-2, about 13 hours before the origin; the Open-Meteo availability time of a 12 UTC run was not observed (DATA_NOTES 13.1) |
| Weather hour alignment | Radiation (shortwave, direct) k = −1; wind speed, wind direction, temperature k = 0 (D-28) | Accepted (provisional); cloud cover not used in the first version (D-32) |
| Weather locations | Wind: Çanakkale, İzmir, Balıkesir (D-29, Hatay excluded); solar: Konya, Şanlıurfa | Accepted (provisional) |
| Calendar | Hour, month and day of week of the delivery hour | [verified]: derived from the timestamp only |

Risks of the "up to D-1 09:00" rule:

1. **Hour label.** Whether the EPIAS hour label means the start or the end of the hour is not verified (D-28). If the label is the start, the hour labelled 09:00 ends exactly at the origin and could not yet be published at 10:00. [assumption]
2. **Publication delay of `rt-gen`.** Not verified. The rule assumes that real-time generation is published within the hour. [assumption]
3. **Publication delay of `uevm`: measured.** One call on 2026-10-25 16:35 for 2026-09-25 to 2026-10-25 (`python -m src.data.uevm_lag`, `reports/data_audit/uevm_publication_lag/`): 2026-09-25 to 2026-09-30 complete (24 rows, `sun` and `wind` filled), no row for 2026-10-01 to 2026-10-25. **Last complete day 2026-09-30, delay 25 days** on the day of the call. Together with the empty 2026-09 file on 2026-10-08 (DATA_NOTES 6), `uevm` looks published in monthly blocks some weeks after the month ends, so the delay of a single day would be between about 25 and 55 days. [verified] for this one call; the monthly rule is an [assumption] from two observations. **Consequence (D-33):** lagged solar values come from `sun_rt`; `sun_uevm` is used only as target, with its capacity from months up to M-2.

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
| (i) Last value | Value at D-1 09:00, used for all 24 hours of D (`last_value`); for solar from `sun_rt` (D-33) | For solar, 09:00 is a daytime hour in some months only, so (i) is weak for solar by construction |
| (ii) Same hour, D-2 | Value at the same hour two days earlier (`same_hour(..., 2)`) | |
| (iii) Same hour, D-7 | Value at the same hour one week earlier (`same_hour(..., 7)`) | Data start on 2020-01-01, so the first days of 2020 have no value for (i) to (iii) (up to 7 days for (iii)) |
| (iv) Climatology | Mean by calendar month and hour of the training period (`fit_climatology`, `climatology`) | Refuses a training period that ends after the origin. In raw MWh, a 2020 to 2024 climatology is biased low for 2026 because yearly means grow (DATA_NOTES 16.2). Baselines work on normalized values (D-36): lag values divided by the lag capacity, the forecast multiplied by the target capacity of the day |

**Why "same hour yesterday" (D-1) is not used.** At the origin (D-1 10:00), only hours 00 to 09 of D-1 are known. For delivery hours 10 to 23 the same hour of D-1 is still in the future, so a D-1 persistence would use data that is not yet observed. A mixed version (D-1 for hours 00 to 09, D-2 for hours 10 to 23) would compare forecasts of different ages inside one day. Therefore D-2 is the shortest same-hour lag. The code refuses `days_back = 1` (`test_same_hour_of_previous_day_is_refused`).

**Probabilistic baseline.** For each point baseline: errors `actual − forecast` on the delivery hours of the training period, their empirical quantiles, added to the point forecast (`error_quantiles`, `quantile_forecast`; quantiles are sorted so they do not cross).

- Errors are computed on the normalized scale, by delivery hour (24 groups, D-35), at 19 levels from 0.05 to 0.95 (D-34).
- For the climatology the training errors are in-sample (the table is fitted on the same period).

## 4. Periods

From `reports/forecast_setup/periods.csv` (`python -m src.features.periods`):

| Track | Train | Validation | Test, wind | Test, solar |
|---|---|---|---|---|
| A (no weather) | 2020-01-01 to 2024-12-31 (1,827 days) | 2025 (365 days, 359 used) | 2026-01-01 to 2026-09-30 (273 days, 272 used) | 2026-01-01 to 2026-08-31 (243 days, 242 used) |
| B (with weather) | 2024-03-16 to 2024-12-31 (291 days) | 2025 (365 days, 359 used) | as track A | as track A |
| A short (no weather, D-25 check; not in `periods.csv`) | the training rows of track B (wind 2024-03-16 to 2024-12-31 09:00, solar to 2024-10-31) | 2025 (365 days, 359 used) | validation check only | validation check only |

- **The solar test ends in 2026-08** because `sun_uevm` is empty in 2026-09. [verified] (DATA_NOTES 3)
- **Track B starts on 2024-03-16**, not 2024-03-01: the first downloaded main run is 2024-03-14 12 UTC, which serves delivery day 2024-03-16. [verified] in `data/raw/weather`
- **Track B training has no January and no February.** It covers 2024-03-16 to 2024-12-31 only. [verified] from the dates; the effect on the model is not known.
- **Known weather gap days (D-26)**, main run, from `reports/data_audit/weather_known_gaps.csv`:
  - 2025-08-06 to 2025-08-11 (6 days) and 2026-06-12 (1 day) [verified].
  - They are removed from the validation and test of **both** tracks.
  - They are removed from the training of track B (no gap day lies in that period).
  - Track A may train on them (none lies in 2020 to 2024).
  - In the sensitivity run (`d1_00z`) the same rule applies to the gap days of that run.
- **Refines D-25.** D-25 trained both tracks through 2025. Here 2025 is the validation year, and the training periods end in 2024. Before the test the model is retrained on training plus validation (D-37).
- **Training end in practice.** Training must end at the origin of the first validation day: 2024-12-31 10:00 for `rt-gen` data, 2024-11-01 for `uevm` (D-33). With full 365-day capacity windows (D-31) the normalized training data start on 2021-01-01 (wind) and 2021-02-02 (solar target). The solar training end of 2024-11-01 comes from the first validation day only: its origin (2024-12-31 10:00) lies in December, so `uevm` is known up to October (M-2). From 2025-01-02 on the origin lies in January and November is known. [verified] with `capacity.uevm_cutoff`.
- **Rule (D-38): the test year 2026 is used only once, at the very end.** Until then, tuning and model choice use only the validation year, and no evaluation script reads 2026 data. Rolling-origin evaluation inside the test year is [open] (CLAUDE.md 6).

## 5. Metrics

| Metric | Definition | Notes |
|---|---|---|
| MAE | Mean of the absolute error over evaluated hours, in MWh and normalized; also as a share of the mean target on the evaluated hours | Point forecast; for quantile models the 0.5 quantile (D-40) |
| RMSE | Square root of the mean squared error, in MWh and normalized | Point forecast |
| Pinball loss | Mean over hours and the 19 quantile levels of the quantile loss | D-34. Skill score = 1 − model / best baseline (lowest pinball loss among the four baselines on the same hours) |
| Interval coverage | Share of hours where the actual value lies in the central interval | 80 percent (0.10 to 0.90) and 90 percent (0.05 to 0.95), D-34 |
| Interval width | Mean of upper minus lower bound | Same intervals |
| Reliability | For each of the 19 levels, share of hours whose actual value lies below the quantile (ties y = q are not counted as below), against the level; reliability diagram; mean absolute deviation over the levels | D-44. Reliability first, then sharpness (width). `src/evaluation/reliability.py` |
| Crossing share | Share of hours where at least one pair of adjacent levels crosses before sorting; also by delivery hour and by pair of levels | D-40 (4), D-44 |

- Evaluated hours: wind all 24 hours; solar daytime hours of D-20.
- Days: those of section 4.
- Results per track and target, and per year where the period spans more than one year.
- Scale: MWh after converting back with the target capacity (D-36); MAE, RMSE and pinball also normalized.
- All baselines of one case are evaluated on the same hours (hours where every baseline and the target exist).
- The decision metric (imbalance cost, D-23) belongs to the decision stage and is not part of this setup.

## 6. Features

Code: `src/features/build_features.py` (`python -m src.features.build_features`, output `data/interim/features/`, not committed). One row per delivery hour of 2021 to 2025; 2026 is not read (D-38). Every column is registered with the `Feature` specs it is computed from (`column_sources`), and the tests check all of them with `info_set.check_features` and with a poisoning test (every value after D-1 09:00 set to 1e9 leaves the features of day D unchanged).

| Group | Wind | Solar | Status |
|---|---|---|---|
| Recent lags | `wind_rt` at D-1 09:00, 08:00, 07:00 | `sun_rt` at the same hours (D-33) | D-40 |
| Same-hour lags | D-2, D-7 | D-2, D-7 from `sun_rt` | D-30 |
| Scale | Lag values / capacity of the lag series at the origin; target / target capacity of the day (D-31) | same | D-31, D-33 |
| Calendar | Delivery hour, day of year (sin, cos), horizon | same, plus sine of the solar elevation (mean of Konya and Şanlıurfa, middle of the hour) | D-40 |
| Weather (track B) | 100 m and 10 m speed at Çanakkale, İzmir, Balıkesir; mean 100 m speed; its cube; 100 m direction (sin, cos) | shortwave and direct radiation at Konya and Şanlıurfa, their means; 2 m temperature | D-24, D-28, D-29, D-32 |
| Missing weather | `weather_missing`: D-26 gap days or NaN; track B neither trains nor forecasts on them | same | D-26 |
