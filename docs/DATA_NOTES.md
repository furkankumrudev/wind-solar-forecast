# DATA_NOTES

Status: prefilled from the manual audit done in Google Colab on 2026-10-07. Everything below was observed by the student or by code the student ran, unless it is marked **not verified**. Update this file when you learn something new. Do not turn a guess into a fact.

## 1. Sources and access

- Source: EPIAS Transparency Platform, accessed with the Python package `eptr2` (version 1.3.9 in Colab) using the student's own account. Credentials are only in `.env` (never in code, logs or chat).
- Call pattern: `eptr.call("<service>", start_date="YYYY-MM-DD", end_date="YYYY-MM-DD")` returns a pandas DataFrame. `eptr.get_available_calls()` lists 232 services.
- `date` columns are timezone-aware strings with offset `+03:00`.
- Services return an **empty table without raising an error** in some cases. Always check the row count.

## 2. Services and columns (observed)

| Short name | Service | Columns |
|---|---|---|
| `gen` | `rt-gen` | `date, hour, total, naturalGas, dammedHydro, lignite, river, importCoal, wind, sun, fueloil, geothermal, asphaltiteCoal, blackCoal, biomass, naphta, lng, importExport, wasteheat` (`hour` is "HH:00") |
| `mcp` | `mcp` | `date, hour, price (TL/MWh), priceUsd, priceEur` |
| `imb` | `mcp-smp-imb` | `date, time, ptf, smf, positiveImbalance, negativeImbalance, systemStatus` |
| `lep` | `load-plan` | `date, time, lep` (day-ahead demand forecast) |
| `cons` | `rt-cons` | `date, time, consumption` |
| `uevm` | `uevm` | `date, hour (integer), total, naturalGas, dam, lignite, river, importedCoal, sun, wind, fueloil, geothermal, asphaltite, stoneCoal, biomass, naphtha, lng, internationalImport, internationalExport, other` |
| not used | `smp` | `date, hour (full timestamp), systemMarginalPrice` |
| not used | `ren-rt-gen` | Turkish column names (`ruzgar`, `gunes`, ...); narrower coverage, diverges from `rt-gen` after 2023 |
| not used | `ren-uevm`, `ren-ul-gen` | narrow subsets, coverage **not verified** (guess: related to the renewable support scheme) |

Not defined in this account: `imbalance-price`, `dpp`. Present but untested: `kgup-v1`, `dpp-bulk`. `kgup`, `eak` and `ren-capacity` were probed on 2026-10-08, see section 7. `kgup` and `eak` were downloaded in bulk on 2026-10-08, see section 8.

Units of the generation columns (MW or MWh per hour) are **not verified**.

## 3. Raw data inventory

- Location of the first full download: Google Drive folder `wind-solar-forecast/raw`.
- 486 CSV files named `{gen,mcp,imb,lep,cons,uevm}_{YYYY-MM}.csv` (81 months from 2020-01 to 2026-09 times 6 services).
- Completeness: for every month, `gen`, `mcp`, `imb`, `cons` have exactly the expected number of hourly rows. Exceptions:
  - `lep` 2026-05: 720 rows instead of 744. The missing day is 2026-05-12 (all 24 hours), found in the local re-download on 2026-10-08 (see section 6).
  - `uevm` 2026-09: empty file (0 rows). Possibly published with a delay (**not verified**).
- No duplicated timestamps in `gen`. No missing wind values in `gen` (81 months).
- Time per monthly request: about 4 to 6 seconds in Colab. No sign of rate limiting there.
- Rate limit (seen locally on 2026-10-08): the gateway answers HTTP 429 with the message "Throttling limits(80 req/min)" when more than 80 requests per minute are sent. `kgup` and `eak` requests take about 0.5 seconds each, so a full run reaches the limit. `fetch_epias.py --pause SECONDS` waits between requests.

## 4. Findings of the manual audit

### 4.1 Wind
- Monthly maximum of `uevm wind / rt-gen wind` is between 0.99 and 1.04 in all 80 months where both exist. The two series are consistent.
- Monthly maximum of `rt-gen wind` grew from about 5.5 to 6.9 thousand (2020) to about 9.5 to 12.0 thousand (2026).

### 4.2 Solar
- Monthly maximum of `uevm sun / rt-gen sun`: 2020-01: 32.65, 2020-12: 15.51, 2021-12: 8.08, 2022-12: 5.75, 2023: 5.1 to 6.5, 2024: 5.1 to 6.1, 2025: 4.9 to 5.5, 2026-08: 4.87 (2026-05: 6.30).
- Hourly check at noon (hour 12), 2025-08-01: `rt-gen` 2,746; `uevm` 14,424; `ren-ul-gen` 12,416; `ren-rt-gen` 1,345. On 2022-08-01: 1,224; 7,206; 5,982; 1,224.
- Interpretation (not proven): `rt-gen` sees only about one fifth of total solar, and its coverage widened during 2020 to 2022. From 2023 on the ratio is roughly stable.
- Night values (00 to 03 h average): `uevm` 1.1 (2020), 1.6, 2.5, 3.9, 4.2, 13.1 (2025), 18.8 (2026); `rt-gen` 0.0 until 2023, 0.2 (2024), 0.7 (2025), 1.5 (2026). These are small compared with noon values, the cause is **not verified** (hybrid or storage-backed plants, classification, or artifact are possible).

### 4.3 Imbalance prices
- First three rows (2025-08-01, hours 0 to 2), `systemStatus` = "Enerji Açığı" (energy deficit): `positiveImbalance = 0.97 * min(ptf, smf)` and `negativeImbalance = 1.03 * max(ptf, smf)` hold exactly. Examples: ptf 3399.00, smf 3400, pos 3297.03, neg 3502; ptf 3200, smf 3400, pos 3104, neg 3502.
- Not verified for the full period or for other system states. `smf` was 3400 in all three hours, which may be a price cap (**not verified**).
- Resulting per-MWh costs for a day-ahead seller: `c_short = neg - ptf` (produced less than the bid) and `c_surplus = ptf - pos` (produced more than the bid). Row 3: `c_short` = 302, `c_surplus` = 96. Row 1: 103 and 102.

### 4.4 Demand
- `load-plan` and `rt-cons` work. At 2025-08-01 00:00 they differ by about 1 percent (48,308 vs 47,862). Day-ahead publication time of `load-plan` is **not verified**.

## 5. Open questions

1. Which series is the solar target: `rt-gen` from 2023 on, or `uevm`? Decide in the first two weeks, record in DECISIONS.md.
2. What explains the night solar values?
3. Does the imbalance rule hold for all years and system states? Are there price caps or floors?
4. Units of generation columns.
5. Weather source (observed and, if possible, forecast archive). Observed weather as a feature leaks information.
6. Installed capacity series for normalization (none found so far). Fallback: rolling maximum as visible capacity.
7. What does `kgup` contain, and can it serve as an external benchmark?
8. Day-ahead gate closure time (needed to define the forecast origin).
9. Is data before 2020 available (not checked)?

## 6. Fetch status (local re-download, 2026-10-08)

- Script: `src/data/fetch_epias.py`, run as `python -m src.data.fetch_epias --services gen mcp imb lep cons uevm --start 2020-01 --end 2026-09`. Monthly chunks, up to 3 attempts per file, resumable (a valid existing file is not downloaded again). Credentials are read by `eptr2` from `.env` and are never printed or logged; error messages are scrubbed.
- Validation per file (`validate_hourly`): non-empty, row count equals the number of hours in the month, `date` parseable and timezone-aware, no duplicated timestamps, no timestamps outside the month.
- Log: `reports/data_audit/fetch_log.csv`, one row per attempt result (`run_at, service, month, rows, expected, status, attempts, seconds, error`). It is the authoritative record of file status (see D-17).
- Result: 486 requested files (81 months x 6 services), **484 valid** (`ok`), 2 known problems, the same two as in the Colab audit:

| File | Status | Rows / expected | Saved in `data/raw`? | Note |
|---|---|---|---|---|
| `uevm_2026-09` | `empty` | 0 / 720 | No | Empty in all 3 attempts. Possibly published with a delay (**not verified**). Retry later. |
| `lep_2026-05` | `invalid` | 720 / 744 | Yes (raw, as delivered) | Missing day is 2026-05-12 (all 24 hours). Cause **not verified**. |

- `data/raw` holds 485 CSV files (484 valid + `lep_2026-05`). `data/raw` is not in git.
- Tests: `tests/test_fetch.py`, 15 tests (month ranges, request dates, validation, empty/invalid handling, retry, scrubbing of error messages, resume logic, log writing). All use a fake client, no network. Status on 2026-10-08: 15 passed, `ruff check` clean.

## 7. Candidate services (probe, 2026-10-08)

Probe only, no bulk download. Script: `python -m src.data.probe_services`. Windows: 2025-08-01 to 2025-08-03, plus the single days 2020-08-01 and 2022-08-01. A summary, a comparison with local `rt-gen` and `uevm` and the `ren-capacity` responses are in `reports/data_audit/probe/` (`probe_summary.csv`, `probe_comparison.csv`, `ren-capacity_*.csv`); the raw `kgup` and `eak` responses were removed from the repository on 2026-12-23 (last in commit 1de11fc; the script writes them again). Every number below comes from those files. The choice of services is the student's (not decided yet).

Parameters (from the `eptr2` 1.3.9 help mapping): `kgup` and `eak` require `start_date, end_date, region` (optional `org_id, uevcb_id`); the probe used `region="TR1"` and no organization filter. `ren-capacity` requires `period` (first day of a month). No general (non-YEKDEM) installed capacity service was found among the `eptr2` call keys by searching titles for "installed" or "capacity" (that service may exist on the platform but is not exposed in `eptr2`, **not verified**).

### 7.1 Overview

| | `kgup` | `eak` | `ren-capacity` |
|---|---|---|---|
| Platform title (EN) | Final Daily Production Program (FDPP, Turkish KGUP) | Available Installed Capacity (AIC, Turkish EAK) | YEKDEM Installed Capacity |
| Rows returned | 72 / 24 / 24 | 72 / 24 / 24 | 10 / 9 / 9 |
| Resolution | Hourly | Hourly | Monthly snapshot (one row per source type) |
| Columns | `date, time, toplam, dogalgaz, ruzgar, linyit, tasKomur, ithalKomur, fuelOil, jeotermal, barajli, nafta, biokutle, akarsu, gunes, diger` (Turkish names) | same 16 columns as `kgup` | `renewableEnergyType, licencedCapacity, unlicencedCapacity, total` |
| Wind and solar separate? | Yes (`ruzgar`, `gunes`) | Yes (`ruzgar`, `gunes`) | Yes (rows `Rüzgar`, `Güneş`) |
| Data on 2020-08-01? | Yes, but `gunes` = 0 in all hours | Yes, but `gunes` is empty (NaN) in all hours | Yes |
| Data on 2022-08-01? | Yes, but `gunes` = 0 in all hours | Yes, but `gunes` is empty (NaN) in all hours | Yes |
| `date` format | `+03:00`, 24 unique timestamps per day | same | no date column |

First three rows, 2025-08-01 (selected columns):

| Service | time | toplam | ruzgar | gunes |
|---|---|---|---|---|
| `kgup` | 00:00 / 01:00 / 02:00 | 45,602.78 / 43,756.58 / 41,958.93 | 7,475.86 / 7,430.37 / 7,489.93 | 17.42 / 16.16 / 16.39 |
| `eak` | 00:00 / 01:00 / 02:00 | 66,430.11 / 66,455.13 / 66,272.76 | 10,906.53 / 10,853.42 / 10,990.20 | 1,688.93 / 1,687.68 / 1,688.20 |

`ren-capacity` rows for wind and solar (`licencedCapacity` / `unlicencedCapacity` / `total`):

| Period | Wind (`Rüzgar`) | Solar (`Güneş`) |
|---|---|---|
| 2020-08 | 6,747.0 / 52.0 / 6,799.0 | 174.8 / 6,055.0 / 6,229.7 |
| 2022-08 | 8,876.5 / 57.9 / 8,934.5 | 1,310.7 / 7,577.5 / 8,888.2 |
| 2025-08 | 8,140.9 / 138.9 / 8,279.8 | 1,468.8 / 19,635.4 / 21,104.2 |

The 2025-08 response also has a row with an empty `renewableEnergyType` (total 156.0) that the older periods do not have.

### 7.2 Verified (observed in the probe files)

- `kgup` wind vs `rt-gen` wind, same hours: correlation 0.99 / 0.99 / 0.91, mean absolute difference 450 / 276 / 315, mean difference (kgup minus rt-gen) +427 / −276 / +15 (windows 2025-08-01..03 / 2020-08-01 / 2022-08-01; mean `rt-gen` wind 6,502 / 3,737 / 4,393).
- `kgup` solar at 12:00 averaged 15,015 in the 2025 window, close to `uevm` (14,760) and far above `rt-gen` (2,831). In 2020 and 2022 `kgup` solar is 0 in every hour although `uevm` solar at noon was 5,362 and 7,206.
- `eak` wind changes every hour (72 different values in 72 hours; range 8,534 to 12,166 in the 2025 window, 7,769 to 7,817 on 2020-08-01, 11,488 to 11,575 on 2022-08-01). In all 120 probed hours `eak` wind was above `rt-gen` wind.
- `eak` solar in 2025 has a daily shape like generation: about 1,688 at night, 15,581 at 12:00 on 2025-08-01. It was above `rt-gen` solar in all 72 hours.
- `ren-capacity` wind total went down from 8,934 MW (2022-08) to 8,280 MW (2025-08), while the `rt-gen` wind peak grew over the same years (section 4.1). `rt-gen` wind max in the 2025 window (9,715) is above the YEKDEM wind total (8,280).

### 7.3 Interpretation (not verified)

- **`kgup`**: by the platform description it is the final day-ahead schedule that participants notify to the system operator at the opening of the balancing market for the next day. If that holds, it is known before delivery and could be (a) an external "industry" benchmark for the point forecast and (b) a feature. Before using it as a feature, the publication time must be checked against our forecast origin (D-1 gate closure, open question 8). Solar is zero before some date between 2022-08 and 2025-08, so for solar it is only usable in recent years; the exact start date is **not known**. Unit is assumed MWh per hour, **not verified**. Why `kgup` solar matches `uevm` rather than `rt-gen` is **not known**.
- **`eak`**: the name says "available installed capacity", but wind and solar values move hour by hour and solar follows the sun. So for wind and solar it does **not** behave like a fixed installed capacity; it looks more like a declared availability or expected output. Whether it could serve as a capacity denominator for wind is **not known** (it is always above generation in the probe, but it is not stable). Solar is empty in 2020 and 2022. Publication time and whether it is known before delivery are **not known**, so it must not be used as a feature until that is checked.
- **`ren-capacity`**: covers only plants inside the YEKDEM support scheme (platform description). Plants leave YEKDEM after their support period, which would explain the falling wind total, but that is **not verified**. It is therefore **not** total installed capacity and cannot be used directly to normalize `rt-gen` wind. For solar, its `unlicencedCapacity` may tell something about the part of solar that `rt-gen` does not see (section 4.2), **not verified**. Monthly resolution would need forward filling if used.
- Possible use in the project (student's choice): `kgup` as external benchmark and possibly as feature (after the timing check); `eak` and `ren-capacity` at most as cross-checks for the "visible capacity" normalization, not as the normalizer itself. The rolling-maximum fallback (open question 6) is still the default candidate.

### 7.4 Open points from the probe

1. Publication time of `kgup` and `eak` relative to the day-ahead gate closure. Searched on 2026-10-08, not found (section 8.4).
2. First date with non-zero `kgup` solar and non-empty `eak` solar. Answered in section 8.3 (2023-01-01, with a gap in 2023-10 to 2023-12).
3. Difference between `kgup` and `kgup-v1` (first version), not probed.
4. Meaning of the empty-type row in `ren-capacity` 2025-08.
5. Whether a total (non-YEKDEM) installed capacity series exists outside `eptr2`.

## 8. kgup and eak: bulk download and benchmark audit (2026-10-08)

### 8.1 Download

- Command: `python -m src.data.fetch_epias --services kgup eak --start 2020-01 --end 2026-09` (request parameter `region="TR1"`, no organization filter). The six earlier services were not downloaded again.
- Structure (checked on the probe files before the download): one row per hour for the whole country, one column per source (`ruzgar`, `gunes`, ...), 24 unique `date` values per day, `+03:00` offset. Because the shape is the same as `rt-gen` (one row per hour), the validation rule `validate_hourly` is used **unchanged** for both services. The only code changes are: (a) the extra request parameter `region="TR1"` (`EXTRA_PARAMS`), (b) a notes file for empty or all-zero wind and solar columns (`NOTE_COLUMNS`, `column_notes`), which is informational and never makes a file invalid, (c) the option `--pause` (rate limit, section 3).
- Result: 162 files (81 months x 2 services), **all valid**. In the first run 2 files (`eak_2024-09`, `kgup_2024-10`) failed with HTTP 429 (rate limit); they were downloaded again with `--pause 1`. All attempts are in `reports/data_audit/fetch_log.csv`.
- Notes file: `reports/data_audit/fetch_notes.csv`. `kgup` solar (`gunes`) is zero in every hour in 39 months and `eak` solar is empty (NaN) in the same 39 months: 2020-01 to 2022-12 and 2023-10 to 2023-12. Wind has no NaN in either service.

### 8.2 Benchmark audit

Script: `python -m src.data.audit_kgup_eak`. Output: `reports/data_audit/kgup_eak/` (`kgup_wind_vs_rtgen_by_year.csv`, `kgup_solar_daytime_by_year.csv`, `kgup_solar_daytime_monthly.csv`, `eak_by_year.csv`, `eak_wind_monthly.csv`, `first_solar_dates.csv`). Every number below comes from those files. All metrics use only hours where both series are present. Difference = `kgup` minus reference.

**kgup wind vs rt-gen wind** (all hours):

| Year | Hours | Correlation | MAE | Mean difference | Mean rt-gen wind | MAE / mean |
|---|---|---|---|---|---|---|
| 2020 | 8,784 | 0.989 | 189 | −61 | 2,788 | 0.068 |
| 2021 | 8,760 | 0.989 | 220 | −67 | 3,527 | 0.062 |
| 2022 | 8,760 | 0.990 | 232 | −56 | 3,945 | 0.059 |
| 2023 | 8,760 | 0.990 | 227 | −32 | 3,849 | 0.059 |
| 2024 | 8,784 | 0.990 | 251 | +47 | 4,151 | 0.060 |
| 2025 | 8,760 | 0.985 | 345 | +206 | 4,480 | 0.077 |
| 2026 (Jan to Sep) | 6,552 | 0.985 | 415 | +262 | 5,158 | 0.080 |

**kgup solar, daytime hours only**, months where `kgup` solar is not all zero (2023-01 to 2023-09 and 2024-01 to 2026-09). Daytime rule (audit assumption): hour of day h is daytime in month m if the mean `rt-gen` solar at h in m is at least 10 percent of the largest hourly mean in m.

| Year | Months | Reference | Hours | Correlation | MAE | Mean difference | Mean reference | MAE / mean |
|---|---|---|---|---|---|---|---|---|
| 2023 | 9 | rt-gen | 3,158 | 0.946 | 94 | +37 | 970 | 0.097 |
| 2024 | 12 | rt-gen | 4,058 | 0.951 | 232 | −163 | 1,280 | 0.182 |
| 2025 | 12 | rt-gen | 4,048 | 0.836 | 5,915 | +5,817 | 1,895 | 3.122 |
| 2026 | 9 | rt-gen | 3,158 | 0.886 | 7,690 | +7,690 | 2,137 | 3.598 |
| 2023 | 9 | uevm | 3,158 | 0.928 | 3,681 | −3,681 | 4,688 | 0.785 |
| 2024 | 12 | uevm | 4,058 | 0.918 | 4,952 | −4,952 | 6,069 | 0.816 |
| 2025 | 12 | uevm | 4,048 | 0.884 | 1,320 | −947 | 8,658 | 0.153 |
| 2026 | 8 | uevm | 2,828 | 0.950 | 911 | −160 | 9,718 | 0.094 |

(`uevm` 2026-09 is empty, so 2026 has 8 months against `uevm`.)

**eak** by year:

| Year | Hours present / expected | Solar NaN share | Months | Monthly mean ratio eak wind / rt-gen wind: min to max (std) | Share of hours with eak wind > rt-gen wind (lowest month) |
|---|---|---|---|---|---|
| 2020 | 8,784 / 8,784 | 1.000 | 12 | 2.19 to 5.27 (0.96) | 1.000 |
| 2021 | 8,760 / 8,760 | 1.000 | 12 | 2.19 to 4.52 (0.63) | 1.000 |
| 2022 | 8,760 / 8,760 | 1.000 | 12 | 2.06 to 3.78 (0.48) | 1.000 |
| 2023 | 8,760 / 8,760 | 0.252 | 12 | 2.51 to 3.88 (0.50) | 1.000 |
| 2024 | 8,784 / 8,784 | 0.000 | 12 | 1.66 to 3.20 (0.44) | 1.000 |
| 2025 | 8,760 / 8,760 | 0.000 | 12 | 1.64 to 2.43 (0.25) | 1.000 |
| 2026 | 6,552 / 6,552 | 0.000 | 9 | 1.56 to 2.40 (0.27) | 1.000 |

Monthly mean of `eak` wind by year (min to max of the monthly means): 7,216 to 8,420 (2020), 8,713 to 10,203 (2021), 10,314 to 11,988 (2022), 11,455 to 12,268 (2023), 7,865 to 10,950 (2024), 8,423 to 10,021 (2025), 7,580 to 11,809 (2026). Monthly values are in `eak_wind_monthly.csv`.

### 8.3 Verified (observed in the files above)

- `kgup` and `eak` are complete for 2020-01 to 2026-09: every hour present, no duplicated or missing timestamps, no NaN in wind.
- `kgup` wind follows `rt-gen` wind closely in every year (correlation 0.985 to 0.990, MAE 6 to 8 percent of mean wind). The mean difference changes sign: `kgup` is below `rt-gen` in 2020 to 2023 and above it from 2024 on (+206 in 2025, +262 in 2026), and MAE grows in 2025 and 2026.
- First hour with non-zero `kgup` solar: 2023-01-01 07:00. First hour with non-empty `eak` solar: 2023-01-01 00:00. Both are again zero / empty in 2023-10 to 2023-12 and present from 2024-01 on.
- The scale of `kgup` solar changes. Daytime monthly mean `kgup / rt-gen` is 1.00 to 1.09 in 2023-01 to 2023-09, 0.83 to 0.97 in 2024, 0.79 to 0.82 in 2025-01 and 2025-02. From 2025-03 `kgup / uevm` is 0.70 (2025-03), 0.91 (2025-04) and 0.94 to 1.10 in the following months, except 2026-05 (0.73). In 2026-05 the daily maximum of `kgup` solar is 2,550 to 7,622 on days 1 to 21 and 12,031 to 19,038 on days 22 to 31.
- So `kgup` solar matches `rt-gen` until early 2025 and `uevm` after that. The yearly solar table mixes the two regimes in 2025.
- `eak` wind is above `rt-gen` wind in every hour of every month (2020-01 to 2026-09). The ratio of monthly means changes a lot within a year (for example 2.19 to 5.27 in 2020) and becomes smaller and more stable over the years (std 0.96 in 2020, 0.25 to 0.27 in 2025 and 2026). The level of `eak` wind falls between 2023 (monthly means about 11,500 to 12,300) and 2024 (7,900 to 10,900).

### 8.4 Not verified / not known

- **Publication time of `kgup` and `eak`: not found.** Searched on 2026-10-08: the `eptr2` 1.3.9 help mapping and API schema (`mapping/help.py`, `assets/eptr2_api_schema.json`, wrapper docstrings in `calls/generation.py`), the EPIAS Transparency Platform technical documentation (`https://seffaflik.epias.com.tr/electricity-service/technical/en/index.html` and `/tr/index.html`, sections 5.70 AIC, 5.71 FDPP, 5.73 FDPP first version), the platform page of the service (renders without text for a non-browser client), and one web search. None of them gives a publication time. The only timing statement is in the service description (same text in `eptr2` and in the technical documentation, section 5.71.1): the schedule is what a unit "anticipates to realize in the following day and notifies the System Operator at the opening of the balancing power market". That says when the plan is **notified**, not when it is **published** on the platform, and it does not say how that time relates to the day-ahead gate closure. The `eak` description has no timing statement at all.
- Therefore `kgup` must not be used as a model feature until the publication time is known. Using it as an external benchmark (comparison of errors after the fact) does not need the publication time.
- Why `kgup` solar switches from the `rt-gen` scale to the `uevm` scale around 2025-03, why it is zero in 2023-10 to 2023-12, and what happened in 2026-05 (days 1 to 21): **not known** (a change in which plants are included is a guess, not checked).
- Why `kgup` wind moves from below to above `rt-gen` from 2024 on: **not known**.
- What `eak` wind measures. It is always above generation, but it is far from a fixed capacity (it changes hour by hour and its level drops by about a third between 2023 and 2024). Whether the drop reflects a definition change: **not known**.
- Unit of `kgup` and `eak` values (MW or MWh per hour): **not verified**.
- The daytime rule (10 percent of the monthly peak of the `rt-gen` profile) is an audit choice; other thresholds were not tried.

## 9. Regulatory notes (secondary sources, to be verified)

The points below come from **secondary sources**. They must be checked against the text published in the Official Gazette (Resmî Gazete) before they are used in the report.

- (a) **Definition of KGÜP** (final daily production program): the generation value that the balancing responsible party anticipates for the next day, depending on its obligations and on the day-ahead market result, and notifies to the system operator at the opening of the balancing power market. Source: lexpera.com.tr, amendment of the Electricity Market Balancing and Settlement Regulation (Elektrik Piyasası Dengeleme ve Uzlaştırma Yönetmeliği). The same wording is in the `eptr2` and EPIAS service descriptions (section 8.4).
- (b) EPIAS, "Karşılığı Olmayan Piyasa İşlemlerine İlişkin Yöntem" (method on market transactions without backing), dated 23.10.2025: describes that the KGÜP quantity can be updated.
- (c) Official Gazette amendment of 21 January 2025: unlicensed producers connected to the transmission system are obliged to notify KGÜP and available capacity (emre amade kapasite). Source: alomaliye.com.
- **Hypothesis, not proven:** the switch of `kgup` solar from the `rt-gen` scale to the `uevm` scale from 2025-03 on (section 8.3) may be linked to amendment (c). No evidence beyond the timing has been checked.
- Consequence for the project: `kgup` is not known at the forecast origin and is a reference series only (D-19, D-21).

Other findings recorded so far:

- API rate limit: about 80 requests per minute, HTTP 429 above that (section 3).
- `eak` and `ren-capacity` are ruled out as normalizers (D-18): `eak` wind moves hour by hour and changes level between 2023 and 2024 (section 8.3); `ren-capacity` covers only YEKDEM plants and falls while generation grows (section 7.2). The default normalization is a rolling-window maximum of the target series.

## 10. Hourly master table, imbalance rule, solar evidence (2026-10-08)

### 10.1 Master table

- Script: `python -m src.data.build_master`. Output: `data/processed/hourly_master.parquet` (about 19 MB, not in git, rebuilt from `data/raw`), checks in `reports/data_audit/master_checks.csv`, column list in `docs/DATA_DICTIONARY.md` (generated).
- 59,160 hourly rows, 2020-01-01 00:00 to 2026-09-30 23:00 (+03:00), continuous, no duplicates, every month has the expected number of hours. 75 value columns, each with a `missing_<column>` flag. Nothing is filled.
- Row gaps, all documented: `uevm` 720 hours (2026-09), `lep` 24 hours (2026-05-12; the other days of `lep_2026-05` are used, its only validation problem is the missing day). No other source has a missing hour.
- `kgup_sun` is delivered as 0 in 2020-01 to 2022-12 and 2023-10 to 2023-12; in the master table these hours are NaN with `missing_kgup_sun` = true (not reported is not zero output; raw files unchanged). `eak_sun` is NaN in the same months.
- `mcp` `price` and `mcp-smp-imb` `ptf` are equal in all 59,160 hours (tolerance 0.005).
- Ex-post costs `ex_post_c_short = imb_price_neg - ptf_imb` and `ex_post_c_surplus = ptf_imb - imb_price_pos` have role `ex_post`; `feature_candidates()` excludes them, and also `kgup_*` (reference, D-19), `eak_*` (exploratory, D-18) and flags. Tested.

### 10.2 Imbalance price rule

Script: `python -m src.data.check_imbalance_rule`. Output: `reports/data_audit/imbalance/`. Tolerance 0.02 TL/MWh.

**Verified:**

- 2020 to 2025: `imb_price_pos = 0.97 * min(ptf, smf)` and `imb_price_neg = 1.03 * max(ptf, smf)` hold in **every hour** (share 1.000 in every year and every system status; `rule_by_year.csv`, `rule_by_status_year.csv`). The rule holds up to 2025-12-31 23:00 and fails from 2026-01-01 00:00.
- 2026 (January to September): both parts hold in 1.3 percent of hours. By status: `balanced` 98.9 percent; `energy_deficit` positive part 97.9 percent, negative part 0 percent; `energy_surplus` positive part 0 percent, negative part 83.0 percent.
- Candidate coefficients (`rule_candidates_by_month_status.csv`): in `energy_deficit` hours, `imb_price_neg = 1.06 * max(ptf, smf)` holds in 40.5 percent (2026-01) to 99.7 percent (2026-06) of hours per month; in `energy_surplus` hours, `imb_price_pos = 0.94 * min(ptf, smf)` holds in 7.3 percent (2026-05) to 98.8 percent (2026-01).
- Hours matching none of the candidates in 2026 (`rule_unexplained_values_2026.csv`): positive price 1,538 hours, almost all at −106 (1,468) or −103 (70); negative price 983 hours, mostly at 154.5 (429), 3,784.2 (394), 3,677.1 (89), 5,008.5 (57), 4,866.75 (12). Arithmetically these are 1.06 or 1.03 times −100, 150, 3,570 and 4,725.
- Price extremes per year (`price_extremes_by_year.csv`), maximum (hours at that value): `ptf` 982 (2), 1,217 (204), 4,800 (473), 4,200 (175), 3,000 (719), 3,400 (1,023), 4,500 (54) for 2020 to 2026; `smf` 2,000 (1), 1,217 (259), 4,800 (732), 4,200 (219), 3,000 (719), 3,400 (2,565), 4,500 (57). Minimum is 0 for `smf` in every year and for `ptf` in every year except 2021 (15.4). Hours at 0: `ptf` 34, 0, 5, 10, 4, 42, 395; `smf` 256, 8, 109, 66, 106, 369, 936.
- System status shares and mean ex-post costs (`status_costs_by_year.csv`): `energy_deficit` share 0.549 (2020), 0.654, 0.795, 0.698, 0.635, 0.650, 0.513 (2026). Mean `ex_post_c_short` in deficit hours: 45, 52, 278, 280, 346, 382, 999 TL/MWh. Mean `ex_post_c_surplus` in surplus hours: 70, 113, 674, 661, 736, 901, 861 TL/MWh. In `balanced` hours both costs are small (8 to 74).

**Not verified:**

- That the repeated maxima (for example 3,000 in 719 hours of 2024, 3,400 in 2025) are regulatory price caps, and that 0 is a floor. Plausible from the counts, not checked against regulation.
- What rule applies from 2026-01-01. The 1.06 / 0.94 coefficients and the fixed values (−100, 150, 3,570, 4,725 times a coefficient) are patterns in the data, not a known rule. Consequence: the 0.97 / 1.03 formula describes 2020 to 2025 only; 2026 costs are much higher in deficit hours. **Resolved by D-23 (2026-10-09):** the cost model uses the delivered hourly prices (`ex_post_c_short`, `ex_post_c_surplus`) for all years, the formula is not used in code, and results are also reported separately for 2020 to 2025 and 2026. Section 11 describes the 2026 regime.

### 10.3 Solar series evidence (no target chosen)

Script: `python -m src.data.solar_evidence`. Output: `reports/data_audit/solar/` (`solar_daytime_monthly.csv`, `kgup_period_comparison.csv`, `solar_gap_2023.csv`, `solar_daily_2026-05.csv`, `solar_monthly.png`). Daytime rule D-20 (provisional).

**Verified:**

- Daytime monthly mean `uevm / rt-gen` (min to max over the months of each year): 15.4 to 33.5 (2020), 6.5 to 12.6 (2021), 4.8 to 6.7 (2022), 4.2 to 5.2 (2023), 4.5 to 5.4 (2024), 4.4 to 4.9 (2025), 4.3 to 5.5 (2026).
- `kgup` solar before 2025-03 (23 months with data): close to `rt-gen` (correlation 0.933, MAE 180, ratio of means 0.92), far from `uevm` (ratio of means 0.19). From 2025-03 (19 months): close to `uevm` (18 months with `uevm`; correlation 0.945, MAE 826, ratio of means 0.97), far from `rt-gen` (ratio 4.50). By monthly daytime mean, `kgup` is nearer to `rt-gen` in all 23 months before 2025-03 and nearer to `uevm` in all 18 comparable months from 2025-03 (2026-09 has no `uevm`).
- Gap: in 2023-10, 2023-11 and 2023-12 `kgup` and `eak` have no solar value in any hour, while `rt-gen` and `uevm` have data (all-hour monthly means `rt-gen` 428, 324, 296; `uevm` 2,097, 1,386, 1,238).
- 2026-05: on days 1 to 21 the daily daytime mean `kgup / uevm` is 0.43 to 0.62 and `kgup / rt-gen` 2.29 to 3.21, so `kgup` is between the two series. From day 22 to 31 `kgup / uevm` is 1.03 to 1.46.

**Not verified:**

- The cause of the switch in 2025-03, of the 2023-10..12 gap and of 2026-05 days 1 to 21. The link with the 21 January 2025 amendment (section 9) is a hypothesis only.
- Which series is the right solar target (D-04 stays open; this section is evidence for that decision, not the decision).

## 11. 2026 imbalance price regime and ex-post costs (2026-10-09)

Script: `python -m src.data.imbalance_regime`. Output: `reports/data_audit/imbalance_regime/` (`ratio_modes_by_month_status.csv`, `fixed_values_2026.csv`, `first_break.csv`, `cost_stats_by_year.csv`, `cost_extremes_2026.csv`). Tolerance 0.02 TL/MWh as in section 10.2. This section describes the data only. **No cause is claimed.**

### 11.1 Verified (observed in the files above)

- **First break of the 0.97 / 1.03 rule:** the last hour where both parts hold is 2025-12-31 23:00; the first failure is **2026-01-01 00:00** (`energy_deficit`, ptf 3,057.34, smf 3,400). In that hour the positive part still holds (2,965.62 = 0.97 × 3,057.34); the negative price is 3,784.20 instead of 1.03 × 3,400 = 3,502. No hour fails before it (`first_break.csv`).
- **Most frequent ratios** `imb_price_pos / min(ptf, smf)` and `imb_price_neg / max(ptf, smf)` per month and status, 2025-10 to 2026-09 (`ratio_modes_by_month_status.csv`; share = hours with that ratio / all hours of the group; the ratio is undefined where the base price is 0):
  - 2025-10 to 2025-12: 0.97 and 1.03 in every status (surplus positive part 89 to 100 percent; the rest has base price 0).
  - `balanced` (1 to 30 hours per month): 0.97 and 1.03 in all months of 2026 (one 2026-02 hour at 1.0815).
  - `energy_deficit`, positive: 0.97 in 84 percent (2026-05) to 100 percent of hours; the rest are negative prices or undefined ratios (up to 21 hours in 2026-05).
  - `energy_deficit`, negative: 1.113 in 60 percent of hours in 2026-01, then 24, 9, 7, 1, 0, 3, 2, 2 percent (2026-02 to 2026-09); 1.06 in the other hours (40, 76, 91, 92, 99, 100, 97, 98, 98 percent).
  - `energy_surplus`, positive: 0.94 in 99 percent (2026-01), 77, 51, 16, 7, 32, 81, 83, 84 percent (2026-02 to 2026-09). Hours with undefined ratio (min(ptf, smf) = 0): 1, 54, 147, 270, 321, 79, 27, 16, 20. Fixed −106 is among the three most frequent values in 2026-03 to 2026-06 (2 to 14 percent of hours).
  - `energy_surplus`, negative: 1.03 in 54 percent (2026-05) to 99 percent; 1.0815 in up to 21 percent (2026-01).
- **Fixed values in 2026** (`fixed_values_2026.csv`; for each: hours, months, status, ptf and smf in those hours):
  - −106 (positive price): 1,468 hours, 2026-01 to 2026-09, all `energy_surplus`, mostly daytime (top hours 10 to 15). smf = 0 in 64 percent and ptf = 0 in 25 percent of these hours; smf ≤ 149, ptf median 200. −106 = 1.06 × (−100).
  - −103 (positive price): 70 hours, 2026-02 to 2026-06, all `energy_deficit`, ptf = 0 in 49 percent, ptf median 0.06. −103 = 1.03 × (−100).
  - 154.5 (negative price): 437 hours (all hours at this value; section 10.2 counted 429 that match no coefficient), all `energy_surplus`, ptf = 0 in 83 percent, smf = 0 in 94 percent. 154.5 = 1.03 × 150. 159 (2 hours, `energy_deficit`) = 1.06 × 150.
  - 3,784.2 (negative price): 394 hours, **2026-01 to 2026-03 only**, all `energy_deficit`, **smf = 3,400 in every one of these hours** (ptf 1,642.69 to 3,400, median 3,400). 3,784.2 = 1.06 × 3,570 and 3,570 = 1.05 × 3,400. 3,677.1 (89 hours, same months, 99 percent `energy_surplus`, ptf = 3,400 in every hour) = 1.03 × 3,570.
  - 5,008.5 (negative price): 57 hours, **2026-04 to 2026-09 only**, all `energy_deficit`, **smf = 4,500 in every hour** (4,500 is the 2026 maximum of both ptf and smf), evening hours (18 to 22). 5,008.5 = 1.06 × 4,725 and 4,725 = 1.05 × 4,500. 4,866.75 (12 hours, `energy_surplus`, ptf = 4,500 in every hour) = 1.03 × 4,725.
- **Ex-post costs per year** (`cost_stats_by_year.csv`, all hours; trimmed mean cuts 5 percent of hours in each tail; EUR uses the daily median of `ptf / ptf_eur`):

  | Year | c_short mean / median / trimmed / p95 (TL) | c_surplus mean / median / trimmed / p95 (TL) | c_short mean (EUR) | c_surplus mean (EUR) | sum(c_short) / sum(ptf) | sum(c_surplus) / sum(ptf) |
  |---|---|---|---|---|---|---|
  | 2020 | 28 / 10 / 24 / 89 | 33 / 10 / 27 / 125 | 3.6 | 4.3 | 0.102 | 0.120 |
  | 2021 | 39 / 21 / 31 / 122 | 46 / 19 / 33 / 205 | 3.6 | 4.4 | 0.076 | 0.091 |
  | 2022 | 235 / 120 / 198 / 762 | 189 / 80 / 128 / 881 | 13.2 | 10.7 | 0.093 | 0.075 |
  | 2023 | 213 / 84 / 181 / 745 | 232 / 75 / 181 / 1,035 | 8.9 | 9.1 | 0.097 | 0.106 |
  | 2024 | 242 / 90 / 200 / 897 | 286 / 81 / 229 / 1,270 | 6.8 | 8.1 | 0.108 | 0.128 |
  | 2025 | 271 / 102 / 218 / 1,052 | 352 / 99 / 280 / 1,500 | 6.1 | 8.1 | 0.104 | 0.134 |
  | 2026 (Jan to Sep) | 546 / 184 / 449 / 2,142 | 447 / 106 / 362 / 1,868 | 10.3 | 8.4 | 0.270 | 0.224 |

- **Is the 2026 mean driven by extremes?** In TL and EUR, not more than in other years: mean / trimmed mean is 1.22 (c_short) and 1.23 (c_surplus) in 2026, against 1.18 to 1.25 and 1.24 to 1.48 in 2020 to 2025. The top 1 percent of hours carries 6.8 percent (c_short) and 7.0 percent (c_surplus) of the 2026 cost sum (`cost_extremes_2026.csv`). The median also rises (c_short 102 → 184 TL). So the whole distribution of c_short moved up in 2026, not only its tail. In EUR, the 2026 mean of c_short is 1.7 times 2025 and below 2022; c_surplus in EUR is about the same as 2023 to 2025.
- Hours at the fixed values (2,090 in 2026) have a lower mean c_short (225 TL) than the other 2026 hours (697 TL).
- **Relative costs need care:** the hourly ratio `cost / ptf` explodes where ptf is close to 0 (2026: 395 hours with ptf = 0 are excluded, maximum ratio 52,999, mean 11.2 against median 0.065). Use the median, the trimmed mean or `sum(cost) / sum(ptf)` to compare years, not the mean of hourly ratios. By `sum(cost) / sum(ptf)`, both costs were 8 to 13 percent of PTF in 2020 to 2025 and 22 to 27 percent in 2026.
- In 2020 to 2025, `c_surplus / ptf` is at most 1 (positive price ≥ 0); in 2026 it exceeds 1 in hours with a negative positive price. Neither cost is negative in any hour of any year.

### 11.2 Not verified

- **Why** the regime changed on 2026-01-01. The coefficients 1.06 and 0.94, the factor 1.05, and the levels −100, 150, 3,400, 3,570, 4,500 and 4,725 are arithmetic patterns in the data, not a known rule.
- Whether 3,400 (2026-01 to 2026-03) and 4,500 (2026-04 to 2026-09) are price caps of smf / ptf, whether −100 and 150 are a floor and a reference level for negative or near-zero prices, and whether the cap changed on 2026-04-01. The timing (the 3,784.2 hours end in March, the 5,008.5 hours start in April) is consistent with a cap change, but this is **not checked against regulation**.
- Whether the EUR conversion (daily median of `ptf / ptf_eur`) matches the official exchange rate used by EPIAS.

## 12. Weather sources (probe, 2026-10-09)

Probe only, no bulk download: 21 small GET requests, about 0.3 to 0.8 seconds each. Script: `python -m src.data.probe_weather`. Output: `reports/data_audit/weather_probe/` (`probe_summary.csv`; the CSV per probe and location was removed from the repository on 2026-12-23, last in commit 1de11fc; the script writes them again). No API key, account or credential was used; none is needed for the free API. `.env` was not read.

Locations are **city centre coordinates, not plant locations** (limitation): wind Çanakkale (40.15, 26.41), İzmir (38.42, 27.14), Balıkesir (39.65, 27.89), Hatay (36.20, 36.16); solar Konya (37.87, 32.48), Şanlıurfa (37.16, 38.80). The API snaps them to its grid (ERA5 0.25°: for example Çanakkale → 40.25, 26.50).

### 12.1 Open-Meteo endpoints (from the documentation, read on 2026-10-09)

| Endpoint | What it is | Coverage (documentation) | Run time known? |
|---|---|---|---|
| `archive-api.open-meteo.com/v1/archive` | Reanalysis (ERA5 0.25° from 1940, ERA5-Land 0.1°, ECMWF IFS 9 km from 2017) | ERA5 daily, about 5 days delay | Not a forecast |
| `historical-forecast-api.open-meteo.com/v1/forecast` | "Each run's first few hours are stitched into a continuous hourly timeseries" | "Coverage starts around 2022", per model from 2017 (ECMWF IFS HRES) to 2022 | **No**, runs cannot be selected; short lead times only |
| `previous-runs-api.open-meteo.com/v1/forecast` | Variables `<var>_previous_dayN`, "aligned to fixed lead-time offsets of 1–7 days"; `previous_day1` is the value predicted 24 hours before the valid time | "Most models are archived from January 2024" | **No** initialisation time is given, only the lead offset |
| `single-runs-api.open-meteo.com/v1/forecast` | One complete run chosen with `run=` (UTC initialisation time) | ECMWF IFS HRES from March 2024 (documentation: 2024-03-14); most other models from 2026-04-02; IFS runs at 00, 06, 12, 18 UTC, horizon 10 days | **Yes** (`run=`); publication "typically 4–6 hours" after initialisation for global models; a 00 UTC run is "generally accessible from about 04–06 UTC" |

Secondary sources, names only, **not tested** (some need an account or registration): Copernicus Climate Data Store (ERA5, needs an account), ECMWF Open Data (recent forecasts only), NASA POWER, Meteostat, Turkish State Meteorological Service (MGM).

### 12.2 Verified (observed in the probe files)

- **Variables:** all eight requested variables exist in the archive (ERA5), the historical forecast and the forecast APIs: `wind_speed_10m`, `wind_speed_100m`, `wind_direction_10m`, `wind_direction_100m`, `temperature_2m`, `cloud_cover`, `shortwave_radiation`, `direct_radiation`. Units as delivered: km/h (wind speed), ° (direction), °C, % (cloud cover), W/m² (radiation). No variable was missing.
- **(a) Back to 2020-01-01:** ERA5 for 2020-01-01 to 2020-01-31 (744 hours) has no NaN in any of the 8 variables at any of the 6 locations (one request for all 6 locations).
- **ERA5 delay:** a request on 2026-10-09 for 2026-09-25 to 2026-10-08 returns values up to 2026-10-03 23:00 UTC; later hours are NaN (36 percent of the window).
- **(b) Historical forecast archive:** returns full days for 2020-01-01, 2021-06-01, 2022-06-01 and 2023-06-01 (default `best_match`). On 2020-01-01 the `best_match` values are identical to `models=ecmwf_ifs`. The correlation of its 100 m wind with ERA5 on that day (Çanakkale) is 0.96. No run time is returned.
- **(b) Previous runs** (one day each, Çanakkale; probed 2023-12-01, 2024-02-01, 2024-04-01, 2024-07-01, 2024-10-01, 2025-01-01, 2025-06-01): `wind_speed_10m_previous_day1/2` and `shortwave_radiation_previous_day1/2` are empty on 2023-12-01 and present from 2024-02-01; `wind_speed_100m_previous_day1/2` is empty on 2023-12-01 and 2024-02-01 and present from 2024-04-01. The response has no field for the run time.
- **(b) Single runs:** `models=ecmwf_ifs` with `run=2024-06-01T00:00` and `run=2026-09-01T00:00` returns 72 hours (3 forecast days); `run=2024-01-01T00:00` returns HTTP 400 "The requested model run is not available". `shortwave_radiation` is NaN in the first hour of the run (lead 0).
- **(c) Time stamps:** with `timezone=GMT` the `time` field is an ISO string without offset, in UTC (`2020-01-01T00:00`); with `timezone=Europe/Istanbul` it is local time without offset and the response has `utc_offset_seconds = 10800`; with `timeformat=unixtime` it is seconds since 1970 UTC. The local and UTC series of the same day are shifted by 3 hours as expected (Çanakkale, 2020-01-01). Mapping to the master table: request UTC (or unixtime) and convert with `pd.to_datetime(time, utc=True).tz_convert("Europe/Istanbul")`. The documentation says that with a named time zone "Daylight saving time (DST) changes within the requested range are ignored", which is another reason to request UTC.
- **(d) Errors:** invalid requests return HTTP 400 with a JSON body `{"error": true, "reason": ...}`. No rate-limit headers were present in any response. HTTP 429 was not triggered (not tested, on purpose).

### 12.3 Not verified

- Which run and which lead time `previous_dayN` uses exactly (initialisation time versus valid time, and the publication delay). So it is **not verified** that `previous_day1` or `previous_day2` was available before the forecast origin D-1 10:00 (D-21).
- The real publication time of each archived single run. The documentation gives "typically 4–6 hours" after initialisation; the archive does not record it per run.
- Which models `best_match` uses in the historical forecast archive in each period (only one day was compared).
- The exact first date of the previous-runs and single-runs archives (the probe used single days; the documentation says January 2024 and 2024-03-14).
- Rate limits and 429 behaviour beyond the documentation. Documentation (open-meteo.com/en/terms): free API "Less than 10'000 API calls per day, 5'000 per hour and 600 per minute", and "300.000 calls / month".
- Whether the hour labels match EPIAS: radiation is documented as the "average of the preceding hour", so the value at 01:00 describes 00:00 to 01:00. The EPIAS hour convention (start or end of the hour) is **not verified**.

### 12.4 Terms of use and attribution (open-meteo.com/en/terms and /en/licence, read on 2026-10-09)

- The free API is for **non-commercial use only**; free use needs no API key (none was used). A course project is assumed to be non-commercial (interpretation, not confirmed by Open-Meteo).
- Data licence **CC BY 4.0**. Attribution: "You must include a link next to any location Open-Meteo data are displayed", for example "Weather data by Open-Meteo.com" linking to https://open-meteo.com/, and "give appropriate credit, provide a link to the licence, and indicate if changes were made". The underlying providers have their own licences (ECMWF: CC-BY; Copernicus: own licence); the page does **not** give an exact credit wording for them.
- Optional citation: Zippenfenig, P. (2023). Open-Meteo.com Weather API. Zenodo. https://doi.org/10.5281/ZENODO.7970649.

### 12.5 Risks

- **Short forecast archive:** day-ahead forecasts with a usable lead time exist only from 2024 (previous runs: from 2024-02 for 10 m wind and radiation, between 2024-02 and 2024-04 for 100 m wind; single runs ECMWF IFS from March 2024). A weather model can be trained and tested on about 2.5 years, against 6.75 years of generation data.
- **Leakage through the historical forecast archive:** it stitches the first hours of each run, so for a delivery hour it holds a forecast made only a few hours earlier. It is close to an observation and **must not** be used as a day-ahead feature.
- **Leakage through reanalysis:** ERA5 is published about 5 days late. Lagged observations from just before the origin would not be available in real time unless the lag is at least about 5 days. In a backtest the lag must respect this delay, or the limitation must be stated.
- **Point locations:** city centres are not plant locations; national wind and solar output depends on many sites.
- **Run timing:** the D-1 00 UTC run (03:00 local) is documented as accessible from about 04–06 UTC (07:00 to 09:00 local), before the origin D-1 10:00 local; the 06 UTC run (accessible about 13:00 to 15:00 local) is after it. This holds only if publication is on time every day (**not verified**).

## 13. Weather: publication time and pilot download (2026-10-09)

### 13.1 Publication time of the IFS runs

Sources read on 2026-10-09:

- **ECMWF dissemination schedule** (confluence.ecmwf.int/display/DAC/Dissemination+schedule, page last updated 2026-10-07), rows for the IFS medium-range forecast `ifs-ens-cf` (stream `oper`, type `fc`), steps 0 to 90 by 1 hour: 00 UTC run "05:45 -> 06:12" UTC; 12 UTC run "17:45 -> 18:12" UTC. In Europe/Istanbul (UTC+3): **08:45 to 09:12** (00 UTC run) and **20:45 to 21:12** (12 UTC run). Steps 150 to 360: 06:29 to 07:34 and 18:29 to 19:34 UTC. That these rows describe exactly the run served by Open-Meteo as `ecmwf_ifs` is **not verified**.
- **Open-Meteo Single Runs documentation:** publication "typically 4–6 hours" after initialisation for global models; a 00 UTC run is "generally accessible from about 04–06 UTC" (07:00 to 09:00 local).
- **Open-Meteo Model Updates page:** the model table is loaded dynamically and gave no IFS times; the page recommends to "wait an additional 10 minutes after the forecast update has been applied".
- **Open-Meteo metadata API** (`api.open-meteo.com/data/<model>/static/meta.json`), one observation on 2026-10-09: `ecmwf_ifs` run 2026-10-09 00:00 UTC, `last_run_availability_time` 06:49:10 UTC = **09:49 local** (6 h 49 min after initialisation); `ecmwf_ifs025` 07:41:24 UTC = 10:41 local.

Result:

- **D-1 00 UTC run before the origin D-1 10:00 local: not verified.** The ECMWF schedule (08:45 to 09:12 local) and the one observed Open-Meteo availability (09:49 local, 11 minutes before the origin) leave almost no margin, and the Open-Meteo documentation (04 to 06 UTC) disagrees with the observation. The archive does not record when each past run became available. Per D-24 the **D-2 12 UTC run is the main run** and the D-1 00 UTC run is a sensitivity test.
- **D-2 12 UTC run:** disseminated by ECMWF at 20:45 to 21:12 local on D-2, about 13 hours before the origin. The Open-Meteo availability time of a 12 UTC run was **not observed**.

### 13.2 Pilot download

Command: `python -m src.data.fetch_weather --start 2025-03 --end 2025-03 --pause 2` (62 requests: 31 delivery days × 2 run kinds, all 6 locations per request). Raw files: `data/raw/weather/single_runs_{d2_12z,d1_00z}_2025-03.csv` with `.units.json` and `ATTRIBUTION.txt` (not in git). Log: `reports/data_audit/weather_fetch_log.csv`. Checks: `python -m src.data.weather_pilot --month 2025-03`, output `reports/data_audit/weather_pilot/` (`pilot_checks_2025-03.csv`, `pilot_correlations_2025-03.csv`). ERA5 for the same local month was fetched once for the comparison (`data/raw/weather/era5_2025-03.csv`).

**Verified:**

- Both run kinds: 31 delivery days, all 186 day-locations have 24 hours, no NaN in any of the 8 variables. 13,392 raw rows per kind (72 hours per run), 4,464 delivery-day rows.
- Units as delivered: wind speed **m/s** (`wind_speed_unit=ms`), direction °, temperature °C, cloud cover %, radiation W/m². ERA5 wind also m/s.
- A 12 UTC run starts at its initialisation hour (first time stamp 12:00 UTC) and covers 72 hours. The delivery day D (00:00 to 23:00 Europe/Istanbul) is UTC D-1 21:00 to D 20:00; after `tz_convert("Europe/Istanbul")` every day-location has local hours 0 to 23 and offset +03:00. Lead times: 33 to 56 hours (D-2 12 UTC), 21 to 44 hours (D-1 00 UTC).
- Correlations, 744 hours of 2025-03 per location (`pilot_correlations_2025-03.csv`); "rt-gen" is national `wind_rt`:

| Location | Run | Forecast vs ERA5, 10 m | Forecast vs ERA5, 100 m | Forecast 100 m vs rt-gen wind | ERA5 100 m vs rt-gen wind |
|---|---|---|---|---|---|
| Çanakkale | D-2 12 UTC / D-1 00 UTC | 0.856 / 0.868 | 0.877 / 0.884 | 0.677 / 0.670 | 0.772 |
| İzmir | D-2 12 UTC / D-1 00 UTC | 0.746 / 0.752 | 0.762 / 0.763 | 0.754 / 0.780 | 0.754 |
| Balıkesir | D-2 12 UTC / D-1 00 UTC | 0.883 / 0.888 | 0.854 / 0.867 | 0.803 / 0.831 | 0.860 |
| Hatay | D-2 12 UTC / D-1 00 UTC | 0.685 / 0.707 | 0.706 / 0.728 | 0.215 / 0.196 | 0.355 |
| Konya | D-2 12 UTC / D-1 00 UTC | 0.814 / 0.827 | 0.859 / 0.871 | 0.400 / 0.405 | 0.438 |
| Şanlıurfa | D-2 12 UTC / D-1 00 UTC | 0.604 / 0.601 | 0.617 / 0.614 | 0.136 / 0.082 | 0.184 |

- Mean 100 m wind speed in 2025-03, forecast D-2 12 UTC / ERA5 (m/s): Çanakkale 6.98 / 7.09, İzmir 4.89 / 3.97, Balıkesir 5.18 / 5.39, Hatay 3.33 / 3.02, Konya 3.41 / 4.04, Şanlıurfa 3.80 / 3.94. Mean `wind_rt`: 4,648.

**Not verified:**

- One month only; behaviour in other months and years is not known.
- Whether all runs from 2024-03-14 on exist in the single-runs archive (the documentation gives that start date; the probe of section 12 found 2024-01-01 missing and 2024-06-01 present).
- The availability time of each archived run (13.1).
- The hour convention of radiation (average of the preceding hour) against the EPIAS hour label (section 12.3).

### 13.3 Full download plan (not run; numbers replaced in 14.2)

`python -m src.data.fetch_weather --start 2024-03 --end 2026-09 --plan`: 31 months, 2 run kinds, **1,888 requests**; counted conservatively as one call per location: 11,328 weighted calls. With the default pause of 6 seconds (600 requests or 3,600 weighted calls per hour, below the free limits of 5,000 per hour and 600 per minute) and a daily budget of 6,000 weighted calls (free limit 10,000), the download takes about **3.4 hours over 2 days**. How Open-Meteo counts a request with 6 locations and 8 variables is **not verified**. Delivery days before about 2024-03-16 have no run in the archive and will be logged as missing. The script stops at the daily budget and resumes on the next day (valid monthly files are not downloaded again).

## 14. Weather: local solar check and preparation of the full download (2026-10-09)

### 14.1 Local solar check (pilot files only, no network)

Command: `python -m src.data.weather_pilot --month 2025-03 --offline` (reads `data/raw/weather/single_runs_*_2025-03.csv`, the cached `era5_2025-03.csv` and the master table; no request is sent). Output: `reports/data_audit/weather/solar_correlations_2025-03.csv` and `reports/data_audit/weather/wind_correlations_2025-03.csv` (the wind table of section 13.2 as CSV).

Hourly correlation of forecast radiation (Konya, Şanlıurfa, and the mean of the two) with national `sun_uevm` and `sun_rt`, 2025-03, daytime hours of the provisional rule D-20 only (341 hours = 31 days × 11 hours). Radiation is delivered as the mean of the preceding hour and the EPIAS hour convention is not verified (section 12.3), so two alignments are given: **same** (radiation labelled t with generation at t) and **next** (radiation labelled t+1, the mean over t to t+1, with generation at t). Values are D-2 12 UTC / D-1 00 UTC.

| Location | Alignment | Variable | vs `sun_uevm` | vs `sun_rt` |
|---|---|---|---|---|
| Konya | same | shortwave | 0.765 / 0.769 | 0.671 / 0.671 |
| Konya | same | direct | 0.756 / 0.766 | 0.673 / 0.681 |
| Konya | next | shortwave | 0.903 / 0.912 | 0.813 / 0.819 |
| Konya | next | direct | 0.863 / 0.877 | 0.787 / 0.797 |
| Şanlıurfa | same | shortwave | 0.778 / 0.744 | 0.654 / 0.627 |
| Şanlıurfa | same | direct | 0.738 / 0.694 | 0.619 / 0.585 |
| Şanlıurfa | next | shortwave | 0.823 / 0.792 | 0.713 / 0.687 |
| Şanlıurfa | next | direct | 0.769 / 0.731 | 0.666 / 0.637 |
| Mean of both | same | shortwave | 0.808 / 0.793 | 0.695 / 0.682 |
| Mean of both | same | direct | 0.818 / 0.802 | 0.710 / 0.697 |
| Mean of both | next | shortwave | 0.915 / 0.904 | 0.809 / 0.799 |
| Mean of both | next | direct | 0.904 / 0.892 | 0.806 / 0.796 |

**Verified:** the numbers above (from `solar_correlations_2025-03.csv`), computed without any network call.

**Not verified / limitations:**

- The tables of 13.2 and 14.1 are based on **one month** (2025-03) only. They are a sanity check, not an estimate of skill for other months or years.
- The relation between wind speed and wind generation is **not linear** (power curve: cut-in, roughly cubic rise, rated plateau, cut-out), so a Pearson correlation of wind speed with generation understates or misstates the dependence. The same holds, less strongly, for radiation and solar output (clipping, angle, temperature).
- Which alignment is correct depends on the EPIAS hour convention (not verified).
- Locations are city centres, not plant locations.

### 14.2 Changes to the fetch script

- Delivery days whose run is earlier than the documented archive start (2024-03-14 00:00 UTC, `ARCHIVE_START`) are **not requested** and are counted as `expected_missing_days` in the log: 15 days for D-2 12 UTC (2024-03-01 to 2024-03-15) and 14 days for D-1 00 UTC (2024-03-01 to 2024-03-14). Without this, a resumed run would download the incomplete month 2024-03 again each time.
- New options without network use: `--status` (progress from the log and the files on disk) and `--verify` (scan of all monthly files, written to `reports/data_audit/weather/weather_verify.csv`). The two pilot rows of the log were extended with the new empty column `expected_missing_days`.
- Updated plan (replaces the numbers in 13.3): **1,859 requests**, 11,154 weighted calls, about 3.4 hours at a 6 second pause, 2 days at the daily budget of 6,000 weighted calls.

### 14.3 Full download: instructions (not run by Claude Code)

To be run by the student in a separate terminal (PowerShell), from the project folder:

```powershell
cd C:\Projects\wind-solar-forecast
.\.venv\Scripts\Activate.ps1
python -m src.data.fetch_weather --start 2024-03 --end 2026-09
```

If PowerShell blocks `Activate.ps1`, call the environment's Python directly: `.\.venv\Scripts\python.exe -m src.data.fetch_weather --start 2024-03 --end 2026-09`.

- Duration: 1,859 requests at about 6.6 seconds each (6 s pause plus about 0.6 s per request in the pilot), about 3.4 hours of run time. The daily budget (6,000 weighted calls per UTC day, about 1,000 requests) stops the run after about 1.8 hours with status `budget_stop`; the UTC day starts at 03:00 Europe/Istanbul. Total: **2 days**. The 372 weighted calls of the pilot count against the budget of 2026-10-09 (UTC).
- Progress: `python -m src.data.fetch_weather --start 2024-03 --end 2026-09 --status` (valid month files, remaining requests, last status per month, calls today).
- Resume: run the same download command again. Valid monthly files are skipped without a request. A month that was interrupted (Ctrl+C) or ended `incomplete` or `error` is downloaded again as a whole. After `budget_stop`, wait until the next UTC day.
- Final check: `python -m src.data.fetch_weather --start 2024-03 --end 2026-09 --verify`. Expected result if everything worked: 62 month-kinds with a file, **0** unexpected missing day-locations, **29** expected missing days (runs before 2024-03-14), **0** NaN values in delivery rows. Exit code 0 means this holds.

## 15. Weather NaN audit (2026-10-13)

Trigger: `python -m src.data.fetch_weather --start 2024-03 --end 2026-09 --verify` reported "NaN values in delivery rows: 4603" after the full download. Audit script (no network, raw files only read, nothing filled): `python -m src.data.weather_nan_audit`. Outputs: `reports/data_audit/weather/nan_breakdown.csv`, `reports/data_audit/weather/variable_availability.csv`, `reports/data_audit/weather_known_gaps.csv`. The manual audit by the student was recomputed from the files; all its numbers match, with one refinement (ERA5, first bullet).

### 15.1 Verified (recomputed from `data/raw/weather`)

- **68,275 NaN cells** when all 63 weather CSV files are stacked into one table:
  - 32,256 belong to the ERA5 pilot file `era5_2025-03.csv` (4,608 rows × 7 columns). Refinement: the file itself has **no NaN**. It has only `location`, `time_utc`, `wind_speed_10m` and `wind_speed_100m` (only wind speed was requested for the pilot comparison); the 7 other columns (`run_utc` and 6 weather variables) are empty only in the stacked table. The file is not a model input (D-27).
  - 36,019 are in the single-runs files: 22,398 at lead 0 (first hour of the run), 4,603 in delivery rows, 9,018 in other hours outside the delivery day.
- **Lead 0:** on every complete run-day (1,846) exactly 2 cells per location are NaN at lead 0, `shortwave_radiation` and `direct_radiation` (22,152 cells = 1,846 × 6 × 2). The other 246 lead-0 NaN cells are on gap days. Lead 0 is outside the delivery day for both run kinds (d2_12z: D-2 12:00 UTC; d1_00z: D-1 00:00 UTC = D-1 03:00 local), so these values are never used.
- **Delivery rows:** 266,832 rows (1,853 run-days × 6 locations × 24 hours). 4,603 NaN cells, **all** in these 7 run-days, which have NaN in every one of their 24 hours and 6 locations:
  - d2_12z delivery days 2025-08-06 (861 cells), 2025-08-07 (864), 2025-08-08 (288), 2025-08-09 (575), 2025-08-11 (719);
  - d1_00z delivery days 2025-08-08 (720), 2026-06-24 (576).
- **Absent run-days** (no row in the file): d2_12z 2025-08-10 and 2026-06-12; d1_00z 2025-08-06, 2025-08-07, 2025-08-09, 2025-08-10. For all six the fetch log has HTTP 400 "The requested model run is not available".
- Together: 13 run-days, 78 day-locations (36 + 30 + 6 + 6), listed in `weather_known_gaps.csv` with `gap_type` (`nan` or `absent`), the missing variables and the cause.
- **Complete run-days have no scattered NaN:** 0 NaN cells in their delivery rows and 0 in their other hours outside lead 0.
- Variables missing on the gap days differ from day to day (for example 2025-08-08 d2_12z: `temperature_2m` and `direct_radiation` only; 2025-08-09 d2_12z: the four wind variables only). No variable is missing on all gap days. By local hour the NaN cells are spread evenly (190 to 192 per hour); by location 766 to 768.
- **Available share of expected delivery hours** (`variable_availability.csv`; expected hours include the absent days): d2_12z 99.35 to 99.68 percent per variable (`wind_speed_10m` and `wind_speed_100m` 99.354, `wind_direction_10m` 99.356, `wind_direction_100m` 99.356, `temperature_2m` 99.462, `cloud_cover` 99.677, `shortwave_radiation` 99.677, `direct_radiation` 99.569); d1_00z 99.36 to 99.46 percent (`temperature_2m` 99.355, all others 99.462).
- After the gaps are registered, `--verify` reports 0 unexpected missing day-locations and 0 unexpected NaN values (exit code 0).

### 15.2 Not verified

- **Why** the runs of 2025-08-04 to 2025-08-09 (both kinds) and of 2026-06-10 (12 UTC) and 2026-06-23 (00 UTC) are absent or partly empty at the source. The days cluster in early August 2025, but no cause has been checked (archive problem at Open-Meteo or ECMWF, or something else).
- Whether a later request would return complete data for these days. They are not requested again unless `--recheck-gaps` is used.
- Whether lead 0 radiation is NaN by design (radiation is often an accumulated or averaged quantity over the previous hour, which is undefined at lead 0); this is plausible, **not checked** in the documentation.

### 15.3 Changes to `fetch_weather.py`

- Retries with exponential backoff (5, 10, 20 s; at most 4 attempts; `Retry-After` respected for HTTP 429) for: network errors (`URLError`, broken connection), timeouts, empty or half JSON (`JSONDecodeError`), malformed bodies, HTTP 429 and 5xx. Other HTTP 4xx are not retried.
- HTTP 400 "model run is not available" is permanent: not retried, written to `weather_known_gaps.csv`, and not requested again in later runs. `--recheck-gaps` requests known gap days again and removes a gap that comes back complete.
- A month with missing days now requests only the missing days and keeps the other rows on disk (before: the whole month was requested again).
- `--verify` and `--status` show known gaps separately from unexpected missing values.
- Tests without network: `tests/test_fetch_weather_retry.py`, `tests/test_weather_nan_audit.py`.

## 16. Hour alignment and EDA (2026-10-13)

No model, no network, raw files only read. Numbers only; interpretation is left to the student.

### 16.1 Hour alignment of weather forecasts

Script: `python -m src.data.weather_alignment`. Output: `reports/data_audit/weather/hour_alignment.csv` (all correlations), `hour_alignment_best.csv` (best shift per group, reported, **not chosen**), `hour_alignment_notes.txt`.

- **Shift convention:** shift **+k** pairs generation at local hour t with the forecast value labelled **t − k**, taken from the **same run** (every run covers 72 hours, so t ± 2 h is always inside it; no value from a neighbouring day's run is used). **The pilot alignment "same" is k = 0; the pilot alignment "next" (radiation labelled t + 1 paired with generation at t, `weather_pilot.ALIGNMENTS["next"] = -1`) is k = −1.**
- Data: both run kinds separately, delivery rows of 2024-03 to 2026-09, without the 13 known gap days of `weather_known_gaps.csv` (D-26, D-27) and without the ERA5 pilot. Wind: `wind_speed_100m` (and its cube) against `wind_rt`, all hours, 22,128 (d2_12z) and 22,176 (d1_00z) hours. Solar: `shortwave_radiation` and `direct_radiation` against `sun_uevm`, daytime hours of D-20 only, 10,115 and 10,138 hours (`sun_uevm` is empty in 2026-09). Wind group means: `mean_wind_3` (Çanakkale, İzmir, Balıkesir), `mean_wind_4` (plus Hatay, for comparison); solar: `mean_solar_2` (Konya, Şanlıurfa). For the cube, the cubes are averaged over locations.

**Verified (in the CSV files):**

- **Solar:** k = −1 has the highest correlation in **every** case (2 run kinds × 2 variables × 3 locations or groups × 4 periods). `mean_solar_2`, d2_12z, shortwave: k = −2 / −1 / 0 / +1 / +2 = 0.778 / **0.897** / 0.812 / 0.597 / 0.360 (all years); per year k = −1 is 0.948 (2024), 0.952 (2025), 0.950 (2026) against k = 0 0.857, 0.859, 0.866. Direct radiation: 0.881 (k = −1) against 0.817 (k = 0), all years. Gain of k = −1 over k = 0 per location (all years, shortwave): Konya 0.111, Şanlıurfa 0.050. d1_00z gives the same picture (shortwave `mean_solar_2` 0.896 against 0.811).
- **Wind:** differences between shifts are small. `mean_wind_3`, d2_12z, speed, all years: 0.832 / 0.847 / 0.856 / **0.857** / 0.850 (k = −2 .. +2), so k = +1 is above k = 0 by 0.0007. Per year the best shift changes: k = 0 in 2024 (0.885) and 2025 (0.862), k = +1 and +2 equal in 2026 (0.849). Cube, `mean_wind_3`, all years: 0.784 (k = 0), 0.786 (k = +1). `mean_wind_4`: 0.819 (k = 0), 0.824 (k = +1). By location (speed, all years) the best shift is k = 0 (Balıkesir), k = +1 (Çanakkale, İzmir), k = +2 (Hatay); the largest gain over k = 0 among the three wind locations is 0.0025 for speed and 0.0046 for the cube (Çanakkale).
- **Hatay:** correlation of its 100 m wind speed with national wind generation is 0.15 (k = 0, d2_12z, all years; 0.08 to 0.20 by year), against 0.69 to 0.78 for the three other wind locations.
- For solar, the correlation over all years together (0.897) is lower than in each single year (0.948 to 0.952); the level of `sun_uevm` rises from year to year (16.2).

**Not verified:**

- What the EPIAS hour label means (start or end of the delivery hour). The best solar shift k = −1 is consistent with an hour labelled by its start combined with radiation labelled by the end of the averaging hour (Open-Meteo documents radiation as the mean of the preceding hour), but **neither label convention has been checked** against EPIAS or Open-Meteo documentation in this project.
- Whether the small wind differences between k = 0 and k = +1 are stable or noise.

### 16.2 EDA of the master table (no weather data)

Script: `python -m src.data.eda`. Output: `reports/eda/` (15 CSV, 10 PNG; every figure has its numbers in a CSV). Wind = `wind_rt`, solar = `sun_uevm` on D-20 daytime hours (rule on the `rt-gen` profile). Units not verified (MWh per hour). 2026 is January to September; `sun_uevm` has no 2026-09.

**Verified (in the CSV files):**

- **Yearly means** (`wind_yearly_mean.csv`, `solar_yearly_mean.csv`): wind 2,788 (2020), 3,527, 3,945, 3,849, 4,151, 4,480, 5,158 (2026). Solar, daytime: 2,825 (2020), 3,268, 3,721, 4,508, 6,069, 8,658, 9,718 (2026).
- **Daily profiles** (`*_profile_*.csv`, `*_profile_*.png`): wind has its lowest mean at hour 10 and its highest at hour 19 or 20 in every year; by calendar month the mean ranges from 2,997 (May) to 4,736 (July). Solar daytime mean peaks at hour 12 in every year.
- **Wind ramps** (`wind_ramps_by_year.csv`, `wind_ramp_hist.png`; change from the previous hour): standard deviation 169 (2020), 211, 226, 238, 252, 279, 351 (2026). Hours with |change| ≥ 500: 71, 211, 274, 372, 463, 605, 834; ≥ 1,000: 0, 5, 2, 10, 8, 39, 91; ≥ 1,500: 0, 0, 0, 0, 2, 11, 15 (2020 to 2026). Largest rise 3,246 and fall −2,906, both in 2026. Hours with |change| ≥ 10 percent of the 365-day maximum (candidate a): 32, 18, 10, 18, 10, 33, 49 (2020 uses a window that is not yet full).
- **Autocorrelation** (`acf.csv`, `acf.png`): wind, all years, lags 1, 2, 3, 6, 12, 24, 48, 168 h: 0.994, 0.980, 0.960, 0.887, 0.753, 0.580, 0.316, 0.182; within single years lag 24 is 0.47 to 0.59 and lag 168 is 0.03 to 0.17. Solar daytime within single years: lag 1 0.84 to 0.87, lag 6 −0.40 to −0.27, lag 24 0.93 to 0.95, lag 168 0.85 to 0.90. Pooled over all years the solar values differ strongly (lag 6: 0.14, lag 12: 0.52), so the pooled solar ACF should not be read alone.
- **Normalization candidates** (`*_normalization_by_year.csv`, `*_normalization_drift.csv`, `*_normalization.png`). All candidates use only hours before t (`closed="left"`): (a) maximum of the last 365 days, (b) 99th percentile of the last 365 days, (c) 99th percentile of the last 90 days, (d) all-time maximum so far. Range of the yearly mean normalized value over 2021 to 2026 (years with a full window):
  - wind: (a) 0.399 to 0.460 (range 0.062), (b) 0.435 to 0.501 (0.066), (c) 0.452 to 0.487 (**0.034**), (d) as (a) (0.062); raw yearly means 3,527 to 5,158 (coefficient of variation 0.137, against 0.026 to 0.048 normalized).
  - solar, daytime: (a) 0.486 to 0.516 (0.030), (b) 0.549 to 0.590 (0.042), (c) 0.545 to 0.571 (**0.026**), (d) as (a) (0.030); raw 3,268 to 9,718 (coefficient of variation 0.447, against 0.022 to 0.025).
  - (a) and (d) are identical in every year except 2024 for wind (0.4206 against 0.4204): with growing capacity the 365-day maximum almost never falls below the all-time maximum.
  - Share of hours with a normalized value above 1: (a) and (d) 0.05 to 0.7 percent; (b) wind 1.0 to 4.0 percent, solar 4.1 to 9.4 percent; (c) wind 1.2 to 2.4 percent, solar 3.3 to 6.0 percent.
  - In 2020 the 365-day windows are not full (`window_full_share` 0.003); the 90-day window is full in 75 percent of 2020 wind hours.
- **Correlation matrix, all hours 2020 to 2026** (`correlation_pearson.csv`, `correlation_spearman.csv`). Pearson: wind with sun −0.03, ptf 0.12, smf 0.11, load_plan 0.22, consumption 0.23; sun with ptf −0.04, smf −0.04, load_plan 0.40, consumption 0.39; ptf with smf 0.90; load_plan with consumption 0.97. Spearman values differ by at most 0.09. `sun_uevm` here includes night hours.
- **Mean wind by system status** (`wind_by_system_status.csv`), all years: `energy_deficit` 3,870 (38,254 hours), `energy_surplus` 4,115 (19,104), `balanced` 3,610 (1,802). By year, surplus minus deficit: +439 (2020), +584, +607, +487, +151, −331 (2025), −338 (2026).

**Not verified:**

- Units of the generation series (MWh per hour assumed).
- Whether the yearly changes come from capacity growth, weather, curtailment or coverage; this EDA does not separate them.
- Which normalizer and which window length are right for the model (D-18 (d) keeps the window length open; 16.2 is evidence for that decision, not the decision).

## 17. Alignment decisions, normalization check, forecast setup (2026-10-25)

No model trained, no network, raw files only read. Numbers only; the open choices stay with the student.

### 17.1 Cloud cover alignment (D-28)

Script: `python -m src.data.weather_alignment`. `cloud_cover` was added as a solar feature. Expected sign is negative, so the best shift is the one with the most negative correlation (column `expected_sign` in `hour_alignment_best.csv`). The 720 earlier rows of `hour_alignment.csv` are unchanged (same correlations and hours). Daytime hours of D-20, against `sun_uevm`, without the known gap days.

**Verified (in the CSV files):**

- The correlation becomes more negative from k = −2 to k = +2 in **every** run kind, location and year (24 rows), so k = +2 is "best" in every row. It lies at the edge of the tested range.
- `mean_solar_2`, d2_12z, all years: −0.230 / −0.276 / −0.322 / −0.361 / −0.382 (k = −2 .. +2); per year at k = 0: −0.281 (2024), −0.347 (2025), −0.435 (2026). Konya at k = 0: −0.278; Şanlıurfa −0.266 (all years). d1_00z: `mean_solar_2` −0.329 at k = 0, −0.382 at k = +2.
- For comparison, shortwave radiation, `mean_solar_2`, d2_12z: 0.897 at k = −1 (16.1).

**Not verified:**

- Why the correlation keeps falling with k. A daily cycle of cloud cover (for example more convective cloud in the afternoon) could produce this without any hour shift between the two labels. This is a hypothesis, not checked. Shifts beyond ±2 were not computed.
- Whether Open-Meteo `cloud_cover` is an instantaneous value or an hourly mean (not checked in the documentation).

### 17.2 Normalization check (D-18 (d))

Script: `python -m src.data.normalization_check`. Output: `reports/eda/normalization_check/` (14 CSV, 3 PNG). Candidates as in 16.2: (a) maximum of the last 365 days, (b) 99th percentile of the last 365 days, (c) 99th percentile of the last 90 days, all from hours strictly before t. Relative amplitude of a year = (largest − smallest monthly mean) / mean of the monthly means; `ratio_to_raw` = relative amplitude of a candidate / that of the raw series in the same year. Summary over 2021 to 2025 (full years with full windows).

**Verified (in the CSV files):**

- **Wind** (`wind_seasonal_amplitude*.csv`):
  - Raw mean relative amplitude: 0.619.
  - Mean `ratio_to_raw` (min to max): (a) 0.957 (0.860 to 0.991), (b) 0.970 (0.876 to 1.008), (c) 1.029 (0.831 to 1.179).
  - Correlation of the normalized monthly profile with the raw monthly profile: (a) 0.986, (b) 0.984, (c) 0.970.
- **Solar, daytime** (`solar_seasonal_amplitude*.csv`):
  - Raw mean relative amplitude: 0.701.
  - Mean `ratio_to_raw`: (a) 0.872 (0.829 to 0.938), (b) 0.941 (0.879 to 1.032), (c) 0.791 (0.743 to 0.846).
  - Correlation with the raw profile: (a) 0.935, (b) 0.915, (c) 0.822.
  - Month of the lowest monthly mean: raw January in every year except 2025 (December); normalized December in most years.
  - Month of the highest monthly mean: raw July or August; normalized June in 2024 to 2026 for all three candidates.
- **Wind ramps, raw against normalized** (`wind_ramps_raw_vs_normalized.csv`, `wind_ramps.png`; change from the previous hour; 2020 to 2026, 2026 is January to September with 6,552 hours):
  - Raw standard deviation: 169 to 351. Normalized: (a) 0.025 to 0.030, (b) 0.027 to 0.033, (c) 0.027 to 0.033.
  - Raw hours with |change| ≥ 1,000: 0, 5, 2, 10, 8, 39, 91. Raw hours with |change| ≥ 500: 71, 211, 274, 372, 463, 605, 834.
  - Normalized hours with |change| ≥ 0.10: (a) 25, 18, 10, 18, 10, 33, 49; (b) 32, 32, 21, 25, 21, 52, 71; (c) 34, 27, 16, 28, 20, 48, 79.
  - Counts for 0.05 and 0.15 are in the CSV.
- In 2020 the 365-day windows are not full (`window_full_share.csv`).

**Not verified:**

- The raw within-year amplitude also contains capacity growth during the year: for solar, the raw series grows strongly within 2024 and 2025 (16.2), which can raise the raw December level. So `ratio_to_raw` below 1 does not separate "removes seasonality" from "removes growth".
- For a normalized change, each hour is divided by its own normalizer. The change therefore mixes the change of generation with the change of the normalizer.
- Which candidate and window are right for the model. D-18 (d) stays open.

### 17.3 Forecast setup and leakage tests (D-30)

- Setup written to `docs/FORECAST_SETUP.md`, with each item marked verified, assumption or open.
- Code without model training:
  - `src/features/info_set.py`: origin, last observed hour, forbidden columns, candidate feature lists for tracks A and B, `check_features`.
  - `src/models/baselines.py`: last value, same hour D-2 and D-7, climatology, error-quantile baseline.
  - `src/features/periods.py`: writes `reports/forecast_setup/periods.csv`.
- Tests (`tests/test_info_set.py`, `tests/test_baselines.py`, `tests/test_periods.py`), all on synthetic data:
  - Every candidate feature list passes the check.
  - Ex-post, `kgup`, `eak`, price, status, `load_plan`, ERA5 and `missing_*` columns are refused.
  - A same-hour lag of D-1 is refused.
  - No candidate lag reads an hour after D-1 09:00 for any delivery hour.
  - Hatay is refused for wind features.
  - The D-1 00 UTC run is refused unless the sensitivity flag is set.
  - `cloud_cover` is refused while its alignment is open.
  - Setting every value after D-1 09:00 to 1e9 leaves all four point baselines unchanged.
  - The climatology refuses a training period that ends after the origin.
  - The error quantiles do not change when values after the training end change, and they do not cross.
- **Verified** (`periods.csv`, `weather_known_gaps.csv`, `data/raw/weather`):
  - The first delivery day with main-run weather is 2024-03-16.
  - D-26 removes 6 days from 2025 (2025-08-06 to 2025-08-11) and 1 day from 2026 (2026-06-12).
  - Days used:
    - wind test: 272 of 273;
    - solar test: 242 of 243;
    - validation: 359 of 365;
    - track B train: 291, with no January or February.
- **Not verified:**
  - Whether lagged `sun_uevm` is published before the origin (settlement data, see FORECAST_SETUP 2.1).
  - The publication delay of `rt-gen`.
  - The EPIAS hour label.

## 18. uevm publication delay and baselines on the validation year (2026-10-25)

One network call (18.1). No model trained. The test year 2026 was not read (D-38). Raw files unchanged.

### 18.1 Publication delay of `uevm`

Script: `python -m src.data.uevm_lag` (one `eptr2` call, raw data not saved). Output: `reports/data_audit/uevm_publication_lag/uevm_days.csv`, `uevm_lag_summary.csv`.

**Verified:**

- Call on 2026-10-25 16:35 local for 2026-09-25 to 2026-10-25: 144 rows returned.
- 2026-09-25 to 2026-09-30 complete (24 rows, `sun` and `wind` filled); no row for 2026-10-01 to 2026-10-25.
- **Last complete day 2026-09-30, delay 25 days.**
- `uevm_2026-09` was empty on 2026-10-08 (section 6).

**Not verified:**

- That `uevm` is always published as a whole month, and how many days after the month ends. Two observations only; the M-2 rule of D-33 is a conservative assumption.

### 18.2 Baselines on the validation year 2025

Script: `python -m src.models.run_baselines`. Output: `reports/baselines/` (`metrics.csv`, `mae_by_hour.csv`, `error_quantiles.csv`, `info.csv`, `mae_by_baseline.png`, `mae_by_hour.png`, `interval_coverage.png`).

Setup (FORECAST_SETUP, D-30 to D-38):

- Normalized scale, capacity = 99th percentile of the last 365 days, fixed at the origin.
- Wind: target and lags `wind_rt`, all hours.
- Solar: target `sun_uevm`, lags `sun_rt`, daytime hours of D-20.
- Training ends at 2024-12-31 10:00 (wind) and 2024-11-01 (solar, `uevm` cutoff). With full capacity windows the training hours start on 2021-01-01 (wind, 35,050 hours) and 2021-02-02 (solar, 15,364 daytime hours).
- Validation: 359 days (6 D-26 days removed). Evaluated hours, the same for all baselines of a case: wind 8,616, solar 3,976.
- Probabilistic baseline: 19 empirical quantiles of the normalized training errors by delivery hour.

**Verified (in the CSV files):**

| Case | Baseline | MAE MWh | RMSE MWh | MAE norm. | RMSE norm. | Pinball MWh | Cover. 80 | Width 80 MWh | Cover. 90 | Width 90 MWh |
|---|---|---|---|---|---|---|---|---|---|---|
| wind | last value | **1,839** | 2,420 | **0.197** | 0.258 | **683** | 0.798 | 5,914 | 0.909 | 8,119 |
| wind | same hour D-2 | 2,332 | 2,935 | 0.249 | 0.314 | 867 | 0.804 | 7,697 | 0.904 | 10,058 |
| wind | same hour D-7 | 2,675 | 3,269 | 0.286 | 0.350 | 978 | 0.805 | 8,698 | 0.901 | 10,928 |
| wind | climatology | 1,977 | **2,358** | 0.212 | **0.252** | 708 | 0.788 | 6,265 | 0.891 | 7,514 |
| solar | last value | 3,938 | 5,056 | 0.285 | 0.366 | 785 | 0.846 | 7,290 | 0.926 | 10,093 |
| solar | same hour D-2 | 2,152 | 2,819 | 0.157 | 0.209 | 752 | 0.839 | 7,037 | 0.923 | 9,549 |
| solar | same hour D-7 | 2,418 | 3,106 | 0.175 | 0.226 | 845 | 0.820 | 7,494 | 0.921 | 10,055 |
| solar | climatology | **1,382** | **1,840** | **0.104** | **0.141** | **526** | 0.734 | 4,307 | 0.835 | 5,638 |

- **Wind:**
  - Lowest MAE and pinball loss: last value (1,839 MWh; 683).
  - Lowest RMSE: climatology (2,358 against 2,420).
  - By delivery hour, last value has the lowest MAE in hours 0 to 15 (1,377 at hour 0, 1,984 at hour 15) and climatology in hours 16 to 23. At hour 16 the two are within 3 MWh (2,069 against 2,072).
  - Coverage of the four baselines: 0.788 to 0.805 (80 percent interval) and 0.891 to 0.909 (90 percent interval).
- **Solar:**
  - Climatology has the lowest MAE, RMSE and pinball loss, and the lowest MAE in every evaluated delivery hour (6 to 18).
  - Its coverage is the lowest: 0.734 (80 percent) and 0.835 (90 percent).
  - The other three baselines cover 0.820 to 0.846 (80 percent) and 0.921 to 0.926 (90 percent).
  - Last value (the `sun_rt` value at D-1 09:00 for all hours) has MAE 10,335 at hour 6 and 9,610 at hour 18.
- **Checks:**
  - For wind, target and lag capacity are the same, so the D-2 and last-value MAE in MWh equal |w(t) − w(t − 48 h)| and |w(t) − w(D-1 09:00)|. An independent recomputation gave the same values (2,331.98 and 1,839.27 on 8,616 hours).
  - Mean capacity 2025: wind 9,349; solar target (`uevm`) 14,078; solar lag (`sun_rt`) 2,830.

**Not verified:**

- The daytime mask of D-20 is computed per month from the `rt-gen` profile of that month (evaluation mask only, not a feature).
- The climatology training errors are in-sample, which may make its intervals too narrow; this was not separated from other causes.
- 2020 is not used in normalized training because its 365-day windows are not full (implementation choice of D-31).

## 19. Feature table and linear quantile regression on the validation year (2026-10-25)

No network. The test year 2026 was not read: the master table is cut before 2026-01-01 and weather files after 2025-12 are not opened (`load_runs(..., until=...)`). Raw files unchanged.

### 19.1 Feature table

Script: `python -m src.features.build_features` (output `data/interim/features/`, not committed). Columns and rules: FORECAST_SETUP section 6, D-40.

**Verified (script output and checks):**

- 43,824 rows per case (2021-01-01 to 2025-12-31). Wind: 23 feature columns, solar: 18.
- Rows marked `evaluate`: wind all, solar 20,250 (daytime hours of D-20).
- `weather_missing`: 28,224 hours. These are the hours before 2024-03-16 (28,080) and the 6 D-26 days of 2025 (144).
- Spot checks:
  - `lag_obs_h0` × lag capacity = `wind_rt` at D-1 09:00.
  - The D-2 lag matches the master table.
  - The horizon runs from 14 to 37.
  - The solar elevation on 2025-06-21 peaks at hour 12 with 75.6° (expected about 90 − 37.5 + 23.4 ≈ 76°).

### 19.2 Linear quantile regression

Scripts: `python -m src.models.run_linear_quantile`; solver `src/models/quantile_regression.py`. scipy and statsmodels are not installed and no package could be installed without network, so the solver is an own numpy implementation of the Frisch-Newton interior point method (Koenker). Tests compare it with the exact solution found by enumerating all vertices on small problems (difference below 1e-6) and with the sample quantile in the intercept-only case.

Output: `reports/models/linear_quantile/`:

- CSV: `comparison.csv` (baselines and models in one table), `mae_by_hour.csv`, `coefficients.csv`, `fit_info.csv`, `summary.csv`.
- PNG: `pinball_by_method.png`, `mae_by_hour.png`, `interval_coverage.png`.

**Verified (in the CSV files):**

- Training and running time (`summary.csv`):

  | Case | Track | Training rows | Training period | Design columns | Fit time, 19 quantiles | Crossing before sort |
  |---|---|---|---|---|---|---|
  | wind | A | 35,050 | 2021-01-01 to 2024-12-31 09:00 | 31 | 5.9 s | 0.8 % |
  | wind | B | 6,970 | 2024-03-16 to 2024-12-31 09:00 | 45 | 1.6 s | 9.3 % |
  | solar | A | 15,364 | 2021-02-02 to 2024-10-31 | 21 | 2.6 s | 1.7 % |
  | solar | B | 2,775 | 2024-03-16 to 2024-10-31 | 29 | 0.4 s | 31.3 % |

  - All 76 fits converged.
  - The whole script, including feature building and baselines, ran in 110 s.
- Evaluation hours are identical for all six methods and equal to the baseline hours: wind 8,616, solar 3,976. The baseline numbers are unchanged from 18.2.

| Case | Method | MAE MWh | RMSE MWh | MAE / mean | Pinball MWh | Skill vs best baseline | Cover. 80 | Width 80 MWh | Cover. 90 | Width 90 MWh |
|---|---|---|---|---|---|---|---|---|---|---|
| wind | last value (best baseline) | 1,839 | 2,420 | 0.417 | 683 | 0.000 | 0.798 | 5,914 | 0.909 | 8,119 |
| wind | climatology | 1,977 | 2,358 | 0.448 | 708 | −0.0365 | 0.788 | 6,265 | 0.891 | 7,514 |
| wind | linear QR, track A | 1,603 | 2,048 | 0.363 | 592 | 0.133 | 0.811 | 5,423 | 0.903 | 6,647 |
| wind | linear QR, track B | **915** | **1,171** | **0.207** | **338** | **0.504** | 0.739 | 2,491 | 0.859 | 3,215 |
| solar | climatology (best baseline) | 1,382 | 1,840 | 0.161 | 526 | 0.000 | 0.734 | 4,307 | 0.835 | 5,638 |
| solar | same hour D-2 | 2,152 | 2,819 | 0.250 | 752 | −0.430 | 0.839 | 7,037 | 0.923 | 9,549 |
| solar | linear QR, track A | 1,259 | 1,652 | 0.146 | 467 | 0.112 | 0.762 | 3,961 | 0.883 | 5,145 |
| solar | linear QR, track B | **1,041** | **1,387** | **0.121** | **399** | **0.241** | 0.713 | 2,823 | 0.812 | 3,475 |

- Notes on the table:
  - Mean target on the evaluated hours: wind 4,414 MWh, solar daytime 8,614 MWh (`comparison.csv`, `mean_target_mwh`).
  - The rows of the other baselines are in `comparison.csv`.
- MAE by delivery hour (`mae_by_hour.csv`):
  - Wind track B: 848 to 964 MWh in every hour.
  - Wind track A: 1,287 (hour 0) rising to 1,880 (hour 22).
  - Solar track B is below solar track A and climatology in hours 6, 7, 9 to 15, 17 and 18.
  - At hour 8 it is above both (948 against 792 and 917).
  - At hour 16 it is above track A and below climatology (1,130 against 1,068 and 1,195).

**Not verified:**

- Why the coverage of track B is below nominal in both cases. Possible reasons, none checked:
  - the short training period (track B training has no January and February);
  - in-sample quantiles;
  - the large crossing share in solar.
- Whether the gain of track B comes from the weather forecast or also from the shorter, more recent training period. The comparison run of D-25 (model without weather on the short period) was not made yet.
- The units of the series (MWh per hour assumed).

## 20. Short-period check, reliability and crossing on the validation year (2026-11-25)

No network. The test year 2026 was not read (D-38). Raw files unchanged. Script: `python -m src.models.run_linear_quantile` (now three tracks), reliability code `src/evaluation/reliability.py` (D-44). Outputs added to `reports/models/linear_quantile/`: `track_decomposition.csv`, `reliability.csv`, `crossing_by_hour.csv`, `crossing_by_level.csv`, `crossing_hour_level.csv`, `reliability.png`, `crossing_solar_linear_qr_B.png`; the other files of section 19 now also hold the rows of track A short.

### 20.1 Short-period check (D-25)

Track **A short**: the features of track A, trained on the training rows of track B (wind 6,970 rows from 2024-03-16 to 2024-12-31 09:00; solar 2,775 rows from 2024-03-16 to 2024-10-31). Same evaluation hours as all other methods (wind 8,616, solar 3,976).

**Verified (script output):**

- The rows of the four baselines and of tracks A and B are identical to section 19 (all metrics and coefficients, difference 0).
- All 19 fits of A short converged in both cases (`fit_info.csv`).
- From `track_decomposition.csv` (MWh unless noted):

| Case | Row | MAE | Pinball | Skill vs best baseline | Cover. 80 | Cover. 90 | Width 80 | Width 90 | Reliability MAD |
|---|---|---|---|---|---|---|---|---|---|
| wind | A long | 1,603 | 592.0 | 0.133 | 0.811 | 0.903 | 5,423 | 6,647 | 0.012 |
| wind | A short | 1,631 | 600.0 | 0.121 | 0.812 | 0.902 | 5,336 | 6,550 | 0.015 |
| wind | B | 915 | 338.4 | 0.504 | 0.739 | 0.859 | 2,491 | 3,215 | 0.066 |
| wind | A short − A long | +28 | +8.0 | −0.012 | +0.001 | −0.001 | −88 | −97 | +0.002 |
| wind | B − A short | −716 | −261.5 | +0.383 | −0.073 | −0.043 | −2,844 | −3,335 | +0.051 |
| solar | A long | 1,259 | 466.8 | 0.112 | 0.762 | 0.883 | 3,961 | 5,145 | 0.124 |
| solar | A short | 1,375 | 508.0 | 0.034 | 0.752 | 0.879 | 3,493 | 4,631 | 0.042 |
| solar | B | 1,041 | 399.1 | 0.241 | 0.713 | 0.812 | 2,823 | 3,475 | 0.070 |
| solar | A short − A long | +116 | +41.2 | −0.078 | −0.010 | −0.004 | −468 | −514 | −0.082 |
| solar | B − A short | −334 | −109.0 | +0.207 | −0.039 | −0.067 | −670 | −1,156 | +0.028 |

### 20.2 Reliability (D-44)

Observed share = share of evaluated hours with actual < quantile; ties (actual = quantile) are 0 in every method and level. Mean absolute deviation (MAD) over the 19 levels, from `comparison.csv`:

| Case | last value | same hour D-2 | same hour D-7 | climatology | A long | A short | B |
|---|---|---|---|---|---|---|---|
| wind | 0.016 | 0.013 | 0.011 | 0.008 | 0.012 | 0.015 | 0.066 |
| solar | 0.118 | 0.090 | 0.081 | 0.106 | 0.124 | 0.042 | 0.070 |

Observed share at selected levels (`reliability.csv`):

| Case | Method | 0.05 | 0.10 | 0.50 | 0.90 | 0.95 |
|---|---|---|---|---|---|---|
| wind | last value | 0.024 | 0.085 | 0.527 | 0.883 | 0.933 |
| wind | A long | 0.043 | 0.082 | 0.489 | 0.893 | 0.946 |
| wind | A short | 0.041 | 0.079 | 0.478 | 0.890 | 0.943 |
| wind | B | 0.041 | 0.086 | 0.416 | 0.824 | 0.900 |
| solar | climatology | 0.021 | 0.048 | 0.374 | 0.782 | 0.856 |
| solar | A long | 0.017 | 0.042 | 0.333 | 0.804 | 0.899 |
| solar | A short | 0.080 | 0.159 | 0.544 | 0.911 | 0.959 |
| solar | B | 0.146 | 0.210 | 0.557 | 0.922 | 0.958 |

- Wind B: the observed share is below the level at every level; the largest deviation is −0.106 at 0.70. The absolute deviation of the other wind methods is at most 0.035 (last value at 0.45).
- Solar: the observed share is below the level at every level for the baselines and A long, above the level at every level for A short and B.

### 20.3 Crossing before sorting

Share of evaluated hours with at least one crossing pair (`comparison.csv`, `crossing_share_before_sort`):

| Case | Baselines (all four) | A long | A short | B |
|---|---|---|---|---|
| wind | 0 | 0.008 | 0.077 | 0.093 |
| solar | 0 | 0.017 | 0.115 | 0.313 |

The baselines cannot cross: they add empirical error quantiles, which are monotone in the level, to one point forecast.

Solar B by delivery hour (`crossing_by_hour.csv`):

| Hour | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Hours evaluated | 92 | 239 | 359 | 359 | 359 | 359 | 359 | 359 | 359 | 359 | 359 | 267 | 147 |
| Crossing share | 0.750 | 0.540 | 0.370 | 0.304 | 0.337 | 0.131 | 0.343 | 0.237 | 0.223 | 0.220 | 0.368 | 0.247 | 0.476 |

- Solar B by pair of levels (`crossing_by_level.csv`), all hours: highest 0.40/0.45 (0.121) and 0.30/0.35 (0.109), then 0.50/0.55 (0.061) and 0.90/0.95 (0.045); all other pairs 0.038 or less.
- Highest cells by hour and pair (`crossing_hour_level.csv`, figure `crossing_solar_linear_qr_B.png`): hour 6, 0.25/0.30 (0.467) and 0.20/0.25 (0.457); hour 18, 0.30/0.35 (0.361); hour 6, 0.35/0.40 (0.304); hour 10, 0.30/0.35 (0.295).
- Solar A short by hour: 0.565 at hour 6, 0.481 at 7, 0.401 at 18, 0.228 at 8, 0.184 at 17, 0.064 or less in hours 9 to 16.
- Wind A short and B by hour: between 0.022 and 0.189.

**Not verified:**

- The reasons for the deviations and for the crossing. Nothing was tested to explain them.

## 21. Quantile-level conformal calibration on the validation year (2026-11-25)

No network. The test year 2026 was not read (D-38). Raw files unchanged. Code: `src/models/calibration.py` (cross-prediction folds, windows, shifts), `src/models/run_calibration.py` (`python -m src.models.run_calibration`, 295 s). Outputs: `reports/models/calibration/` (`metrics.csv`, `reliability.csv`, `monthly.csv`, `recommendation.csv`, `crossfit_info.csv`, `reliability_before_after.png`, `monthly_coverage.png`). Method: D-41, D-42.

Implementation details chosen by Claude Code (not given in D-41 or D-42; the first five **confirmed by the student on 2026-11-25**; the window choice rule was replaced on the same day, see 21.3):

- The shift of level α is the empirical α quantile of the residuals with linear interpolation (numpy default), without a finite-sample correction such as ceil((n + 1) α) / n.
- Residuals are y − q of the **sorted** uncalibrated quantiles, on the evaluated hours (solar: daytime hours of D-20) with a known target.
- Pooling ±1 hour does not wrap at midnight (hour 0 pools hours 0 and 1).
- A delivery hour with no residual in its window keeps its uncalibrated quantiles.
- Track A also has residuals on the D-26 weather gap days of 2025 (A needs no weather); these days are still not evaluated. Track B has no forecast on them.
- Window choice rule as implemented: among the cross-fit variants (window × pooling) of one model, the candidates are those whose reliability MAD is less than 0.005 above the lowest MAD; the candidate with the lowest pinball loss is recommended. The same rule is applied separately to the warm-up variants.

### 21.1 Out-of-sample forecasts

**Verified (script output, `crossfit_info.csv`):**

| Case | Track | Blocks | First block | Last block | Training rows per block model | Hours forecast by blocks | Fixed model: training rows | Fixed model: hours forecast |
|---|---|---|---|---|---|---|---|---|
| wind | A long | 48 | 2021-01 | 2024-12 | 33,970 to 34,152 | 35,050 | 35,050 | 8,774 |
| wind | B | 10 | 2024-03 | 2024-12 | 5,890 to 6,418 | 6,970 | 6,970 | 8,630 |
| solar | A long | 45 | 2021-02 | 2024-10 | 14,786 to 15,017 | 15,374 | 15,364 | 4,597 |
| solar | B | 8 | 2024-03 | 2024-10 | 2,197 to 2,515 | 2,775 | 2,775 | 4,525 |

- All 115 models converged at all 19 levels.
- Every training hour is forecast once, out of sample, by the model of its block. Wind A long, wind B and solar B: the hours forecast by the blocks equal the training rows. Solar A long: 15,374 hours forecast against 15,364 training rows; the blocks also forecast the track rows before the end of training whose target is missing (10 hours), which give no residual. The fixed model forecasts the hours from the end of training on: wind 2024-12-31 10:00 to 2025-12-31, solar 2024-11-01 to 2025-12-31.
- The uncalibrated rows below are identical to sections 19 and 20 (same model, same hours).
- One shift was recomputed by hand, independently of `shifts` (ad-hoc command, not saved in the repository): solar A long, delivery day 2025-08-15, hour 12, 30 days, own hour. Window 2025-06-01 to 2025-06-30 (origin in August, M-2 = June), 30 residuals, largest difference 0. Shift at 0.10 / 0.50 / 0.90 (normalized): 0.217 / 0.147 / 0.087. For comparison, the residual quantiles of the uncalibrated forecast in August 2025 at hour 12: 0.090 / −0.006 / −0.080.

### 21.2 Results by variant (validation 2025, MWh unless noted)

"Hours calibrated" = share of evaluated hours with at least one residual in the window (warm-up: also with a full window). Wind: 8,616 hours, solar: 3,976 hours, as in sections 19 and 20.


**wind, A long**

| Source | Window (days) | Pool (± hours) | MAE | Pinball | Cover. 80 | Width 80 | Cover. 90 | Width 90 | Reliability MAD | Hours calibrated | Min residuals |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none | – | – | 1,603 | 592.0 | 0.811 | 5,423 | 0.903 | 6,647 | 0.0125 | 0.000 | 0 |
| crossfit | 30 | 0 | 1,628 | 604.1 | 0.740 | 4,773 | 0.846 | 5,958 | 0.0192 | 1.000 | 30 |
| crossfit | 30 | 1 | 1,628 | 602.9 | 0.757 | 4,913 | 0.870 | 6,267 | 0.0140 | 1.000 | 60 |
| crossfit | 60 | 0 | 1,617 | 594.5 | 0.769 | 5,013 | 0.869 | 6,254 | 0.0101 | 1.000 | 60 |
| crossfit | 60 | 1 | 1,616 | 593.7 | 0.777 | 5,095 | 0.877 | 6,385 | 0.0077 | 1.000 | 120 |
| crossfit | 90 | 0 | 1,627 | 596.7 | 0.775 | 5,122 | 0.876 | 6,434 | 0.0094 | 1.000 | 90 |
| crossfit | 90 | 1 | 1,626 | 596.2 | 0.781 | 5,179 | 0.883 | 6,541 | 0.0085 | 1.000 | 180 |
| crossfit | 180 | 0 | 1,629 | 602.0 | 0.778 | 5,250 | 0.879 | 6,560 | 0.0054 | 1.000 | 180 |
| crossfit | 180 | 1 | 1,628 | 601.6 | 0.782 | 5,282 | 0.883 | 6,611 | 0.0044 | 1.000 | 360 |
| warmup | 30 | 0 | 1,626 | 605.2 | 0.750 | 4,889 | 0.852 | 6,115 | 0.0156 | 0.914 | 0 |
| warmup | 30 | 1 | 1,627 | 603.9 | 0.766 | 5,020 | 0.875 | 6,404 | 0.0111 | 0.914 | 0 |
| warmup | 60 | 0 | 1,616 | 595.8 | 0.783 | 5,180 | 0.884 | 6,460 | 0.0073 | 0.830 | 0 |
| warmup | 60 | 1 | 1,616 | 595.1 | 0.790 | 5,251 | 0.891 | 6,570 | 0.0068 | 0.830 | 0 |
| warmup | 90 | 0 | 1,624 | 596.3 | 0.795 | 5,324 | 0.896 | 6,640 | 0.0092 | 0.747 | 0 |
| warmup | 90 | 1 | 1,624 | 595.9 | 0.800 | 5,371 | 0.901 | 6,721 | 0.0095 | 0.747 | 0 |
| warmup | 180 | 0 | 1,618 | 598.5 | 0.806 | 5,506 | 0.901 | 6,793 | 0.0093 | 0.496 | 0 |
| warmup | 180 | 1 | 1,618 | 598.4 | 0.809 | 5,523 | 0.903 | 6,820 | 0.0097 | 0.496 | 0 |

**wind, B**

| Source | Window (days) | Pool (± hours) | MAE | Pinball | Cover. 80 | Width 80 | Cover. 90 | Width 90 | Reliability MAD | Hours calibrated | Min residuals |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none | – | – | 915 | 338.4 | 0.739 | 2,491 | 0.859 | 3,215 | 0.0659 | 0.000 | 0 |
| crossfit | 30 | 0 | 889 | 331.9 | 0.749 | 2,587 | 0.852 | 3,247 | 0.0164 | 1.000 | 24 |
| crossfit | 30 | 1 | 887 | 330.2 | 0.773 | 2,682 | 0.872 | 3,407 | 0.0106 | 1.000 | 48 |
| crossfit | 60 | 0 | 886 | 329.6 | 0.771 | 2,678 | 0.873 | 3,374 | 0.0130 | 1.000 | 54 |
| crossfit | 60 | 1 | 884 | 328.6 | 0.783 | 2,728 | 0.886 | 3,468 | 0.0104 | 1.000 | 108 |
| crossfit | 90 | 0 | 885 | 329.0 | 0.783 | 2,708 | 0.880 | 3,441 | 0.0143 | 1.000 | 84 |
| crossfit | 90 | 1 | 884 | 328.3 | 0.791 | 2,745 | 0.889 | 3,497 | 0.0135 | 1.000 | 168 |
| crossfit | 180 | 0 | 890 | 328.7 | 0.788 | 2,712 | 0.888 | 3,472 | 0.0324 | 1.000 | 174 |
| crossfit | 180 | 1 | 889 | 328.2 | 0.793 | 2,735 | 0.895 | 3,507 | 0.0323 | 1.000 | 348 |
| warmup | 30 | 0 | 887 | 330.9 | 0.747 | 2,561 | 0.851 | 3,236 | 0.0201 | 0.914 | 0 |
| warmup | 30 | 1 | 885 | 329.3 | 0.770 | 2,647 | 0.869 | 3,378 | 0.0154 | 0.914 | 0 |
| warmup | 60 | 0 | 882 | 327.8 | 0.767 | 2,636 | 0.871 | 3,354 | 0.0186 | 0.830 | 0 |
| warmup | 60 | 1 | 880 | 327.0 | 0.777 | 2,678 | 0.881 | 3,428 | 0.0167 | 0.830 | 0 |
| warmup | 90 | 0 | 882 | 327.3 | 0.776 | 2,660 | 0.879 | 3,419 | 0.0181 | 0.747 | 0 |
| warmup | 90 | 1 | 881 | 326.7 | 0.782 | 2,689 | 0.885 | 3,461 | 0.0173 | 0.747 | 0 |
| warmup | 180 | 0 | 890 | 329.0 | 0.768 | 2,617 | 0.877 | 3,394 | 0.0298 | 0.496 | 0 |
| warmup | 180 | 1 | 889 | 328.7 | 0.770 | 2,627 | 0.881 | 3,413 | 0.0298 | 0.496 | 0 |

**solar, A long**

| Source | Window (days) | Pool (± hours) | MAE | Pinball | Cover. 80 | Width 80 | Cover. 90 | Width 90 | Reliability MAD | Hours calibrated | Min residuals |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none | – | – | 1,259 | 466.8 | 0.762 | 3,961 | 0.883 | 5,145 | 0.1238 | 0.000 | 0 |
| crossfit | 30 | 0 | 1,368 | 512.1 | 0.619 | 3,210 | 0.715 | 4,016 | 0.0628 | 0.938 | 0 |
| crossfit | 30 | 1 | 1,349 | 501.4 | 0.621 | 3,292 | 0.730 | 4,172 | 0.0664 | 0.999 | 0 |
| crossfit | 60 | 0 | 1,330 | 497.5 | 0.651 | 3,380 | 0.770 | 4,240 | 0.0505 | 0.938 | 0 |
| crossfit | 60 | 1 | 1,315 | 489.1 | 0.652 | 3,405 | 0.766 | 4,330 | 0.0600 | 0.999 | 0 |
| crossfit | 90 | 0 | 1,319 | 493.3 | 0.683 | 3,501 | 0.797 | 4,347 | 0.0451 | 0.946 | 0 |
| crossfit | 90 | 1 | 1,304 | 488.0 | 0.672 | 3,514 | 0.783 | 4,422 | 0.0557 | 0.999 | 0 |
| crossfit | 180 | 0 | 1,348 | 502.3 | 0.695 | 3,726 | 0.811 | 4,641 | 0.0358 | 0.969 | 0 |
| crossfit | 180 | 1 | 1,341 | 497.5 | 0.701 | 3,763 | 0.826 | 4,717 | 0.0380 | 1.000 | 60 |
| warmup | 30 | 0 | 1,340 | 501.5 | 0.640 | 3,308 | 0.731 | 4,153 | 0.0586 | 0.802 | 0 |
| warmup | 30 | 1 | 1,319 | 491.2 | 0.644 | 3,387 | 0.745 | 4,304 | 0.0636 | 0.856 | 0 |
| warmup | 60 | 0 | 1,315 | 495.7 | 0.669 | 3,550 | 0.795 | 4,515 | 0.0426 | 0.657 | 0 |
| warmup | 60 | 1 | 1,309 | 489.3 | 0.682 | 3,622 | 0.805 | 4,630 | 0.0466 | 0.680 | 0 |
| warmup | 90 | 0 | 1,316 | 492.9 | 0.695 | 3,617 | 0.817 | 4,551 | 0.0416 | 0.657 | 0 |
| warmup | 90 | 1 | 1,307 | 489.0 | 0.695 | 3,652 | 0.816 | 4,650 | 0.0484 | 0.680 | 0 |
| warmup | 180 | 0 | 1,409 | 523.1 | 0.694 | 3,847 | 0.827 | 4,891 | 0.0485 | 0.379 | 0 |
| warmup | 180 | 1 | 1,401 | 518.9 | 0.701 | 3,873 | 0.841 | 4,950 | 0.0473 | 0.379 | 0 |

**solar, B**

| Source | Window (days) | Pool (± hours) | MAE | Pinball | Cover. 80 | Width 80 | Cover. 90 | Width 90 | Reliability MAD | Hours calibrated | Min residuals |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none | – | – | 1,041 | 399.1 | 0.713 | 2,823 | 0.812 | 3,475 | 0.0696 | 0.000 | 0 |
| crossfit | 30 | 0 | 1,128 | 435.6 | 0.558 | 2,546 | 0.664 | 3,153 | 0.0735 | 0.938 | 0 |
| crossfit | 30 | 1 | 1,140 | 434.6 | 0.573 | 2,625 | 0.698 | 3,313 | 0.0726 | 0.999 | 0 |
| crossfit | 60 | 0 | 1,169 | 445.9 | 0.601 | 2,797 | 0.709 | 3,461 | 0.0683 | 0.938 | 0 |
| crossfit | 60 | 1 | 1,190 | 450.0 | 0.592 | 2,823 | 0.725 | 3,565 | 0.0667 | 0.999 | 0 |
| crossfit | 90 | 0 | 1,192 | 454.3 | 0.620 | 2,950 | 0.751 | 3,657 | 0.0609 | 0.946 | 0 |
| crossfit | 90 | 1 | 1,212 | 460.6 | 0.610 | 2,988 | 0.759 | 3,760 | 0.0570 | 0.999 | 0 |
| crossfit | 180 | 0 | 1,207 | 454.2 | 0.702 | 3,363 | 0.817 | 4,154 | 0.0299 | 0.969 | 0 |
| crossfit | 180 | 1 | 1,209 | 456.3 | 0.707 | 3,457 | 0.832 | 4,279 | 0.0257 | 1.000 | 60 |
| warmup | 30 | 0 | 1,119 | 436.4 | 0.547 | 2,504 | 0.650 | 3,110 | 0.0942 | 0.802 | 0 |
| warmup | 30 | 1 | 1,131 | 435.4 | 0.562 | 2,576 | 0.684 | 3,249 | 0.0806 | 0.856 | 0 |
| warmup | 60 | 0 | 1,110 | 426.0 | 0.597 | 2,650 | 0.706 | 3,286 | 0.0979 | 0.657 | 0 |
| warmup | 60 | 1 | 1,113 | 422.8 | 0.604 | 2,688 | 0.736 | 3,376 | 0.0868 | 0.680 | 0 |
| warmup | 90 | 0 | 1,145 | 433.0 | 0.616 | 2,733 | 0.741 | 3,391 | 0.0873 | 0.657 | 0 |
| warmup | 90 | 1 | 1,147 | 432.2 | 0.618 | 2,762 | 0.753 | 3,459 | 0.0771 | 0.680 | 0 |
| warmup | 180 | 0 | 1,084 | 409.0 | 0.706 | 2,836 | 0.807 | 3,525 | 0.0757 | 0.379 | 0 |
| warmup | 180 | 1 | 1,080 | 407.1 | 0.708 | 2,853 | 0.816 | 3,544 | 0.0742 | 0.379 | 0 |

- Solar, cross-fit, own hour: 0.031 to 0.062 of the evaluated hours have no residual in the window and stay uncalibrated; with pooling ±1 hour 0.000 to 0.001. In every solar variant each hour has either no residual or at least 20 (`share_hours_below_20_residuals` equals the uncalibrated share).
- Wind B, cross-fit: the smallest window has 24 residuals for 30 days (the six D-26 days of 2025 have no forecast).

### 21.3 Window choice (`recommendation.csv`)

Rule since 2026-11-25 (D-41): per model and source, the variant with the lowest pinball loss (mean over hours and the 19 levels); the reliability deviation is a diagnostic. The earlier rule of this section (lowest reliability deviation, then pinball within 0.005) recommended for cross-fit: wind A long 60 d ±1 h, wind B 90 d ±1 h, solar A long 180 d ±1 h, solar B 180 d own hour.

| Case | Track | Source | Window (days) | Pool (± hours) | Pinball | Pinball uncalibrated | Change | Improves pinball | Reliability MAD | MAD uncalibrated | Cover. 80 | Cover. 90 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| wind | A long | crossfit | 60 | 1 | 593.7 | 592.0 | +1.7 | no | 0.0077 | 0.0125 | 0.777 | 0.877 |
| wind | A long | warmup | 60 | 1 | 595.1 | 592.0 | +3.0 | no | 0.0068 | 0.0125 | 0.790 | 0.891 |
| wind | B | crossfit | 180 | 1 | 328.2 | 338.4 | -10.2 | yes | 0.0323 | 0.0659 | 0.793 | 0.895 |
| wind | B | warmup | 90 | 1 | 326.7 | 338.4 | -11.8 | yes | 0.0173 | 0.0659 | 0.782 | 0.885 |
| solar | A long | crossfit | 90 | 1 | 488.0 | 466.8 | +21.2 | no | 0.0557 | 0.1238 | 0.672 | 0.783 |
| solar | A long | warmup | 90 | 1 | 489.0 | 466.8 | +22.2 | no | 0.0484 | 0.1238 | 0.695 | 0.816 |
| solar | B | crossfit | 30 | 1 | 434.6 | 399.1 | +35.5 | no | 0.0726 | 0.0696 | 0.573 | 0.698 |
| solar | B | warmup | 180 | 1 | 407.1 | 399.1 | +8.1 | no | 0.0742 | 0.0696 | 0.708 | 0.816 |

The decision simulation (section 22) uses the cross-fit rows.

### 21.4 Monthly coverage of the 80 percent interval (`monthly.csv`)

Uncalibrated, chosen cross-fit variant and warm-up with the same window and pooling (all variants in `monthly.csv`; figure `monthly_coverage.png`).

| Case | Track | Variant | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| wind | A long | none | 0.93 | 0.85 | 0.85 | 0.84 | 0.77 | 0.75 | 0.76 | 0.73 | 0.76 | 0.81 | 0.87 | 0.79 |
| wind | A long | cross-fit 60 d, ±1 h | 0.90 | 0.72 | 0.73 | 0.76 | 0.71 | 0.79 | 0.74 | 0.79 | 0.78 | 0.78 | 0.83 | 0.78 |
| wind | A long | warm-up 60 d, ±1 h | 0.93 | 0.85 | 0.74 | 0.76 | 0.71 | 0.79 | 0.74 | 0.79 | 0.78 | 0.78 | 0.83 | 0.78 |
| wind | B | none | 0.81 | 0.75 | 0.83 | 0.65 | 0.75 | 0.72 | 0.76 | 0.69 | 0.70 | 0.75 | 0.80 | 0.64 |
| wind | B | cross-fit 180 d, ±1 h | 0.84 | 0.80 | 0.87 | 0.72 | 0.79 | 0.78 | 0.80 | 0.78 | 0.81 | 0.79 | 0.85 | 0.70 |
| wind | B | warm-up 180 d, ±1 h | 0.81 | 0.75 | 0.83 | 0.65 | 0.75 | 0.72 | 0.80 | 0.78 | 0.81 | 0.79 | 0.85 | 0.70 |
| solar | A long | none | 0.84 | 0.85 | 0.57 | 0.72 | 0.73 | 0.46 | 0.81 | 0.93 | 0.83 | 0.72 | 0.96 | 0.89 |
| solar | A long | cross-fit 90 d, ±1 h | 0.85 | 0.84 | 0.45 | 0.58 | 0.58 | 0.69 | 0.80 | 0.50 | 0.54 | 0.69 | 0.81 | 0.81 |
| solar | A long | warm-up 90 d, ±1 h | 0.84 | 0.85 | 0.57 | 0.72 | 0.59 | 0.69 | 0.80 | 0.50 | 0.54 | 0.69 | 0.81 | 0.81 |
| solar | B | none | 0.56 | 0.77 | 0.69 | 0.73 | 0.83 | 0.86 | 0.84 | 0.84 | 0.79 | 0.64 | 0.54 | 0.28 |
| solar | B | cross-fit 30 d, ±1 h | 0.92 | 0.59 | 0.44 | 0.52 | 0.68 | 0.81 | 0.60 | 0.22 | 0.72 | 0.36 | 0.49 | 0.46 |
| solar | B | warm-up 30 d, ±1 h | 0.56 | 0.77 | 0.45 | 0.52 | 0.68 | 0.81 | 0.60 | 0.22 | 0.72 | 0.36 | 0.49 | 0.46 |

**Not verified:**

- The reasons for the differences between variants and months. Nothing was tested to explain them.

## 22. Decision simulation on the validation year (2026-11-25)

**Partly superseded by section 23:** the bids below were not clipped at zero; with the clipping of D-46 (b) the decision values change slightly (23.4), and the bootstrap now also uses 7-day blocks (23.5).

No network. The test year 2026 was not read: prices are read from 2024-11-01 (for the τ window of early 2025) to 2025-12-31 (D-38). Raw files unchanged. Setup: D-46 (cost, τ, arms), D-43 (bid at τ), D-45 (these are **validation results**). Code: `src/decision/costs.py`, `src/decision/simulate.py` (`python -m src.decision.simulate`, after `python -m src.models.run_calibration`, which writes the forecasts to `data/interim/calibration/`, not committed). Outputs: `reports/decision/` (`totals.csv`, `bootstrap.csv`, `monthly.csv`, `system_status.csv`, `checks.csv`, `tau_by_hour.csv`, `tau_summary.csv`, `cost_reduction.png`, `monthly_reduction.png`, `tau_distribution.png`).

Implementation details chosen by Claude Code (**to confirm**):

- Oracle τ in the hours where c_short and c_surplus are both ≤ 0: 0.5 (the same rule as for the estimated τ, D-46). In 2025 these are the 42 hours where PTF and all imbalance prices are 0, so the cost is 0 for any bid.
- EUR: daily rate = median of PTF / PTF_EUR over the hours of the day with PTF_EUR ≥ 1 (PTF_EUR has two decimals; with all hours the ratio spread up to 26 percent within a day). Cost in EUR = hourly cost / daily rate.
- Bids below zero are not clipped; their number is reported.
- Bootstrap: percentile intervals; 1000 resamples of the 359 delivery days, seed 20251125, the same resampled days for every arm of a model.

### 22.1 Checks (`checks.csv`)

**Verified (script output):**

- Identity cost = (c_short + c_surplus) · pinball_τ(y − b): largest absolute difference over all arms and models 1.1e-08 TL, in the hours where c_short + c_surplus ≠ 0. In the 42 hours with c_short + c_surplus = 0 the cost is 0 in every arm.
- Hours with zero or negative prices among the evaluated hours (no price is negative in 2025):

| Case | Hours | PTF ≤ 0 | SMF ≤ 0 | p_pos ≤ 0 | p_neg ≤ 0 | c_short ≤ 0 | c_surplus ≤ 0 |
|---|---|---|---|---|---|---|---|
| wind | 8,616 | 42 | 365 | 365 | 42 | 42 | 42 |
| solar | 3,976 | 42 | 362 | 362 | 42 | 42 | 42 |

- Estimated τ: missing in 0 hours; clipped by the rule of D-46 (a 30-day mean ≤ 0) in 0 hours; outside 0.05 to 0.95 in 0.000 of the hours, so no bid at the estimated τ was clipped.
- Oracle τ: both costs ≤ 0 in 42 hours (τ = 0.5); outside 0.05 to 0.95 (clipped to the end level for the bid) in 0.176 of the wind hours and 0.300 of the solar hours.
- EUR rate: largest relative spread of PTF / PTF_EUR within a day (hours with PTF_EUR ≥ 1): 0.0049; days without a rate: 0.

### 22.2 Totals by arm (`totals.csv`)

Cost in million TL and million EUR. Reduction = 1 − cost of the arm / cost of median_uncal. The window of the calibrated arms is the cross-fit choice of 21.3.

| Case | Track (window) | Arm | Cost (M TL) | Cost (M EUR) | TL per MWh | Share of PTF revenue | Difference vs median_uncal (M TL) | Reduction | Share of hours τ clipped | Hours bid < 0 |
|---|---|---|---|---|---|---|---|---|---|---|
| wind | A long (60 d, ±1 h) | median_uncal | 4,108.7 | 93.13 | 108.0 | 0.0419 | +0.0 | +0.0000 | 0.000 | 0 |
| wind | A long (60 d, ±1 h) | tau_uncal | 4,105.9 | 92.64 | 108.0 | 0.0419 | -2.8 | +0.0007 | 0.000 | 0 |
| wind | A long (60 d, ±1 h) | tau_cal | 4,084.1 | 92.20 | 107.4 | 0.0417 | -24.6 | +0.0060 | 0.000 | 0 |
| wind | A long (60 d, ±1 h) | oracle_cal | 1,845.9 | 41.58 | 48.5 | 0.0188 | -2,262.8 | +0.5507 | 0.176 | 2 |
| wind | A long (60 d, ±1 h) | median_cal | 4,184.4 | 94.98 | 110.0 | 0.0427 | +75.7 | -0.0184 | 0.000 | 0 |
| wind | B (180 d, ±1 h) | median_uncal | 2,826.2 | 63.81 | 74.3 | 0.0288 | +0.0 | +0.0000 | 0.000 | 10 |
| wind | B (180 d, ±1 h) | tau_uncal | 2,739.0 | 61.92 | 72.0 | 0.0280 | -87.1 | +0.0308 | 0.000 | 8 |
| wind | B (180 d, ±1 h) | tau_cal | 2,670.7 | 60.57 | 70.2 | 0.0273 | -155.4 | +0.0550 | 0.000 | 5 |
| wind | B (180 d, ±1 h) | oracle_cal | 1,049.1 | 23.64 | 27.6 | 0.0107 | -1,777.1 | +0.6288 | 0.176 | 49 |
| wind | B (180 d, ±1 h) | median_cal | 2,706.6 | 61.43 | 71.2 | 0.0276 | -119.5 | +0.0423 | 0.000 | 4 |
| solar | A long (90 d, ±1 h) | median_uncal | 2,507.6 | 58.67 | 73.2 | 0.0353 | +0.0 | +0.0000 | 0.000 | 21 |
| solar | A long (90 d, ±1 h) | tau_uncal | 2,341.4 | 53.93 | 68.4 | 0.0330 | -166.2 | +0.0663 | 0.000 | 17 |
| solar | A long (90 d, ±1 h) | tau_cal | 2,362.4 | 54.28 | 69.0 | 0.0333 | -145.2 | +0.0579 | 0.000 | 8 |
| solar | A long (90 d, ±1 h) | oracle_cal | 739.8 | 16.85 | 21.6 | 0.0104 | -1,767.8 | +0.7050 | 0.300 | 26 |
| solar | A long (90 d, ±1 h) | median_cal | 2,545.8 | 59.30 | 74.3 | 0.0359 | +38.2 | -0.0152 | 0.000 | 11 |
| solar | B (30 d, ±1 h) | median_uncal | 1,769.2 | 40.68 | 51.7 | 0.0249 | +0.0 | +0.0000 | 0.000 | 0 |
| solar | B (30 d, ±1 h) | tau_uncal | 1,789.8 | 41.03 | 52.3 | 0.0252 | +20.7 | -0.0117 | 0.000 | 0 |
| solar | B (30 d, ±1 h) | tau_cal | 1,985.7 | 45.67 | 58.0 | 0.0280 | +216.6 | -0.1224 | 0.000 | 8 |
| solar | B (30 d, ±1 h) | oracle_cal | 692.0 | 15.75 | 20.2 | 0.0098 | -1,077.2 | +0.6088 | 0.300 | 11 |
| solar | B (30 d, ±1 h) | median_cal | 2,222.1 | 51.81 | 64.9 | 0.0313 | +452.9 | -0.2560 | 0.000 | 9 |

### 22.3 Paired bootstrap over delivery days (`bootstrap.csv`)

| Case | Track | Arm | Against | Difference (M TL) | 95% interval (M TL) | Reduction | 95% interval |
|---|---|---|---|---|---|---|---|
| wind | A long | tau_uncal | median_uncal | -2.8 | -187.1 to +184.2 | +0.0007 | -0.0475 to +0.0425 |
| wind | A long | tau_cal | median_uncal | -24.6 | -189.6 to +152.1 | +0.0060 | -0.0393 to +0.0441 |
| wind | A long | oracle_cal | median_uncal | -2,262.8 | -2,715.3 to -1,848.2 | +0.5507 | +0.5020 to +0.5908 |
| wind | A long | median_cal | median_uncal | +75.7 | -31.6 to +186.3 | -0.0184 | -0.0450 to +0.0084 |
| wind | A long | tau_cal | tau_uncal | -21.8 | -125.9 to +82.3 | +0.0053 | -0.0200 to +0.0302 |
| wind | B | tau_uncal | median_uncal | -87.1 | -166.6 to -7.3 | +0.0308 | +0.0026 to +0.0568 |
| wind | B | tau_cal | median_uncal | -155.4 | -263.2 to -41.6 | +0.0550 | +0.0149 to +0.0890 |
| wind | B | oracle_cal | median_uncal | -1,777.1 | -2,037.5 to -1,499.2 | +0.6288 | +0.5926 to +0.6570 |
| wind | B | median_cal | median_uncal | -119.5 | -177.4 to -58.2 | +0.0423 | +0.0218 to +0.0610 |
| wind | B | tau_cal | tau_uncal | -68.3 | -121.5 to -11.9 | +0.0249 | +0.0046 to +0.0427 |
| solar | A long | tau_uncal | median_uncal | -166.2 | -313.8 to -29.4 | +0.0663 | +0.0120 to +0.1187 |
| solar | A long | tau_cal | median_uncal | -145.2 | -334.9 to +34.4 | +0.0579 | -0.0129 to +0.1292 |
| solar | A long | oracle_cal | median_uncal | -1,767.8 | -2,038.8 to -1,517.4 | +0.7050 | +0.6701 to +0.7363 |
| solar | A long | median_cal | median_uncal | +38.2 | -107.7 to +169.5 | -0.0152 | -0.0692 to +0.0375 |
| solar | A long | tau_cal | tau_uncal | +21.0 | -125.4 to +151.3 | -0.0090 | -0.0661 to +0.0518 |
| solar | B | tau_uncal | median_uncal | +20.7 | -80.3 to +117.0 | -0.0117 | -0.0669 to +0.0460 |
| solar | B | tau_cal | median_uncal | +216.6 | +107.8 to +322.6 | -0.1224 | -0.1829 to -0.0601 |
| solar | B | oracle_cal | median_uncal | -1,077.2 | -1,241.0 to -929.9 | +0.6088 | +0.5696 to +0.6491 |
| solar | B | median_cal | median_uncal | +452.9 | +298.7 to +606.0 | -0.2560 | -0.3425 to -0.1694 |
| solar | B | tau_cal | tau_uncal | +195.9 | +54.7 to +336.7 | -0.1094 | -0.1943 to -0.0305 |

### 22.4 Monthly reduction against median_uncal (`monthly.csv`)

| Case | Track | Arm | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| wind | A long | tau_uncal | +0.09 | +0.02 | +0.07 | -0.01 | +0.03 | -0.02 | -0.11 | -0.00 | +0.01 | -0.03 | -0.12 | +0.00 |
| wind | A long | tau_cal | +0.11 | +0.01 | +0.04 | -0.03 | +0.03 | +0.01 | -0.03 | +0.13 | -0.02 | -0.05 | -0.08 | -0.06 |
| wind | A long | oracle_cal | +0.62 | +0.35 | +0.68 | +0.59 | +0.63 | +0.52 | +0.39 | +0.65 | +0.43 | +0.53 | +0.55 | +0.50 |
| wind | B | tau_uncal | +0.07 | -0.02 | -0.01 | -0.02 | +0.03 | +0.06 | -0.10 | +0.02 | +0.14 | +0.09 | +0.11 | +0.00 |
| wind | B | tau_cal | +0.07 | -0.00 | -0.05 | -0.02 | +0.02 | +0.04 | -0.13 | +0.07 | +0.21 | +0.16 | +0.11 | +0.11 |
| wind | B | oracle_cal | +0.67 | +0.52 | +0.67 | +0.66 | +0.68 | +0.66 | +0.45 | +0.65 | +0.61 | +0.69 | +0.58 | +0.59 |
| solar | A long | tau_uncal | +0.31 | +0.29 | +0.17 | -0.01 | +0.05 | -0.02 | -0.45 | -0.24 | +0.03 | -0.01 | +0.00 | -0.07 |
| solar | A long | tau_cal | +0.35 | +0.30 | +0.13 | -0.01 | +0.06 | +0.27 | -0.01 | -0.89 | -0.98 | +0.11 | +0.03 | -0.05 |
| solar | A long | oracle_cal | +0.83 | +0.79 | +0.74 | +0.74 | +0.75 | +0.72 | +0.48 | +0.02 | +0.23 | +0.66 | +0.80 | +0.72 |
| solar | B | tau_uncal | +0.11 | -0.15 | +0.07 | -0.04 | -0.03 | -0.06 | +0.02 | +0.12 | -0.02 | +0.01 | -0.16 | -0.00 |
| solar | B | tau_cal | +0.14 | -0.30 | -0.20 | -0.15 | -0.08 | -0.25 | -0.35 | -0.72 | +0.05 | -0.11 | -0.02 | +0.05 |
| solar | B | oracle_cal | +0.81 | +0.50 | +0.62 | +0.66 | +0.68 | +0.63 | +0.22 | -0.13 | +0.67 | +0.62 | +0.67 | +0.62 |

### 22.5 Reduction against median_uncal by system status (`system_status.csv`)

| Case | Track | System status | Hours | tau_uncal | tau_cal | oracle_cal | median_cal |
|---|---|---|---|---|---|---|---|
| wind | A long | balanced | 203 | -0.1345 | -0.0988 | +0.0189 | +0.0189 |
| wind | A long | energy_deficit | 5,567 | -0.2819 | -0.2288 | +0.3152 | -0.0235 |
| wind | A long | energy_surplus | 2,846 | +0.1710 | +0.1475 | +0.6961 | -0.0157 |
| wind | B | balanced | 203 | -0.0487 | -0.0776 | +0.0031 | +0.0031 |
| wind | B | energy_deficit | 5,567 | -0.1624 | -0.2616 | +0.3756 | -0.0450 |
| wind | B | energy_surplus | 2,846 | +0.1272 | +0.2128 | +0.7587 | +0.0858 |
| solar | A long | balanced | 34 | +0.0726 | -0.0526 | -0.0658 | -0.0658 |
| solar | A long | energy_deficit | 2,402 | -0.2235 | -0.7491 | +0.3792 | -0.5720 |
| solar | A long | energy_surplus | 1,540 | +0.1801 | +0.3750 | +0.8338 | +0.2035 |
| solar | B | balanced | 34 | -0.1096 | -0.1318 | -0.2881 | -0.2881 |
| solar | B | energy_deficit | 2,402 | -0.2212 | -0.0199 | +0.6163 | +0.0554 |
| solar | B | energy_surplus | 1,540 | +0.2327 | -0.2418 | +0.6017 | -0.6190 |

### 22.6 Distribution of τ (`tau_summary.csv`, `tau_by_hour.csv`, `tau_distribution.png`)

| Case | τ | Mean | 5% | 25% | Median | 75% | 95% |
|---|---|---|---|---|---|---|---|
| wind | tau_hat | 0.567 | 0.311 | 0.484 | 0.578 | 0.667 | 0.776 |
| wind | tau_oracle | 0.500 | 0.052 | 0.202 | 0.500 | 0.884 | 0.965 |
| solar | tau_hat | 0.557 | 0.283 | 0.444 | 0.571 | 0.683 | 0.788 |
| solar | tau_oracle | 0.512 | 0.034 | 0.161 | 0.500 | 0.936 | 0.971 |

- Wind hours, mean estimated τ by delivery hour: 0.482 (hour 15) to 0.699 (hour 0); mean oracle τ: 0.452 to 0.568.

**Not verified:**

- The publication time of the imbalance prices. The τ window ending on D-2 is a cautious assumption (D-46).
- The reasons for the differences between arms, models and months. Nothing was tested to explain them.

## 23. Decision fixes and LightGBM on the validation year (2026-11-25)

The test year 2026 was not read (D-38). Raw files unchanged. One network call: `pip install lightgbm` into `.venv` (approved by the student), version 4.7.0, with its dependencies scipy and narwhals; `lightgbm` added to `requirements.txt`. Decisions: D-46 update (zero clipping of bids, 7-day blocks, track comparison), D-47 (LightGBM). Code: `src/models/lightgbm_quantile.py`, `src/models/run_lightgbm.py`, `src/models/run_calibration.py --family lightgbm`, `src/decision/simulate.py` (now both families). Outputs: `reports/models/lightgbm/`, `reports/models/calibration_lightgbm/`, `reports/decision/`. The forecasts read by the simulation are now `data/interim/calibration/<family>_<case>_<track>.parquet`; the linear calibration was rerun for the new names and its metric, reliability, monthly and recommendation files are unchanged (only `crossfit_info.csv` has new columns: family, block size, fit seconds).

Implementation details chosen by Claude Code (**to confirm**):

- 7-day blocks: consecutive evaluated days in order (the D-26 gap days are skipped, so a block can span them), non-overlapping, the last block shorter (359 days: 51 blocks of 7 and one of 2). Blocks are resampled with replacement, as many as there are blocks.
- Track comparison: reduction = 1 − cost of B / cost of A long, difference = B − A long, on the hours common to both tracks.
- LightGBM: the grid values, 50 early-stopping rounds, at most 2000 trees, the delivery hour as a numeric feature, 8 threads, seed 1 (D-47).
- LightGBM calibration with monthly blocks, as for the linear model.

### 23.1 LightGBM tuning (`tuning.csv`, `chosen_params.csv`, `summary.csv`)

Inner pinball loss on the normalized scale, mean over the inner validation hours and the 19 sorted levels.

| Case | Track | Inner validation from | Inner training rows | Inner validation rows | Learning rate | Leaves | Min rows per leaf | Inner pinball | Mean trees per level | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|
| wind | A long | 2024-10-01 | 32,856 | 2,194 | 0.05 | 15 | 20 | 0.07003 | 82.1 | 3.1 |
| wind | A long | 2024-10-01 | 32,856 | 2,194 | 0.05 | 15 | 200 | 0.07038 | 56.4 | 2.4 |
| wind | A long | 2024-10-01 | 32,856 | 2,194 | 0.05 | 63 | 20 | 0.07131 | 49.2 | 4.7 |
| wind | A long | 2024-10-01 | 32,856 | 2,194 | 0.05 | 63 | 200 | 0.07260 | 32.7 | 4.0 |
| wind | A long | 2024-10-01 | 32,856 | 2,194 | 0.1 | 15 | 20 | 0.06989 **(chosen)** | 43.8 | 2.1 |
| wind | A long | 2024-10-01 | 32,856 | 2,194 | 0.1 | 15 | 200 | 0.07010 | 28.6 | 1.8 |
| wind | A long | 2024-10-01 | 32,856 | 2,194 | 0.1 | 63 | 20 | 0.07157 | 19.2 | 3.2 |
| wind | A long | 2024-10-01 | 32,856 | 2,194 | 0.1 | 63 | 200 | 0.07205 | 20.9 | 3.5 |
| wind | B | 2024-11-01 | 5,520 | 1,450 | 0.05 | 15 | 20 | 0.04031 | 86.8 | 2.4 |
| wind | B | 2024-11-01 | 5,520 | 1,450 | 0.05 | 15 | 200 | 0.03893 | 111.5 | 2.9 |
| wind | B | 2024-11-01 | 5,520 | 1,450 | 0.05 | 63 | 20 | 0.04020 | 92.5 | 7.3 |
| wind | B | 2024-11-01 | 5,520 | 1,450 | 0.05 | 63 | 200 | 0.03885 | 122.6 | 3.7 |
| wind | B | 2024-11-01 | 5,520 | 1,450 | 0.1 | 15 | 20 | 0.04005 | 46.7 | 1.7 |
| wind | B | 2024-11-01 | 5,520 | 1,450 | 0.1 | 15 | 200 | 0.03894 | 49.6 | 2.0 |
| wind | B | 2024-11-01 | 5,520 | 1,450 | 0.1 | 63 | 20 | 0.03997 | 42.9 | 4.9 |
| wind | B | 2024-11-01 | 5,520 | 1,450 | 0.1 | 63 | 200 | 0.03865 **(chosen)** | 57.8 | 2.5 |
| solar | A long | 2024-08-01 | 14,321 | 1,043 | 0.05 | 15 | 20 | 0.01780 | 247.9 | 5.0 |
| solar | A long | 2024-08-01 | 14,321 | 1,043 | 0.05 | 15 | 200 | 0.01769 | 237.1 | 5.3 |
| solar | A long | 2024-08-01 | 14,321 | 1,043 | 0.05 | 63 | 20 | 0.01766 | 143.0 | 8.8 |
| solar | A long | 2024-08-01 | 14,321 | 1,043 | 0.05 | 63 | 200 | 0.01753 | 111.1 | 6.4 |
| solar | A long | 2024-08-01 | 14,321 | 1,043 | 0.1 | 15 | 20 | 0.01777 | 132.3 | 3.5 |
| solar | A long | 2024-08-01 | 14,321 | 1,043 | 0.1 | 15 | 200 | 0.01769 | 135.2 | 3.8 |
| solar | A long | 2024-08-01 | 14,321 | 1,043 | 0.1 | 63 | 20 | 0.01774 | 68.2 | 5.8 |
| solar | A long | 2024-08-01 | 14,321 | 1,043 | 0.1 | 63 | 200 | 0.01744 **(chosen)** | 58.8 | 4.6 |
| solar | B | 2024-09-01 | 2,104 | 671 | 0.05 | 15 | 20 | 0.02399 | 119.4 | 2.9 |
| solar | B | 2024-09-01 | 2,104 | 671 | 0.05 | 15 | 200 | 0.02570 | 82.2 | 1.5 |
| solar | B | 2024-09-01 | 2,104 | 671 | 0.05 | 63 | 20 | 0.02244 | 95.8 | 6.5 |
| solar | B | 2024-09-01 | 2,104 | 671 | 0.05 | 63 | 200 | 0.02570 | 82.2 | 1.4 |
| solar | B | 2024-09-01 | 2,104 | 671 | 0.1 | 15 | 20 | 0.02342 | 62.9 | 1.8 |
| solar | B | 2024-09-01 | 2,104 | 671 | 0.1 | 15 | 200 | 0.02538 | 42.6 | 1.0 |
| solar | B | 2024-09-01 | 2,104 | 671 | 0.1 | 63 | 20 | 0.02243 **(chosen)** | 45.9 | 4.1 |
| solar | B | 2024-09-01 | 2,104 | 671 | 0.1 | 63 | 200 | 0.02538 | 42.6 | 1.2 |

Trees per level of the chosen setting (0.05 to 0.95):

- wind, A long: 55, 48, 33, 19, 24, 32, 26, 38, 49, 116, 13, 98, 75, 19, 21, 28, 50, 59, 30
- wind, B: 51, 60, 46, 50, 120, 116, 53, 50, 158, 140, 60, 43, 33, 22, 18, 19, 21, 20, 18
- solar, A long: 66, 74, 79, 66, 65, 74, 85, 64, 41, 36, 47, 42, 50, 41, 47, 56, 50, 61, 73
- solar, B: 58, 37, 46, 50, 62, 39, 79, 53, 55, 61, 40, 39, 34, 35, 43, 35, 37, 36, 34

Run times (`summary.csv`): wind A long: tuning 24.7 s, final fit 1.0 s; wind B: tuning 27.5 s, final fit 1.6 s; solar A long: tuning 43.4 s, final fit 2.2 s; solar B: tuning 20.5 s, final fit 2.2 s; whole script 200.7 s (including the linear models and baselines).

### 23.2 Forecast comparison, validation 2025 (`reports/models/lightgbm/comparison.csv`)

Same hours for all methods (wind 8,616, solar 3,976). Skill = 1 − pinball / pinball of the best baseline.

| Case | Method | MAE | RMSE | Pinball | Skill | Cover. 80 | Width 80 | Cover. 90 | Width 90 | Reliability MAD | Crossing before sort |
|---|---|---|---|---|---|---|---|---|---|---|---|
| wind | last_value | 1,839 | 2,420 | 682.7 | +0.000 | 0.798 | 5,914 | 0.909 | 8,119 | 0.0160 | 0.000 |
| wind | same_hour_d2 | 2,332 | 2,935 | 867.0 | -0.270 | 0.804 | 7,697 | 0.904 | 10,058 | 0.0130 | 0.000 |
| wind | same_hour_d7 | 2,675 | 3,269 | 978.2 | -0.433 | 0.805 | 8,698 | 0.901 | 10,928 | 0.0113 | 0.000 |
| wind | climatology | 1,977 | 2,358 | 707.6 | -0.037 | 0.788 | 6,265 | 0.891 | 7,514 | 0.0075 | 0.000 |
| wind | linear_qr_A | 1,603 | 2,048 | 592.0 | +0.133 | 0.811 | 5,423 | 0.903 | 6,647 | 0.0125 | 0.008 |
| wind | linear_qr_A_short | 1,631 | 2,076 | 600.0 | +0.121 | 0.812 | 5,336 | 0.902 | 6,550 | 0.0145 | 0.077 |
| wind | linear_qr_B | 915 | 1,171 | 338.4 | +0.504 | 0.739 | 2,491 | 0.859 | 3,215 | 0.0659 | 0.093 |
| wind | lightgbm_A | 1,621 | 2,054 | 598.7 | +0.123 | 0.763 | 4,970 | 0.882 | 6,384 | 0.0112 | 0.880 |
| wind | lightgbm_B | 861 | 1,104 | 326.0 | +0.522 | 0.721 | 2,519 | 0.840 | 3,495 | 0.0497 | 0.999 |
| solar | last_value | 3,938 | 5,056 | 785.3 | -0.493 | 0.846 | 7,290 | 0.926 | 10,093 | 0.1183 | 0.000 |
| solar | same_hour_d2 | 2,152 | 2,819 | 751.7 | -0.430 | 0.839 | 7,037 | 0.923 | 9,549 | 0.0897 | 0.000 |
| solar | same_hour_d7 | 2,418 | 3,106 | 845.2 | -0.607 | 0.820 | 7,494 | 0.921 | 10,055 | 0.0808 | 0.000 |
| solar | climatology | 1,382 | 1,840 | 525.9 | +0.000 | 0.734 | 4,307 | 0.835 | 5,638 | 0.1057 | 0.000 |
| solar | linear_qr_A | 1,259 | 1,652 | 466.8 | +0.112 | 0.762 | 3,961 | 0.883 | 5,145 | 0.1238 | 0.017 |
| solar | linear_qr_A_short | 1,375 | 1,933 | 508.0 | +0.034 | 0.752 | 3,493 | 0.879 | 4,631 | 0.0417 | 0.115 |
| solar | linear_qr_B | 1,041 | 1,387 | 399.1 | +0.241 | 0.713 | 2,823 | 0.812 | 3,475 | 0.0696 | 0.313 |
| solar | lightgbm_A | 1,296 | 1,742 | 482.3 | +0.083 | 0.697 | 3,407 | 0.797 | 4,222 | 0.1403 | 0.992 |
| solar | lightgbm_B | 893 | 1,248 | 358.0 | +0.319 | 0.725 | 3,178 | 0.814 | 4,556 | 0.0290 | 1.000 |

### 23.3 Calibration of LightGBM (`reports/models/calibration_lightgbm/`)

Blocked cross-prediction with monthly blocks; fit seconds summed over the fixed model and the block models (LightGBM; linear in brackets, from the rerun): solar A long: 46 models, 101.0 s (93.7 s); solar B: 9 models, 13.7 s (2.6 s); wind A long: 49 models, 59.1 s (280.1 s); wind B: 11 models, 17.8 s (16.8 s). Both calibration runs ran at the same time as other scripts, so the seconds are not comparable to a run on an idle machine. Script totals: LightGBM 319.0 s, linear 527.7 s. All block models of LightGBM use the chosen setting and trees of 23.1 (no early stopping in the blocks).

Window choice by the lowest pinball loss (D-41):

| Case | Track | Source | Window (days) | Pool (± hours) | Pinball | Pinball uncalibrated | Change | Improves pinball | Reliability MAD | MAD uncalibrated | Cover. 80 | Cover. 90 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| wind | A long | crossfit | 60 | 1 | 600.4 | 598.7 | +1.8 | no | 0.0075 | 0.0112 | 0.779 | 0.881 |
| wind | A long | warmup | 90 | 1 | 599.3 | 598.7 | +0.6 | no | 0.0128 | 0.0112 | 0.790 | 0.896 |
| wind | B | crossfit | 180 | 1 | 320.1 | 326.0 | -5.9 | yes | 0.0230 | 0.0497 | 0.796 | 0.896 |
| wind | B | warmup | 180 | 1 | 320.9 | 326.0 | -5.1 | yes | 0.0247 | 0.0497 | 0.744 | 0.862 |
| solar | A long | crossfit | 60 | 1 | 480.1 | 482.3 | -2.2 | yes | 0.0378 | 0.1403 | 0.710 | 0.812 |
| solar | A long | warmup | 30 | 1 | 487.3 | 482.3 | +5.0 | no | 0.0427 | 0.1403 | 0.692 | 0.790 |
| solar | B | crossfit | 60 | 1 | 369.2 | 358.0 | +11.2 | no | 0.0451 | 0.0290 | 0.739 | 0.844 |
| solar | B | warmup | 30 | 1 | 358.9 | 358.0 | +0.9 | no | 0.0595 | 0.0290 | 0.718 | 0.815 |

Cross-fit variants (all variants, also warm-up, in `metrics.csv`):

| Case | Track | Window (days) | Pool (± hours) | Pinball | Reliability MAD | Cover. 80 | Cover. 90 |
|---|---|---|---|---|---|---|---|
| wind | A long | none | – | 598.7 | 0.0112 | 0.763 | 0.882 |
| wind | A long | 30 | 0 | 616.2 | 0.0208 | 0.740 | 0.848 |
| wind | A long | 30 | 1 | 615.2 | 0.0155 | 0.757 | 0.864 |
| wind | A long | 60 | 0 | 600.8 | 0.0103 | 0.768 | 0.870 |
| wind | A long | 60 | 1 | 600.4 | 0.0075 | 0.779 | 0.881 |
| wind | A long | 90 | 0 | 601.8 | 0.0106 | 0.781 | 0.880 |
| wind | A long | 90 | 1 | 601.5 | 0.0094 | 0.788 | 0.887 |
| wind | A long | 180 | 0 | 604.2 | 0.0064 | 0.783 | 0.883 |
| wind | A long | 180 | 1 | 603.9 | 0.0063 | 0.786 | 0.887 |
| wind | B | none | – | 326.0 | 0.0497 | 0.721 | 0.840 |
| wind | B | 30 | 0 | 327.6 | 0.0174 | 0.740 | 0.839 |
| wind | B | 30 | 1 | 326.4 | 0.0118 | 0.757 | 0.859 |
| wind | B | 60 | 0 | 322.7 | 0.0095 | 0.769 | 0.864 |
| wind | B | 60 | 1 | 322.0 | 0.0061 | 0.778 | 0.876 |
| wind | B | 90 | 0 | 321.3 | 0.0072 | 0.781 | 0.879 |
| wind | B | 90 | 1 | 320.9 | 0.0055 | 0.788 | 0.888 |
| wind | B | 180 | 0 | 320.4 | 0.0231 | 0.793 | 0.890 |
| wind | B | 180 | 1 | 320.1 | 0.0230 | 0.796 | 0.896 |
| solar | A long | none | – | 482.3 | 0.1403 | 0.697 | 0.797 |
| solar | A long | 30 | 0 | 496.6 | 0.0514 | 0.651 | 0.750 |
| solar | A long | 30 | 1 | 489.7 | 0.0428 | 0.683 | 0.783 |
| solar | A long | 60 | 0 | 487.1 | 0.0451 | 0.673 | 0.782 |
| solar | A long | 60 | 1 | 480.1 | 0.0378 | 0.710 | 0.812 |
| solar | A long | 90 | 0 | 493.5 | 0.0390 | 0.703 | 0.806 |
| solar | A long | 90 | 1 | 486.9 | 0.0345 | 0.726 | 0.834 |
| solar | A long | 180 | 0 | 497.1 | 0.0255 | 0.722 | 0.839 |
| solar | A long | 180 | 1 | 493.0 | 0.0202 | 0.740 | 0.856 |
| solar | B | none | – | 358.0 | 0.0290 | 0.725 | 0.814 |
| solar | B | 30 | 0 | 380.2 | 0.0419 | 0.682 | 0.768 |
| solar | B | 30 | 1 | 370.8 | 0.0365 | 0.719 | 0.817 |
| solar | B | 60 | 0 | 379.0 | 0.0494 | 0.702 | 0.798 |
| solar | B | 60 | 1 | 369.2 | 0.0451 | 0.739 | 0.844 |
| solar | B | 90 | 0 | 380.0 | 0.0447 | 0.728 | 0.805 |
| solar | B | 90 | 1 | 371.5 | 0.0443 | 0.759 | 0.849 |
| solar | B | 180 | 0 | 378.4 | 0.0235 | 0.752 | 0.827 |
| solar | B | 180 | 1 | 372.9 | 0.0244 | 0.788 | 0.866 |

### 23.4 Decision: totals with bids clipped at zero, and without (`reports/decision/totals.csv`)

Section 22 was computed without the clipping; its linear values equal the column 'without clipping' here. Cost in million TL.

| Family | Case | Track (window) | Arm | Cost | Cost without clipping | Reduction vs median_uncal | Reduction without clipping | Hours bid set to 0 | Cost (M EUR) | TL per MWh | Share of PTF revenue |
|---|---|---|---|---|---|---|---|---|---|---|---|
| linear QR | wind | A long (60 d, ±1 h) | median_uncal | 4,108.7 | 4,108.7 | +0.0000 | +0.0000 | 0 | 93.13 | 108.0 | 0.0419 |
| linear QR | wind | A long (60 d, ±1 h) | tau_uncal | 4,105.9 | 4,105.9 | +0.0007 | +0.0007 | 0 | 92.64 | 108.0 | 0.0419 |
| linear QR | wind | A long (60 d, ±1 h) | tau_cal | 4,084.1 | 4,084.1 | +0.0060 | +0.0060 | 0 | 92.20 | 107.4 | 0.0417 |
| linear QR | wind | A long (60 d, ±1 h) | oracle_cal | 1,845.9 | 1,845.9 | +0.5507 | +0.5507 | 2 | 41.58 | 48.5 | 0.0188 |
| linear QR | wind | A long (60 d, ±1 h) | median_cal | 4,184.4 | 4,184.4 | -0.0184 | -0.0184 | 0 | 94.98 | 110.0 | 0.0427 |
| linear QR | wind | B (180 d, ±1 h) | median_uncal | 2,825.2 | 2,826.2 | +0.0000 | +0.0000 | 10 | 63.79 | 74.3 | 0.0288 |
| linear QR | wind | B (180 d, ±1 h) | tau_uncal | 2,738.4 | 2,739.0 | +0.0307 | +0.0308 | 8 | 61.91 | 72.0 | 0.0280 |
| linear QR | wind | B (180 d, ±1 h) | tau_cal | 2,670.7 | 2,670.7 | +0.0547 | +0.0550 | 5 | 60.56 | 70.2 | 0.0273 |
| linear QR | wind | B (180 d, ±1 h) | oracle_cal | 1,048.0 | 1,049.1 | +0.6290 | +0.6288 | 49 | 23.61 | 27.6 | 0.0107 |
| linear QR | wind | B (180 d, ±1 h) | median_cal | 2,706.3 | 2,706.6 | +0.0421 | +0.0423 | 4 | 61.42 | 71.2 | 0.0276 |
| linear QR | solar | A long (90 d, ±1 h) | median_uncal | 2,506.4 | 2,507.6 | +0.0000 | +0.0000 | 21 | 58.64 | 73.2 | 0.0353 |
| linear QR | solar | A long (90 d, ±1 h) | tau_uncal | 2,339.9 | 2,341.4 | +0.0664 | +0.0663 | 17 | 53.89 | 68.3 | 0.0330 |
| linear QR | solar | A long (90 d, ±1 h) | tau_cal | 2,361.4 | 2,362.4 | +0.0578 | +0.0579 | 8 | 54.26 | 69.0 | 0.0333 |
| linear QR | solar | A long (90 d, ±1 h) | oracle_cal | 738.5 | 739.8 | +0.7054 | +0.7050 | 26 | 16.82 | 21.6 | 0.0104 |
| linear QR | solar | A long (90 d, ±1 h) | median_cal | 2,545.0 | 2,545.8 | -0.0154 | -0.0152 | 11 | 59.28 | 74.3 | 0.0359 |
| linear QR | solar | B (30 d, ±1 h) | median_uncal | 1,769.2 | 1,769.2 | +0.0000 | +0.0000 | 0 | 40.68 | 51.7 | 0.0249 |
| linear QR | solar | B (30 d, ±1 h) | tau_uncal | 1,789.8 | 1,789.8 | -0.0117 | -0.0117 | 0 | 41.03 | 52.3 | 0.0252 |
| linear QR | solar | B (30 d, ±1 h) | tau_cal | 1,984.4 | 1,985.7 | -0.1216 | -0.1224 | 8 | 45.64 | 57.9 | 0.0280 |
| linear QR | solar | B (30 d, ±1 h) | oracle_cal | 691.7 | 692.0 | +0.6090 | +0.6088 | 11 | 15.74 | 20.2 | 0.0097 |
| linear QR | solar | B (30 d, ±1 h) | median_cal | 2,221.2 | 2,222.1 | -0.2555 | -0.2560 | 9 | 51.78 | 64.9 | 0.0313 |
| LightGBM | wind | A long (60 d, ±1 h) | median_uncal | 4,149.5 | 4,149.5 | +0.0000 | +0.0000 | 0 | 93.99 | 109.1 | 0.0424 |
| LightGBM | wind | A long (60 d, ±1 h) | tau_uncal | 4,147.5 | 4,147.5 | +0.0005 | +0.0005 | 0 | 93.80 | 109.0 | 0.0423 |
| LightGBM | wind | A long (60 d, ±1 h) | tau_cal | 4,133.8 | 4,133.8 | +0.0038 | +0.0038 | 0 | 93.58 | 108.7 | 0.0422 |
| LightGBM | wind | A long (60 d, ±1 h) | oracle_cal | 1,864.0 | 1,864.0 | +0.5508 | +0.5508 | 2 | 41.98 | 49.0 | 0.0190 |
| LightGBM | wind | A long (60 d, ±1 h) | median_cal | 4,219.7 | 4,219.7 | -0.0169 | -0.0169 | 0 | 95.98 | 110.9 | 0.0431 |
| LightGBM | wind | B (180 d, ±1 h) | median_uncal | 2,703.3 | 2,703.3 | +0.0000 | +0.0000 | 0 | 60.76 | 71.1 | 0.0276 |
| LightGBM | wind | B (180 d, ±1 h) | tau_uncal | 2,593.8 | 2,593.8 | +0.0405 | +0.0405 | 0 | 58.46 | 68.2 | 0.0265 |
| LightGBM | wind | B (180 d, ±1 h) | tau_cal | 2,522.4 | 2,522.4 | +0.0669 | +0.0669 | 0 | 57.01 | 66.3 | 0.0257 |
| LightGBM | wind | B (180 d, ±1 h) | oracle_cal | 1,021.2 | 1,021.3 | +0.6222 | +0.6222 | 2 | 23.11 | 26.9 | 0.0104 |
| LightGBM | wind | B (180 d, ±1 h) | median_cal | 2,610.1 | 2,610.1 | +0.0345 | +0.0345 | 0 | 59.01 | 68.6 | 0.0266 |
| LightGBM | solar | A long (60 d, ±1 h) | median_uncal | 2,532.6 | 2,532.6 | +0.0000 | +0.0000 | 0 | 59.31 | 73.9 | 0.0357 |
| LightGBM | solar | A long (60 d, ±1 h) | tau_uncal | 2,354.8 | 2,354.8 | +0.0702 | +0.0702 | 0 | 54.44 | 68.8 | 0.0332 |
| LightGBM | solar | A long (60 d, ±1 h) | tau_cal | 2,329.8 | 2,329.8 | +0.0800 | +0.0800 | 0 | 53.62 | 68.0 | 0.0328 |
| LightGBM | solar | A long (60 d, ±1 h) | oracle_cal | 715.7 | 715.7 | +0.7174 | +0.7174 | 0 | 16.37 | 20.9 | 0.0101 |
| LightGBM | solar | A long (60 d, ±1 h) | median_cal | 2,462.1 | 2,462.1 | +0.0278 | +0.0278 | 0 | 57.37 | 71.9 | 0.0347 |
| LightGBM | solar | B (60 d, ±1 h) | median_uncal | 1,697.3 | 1,697.3 | +0.0000 | +0.0000 | 0 | 39.45 | 49.6 | 0.0239 |
| LightGBM | solar | B (60 d, ±1 h) | tau_uncal | 1,721.9 | 1,721.9 | -0.0145 | -0.0145 | 0 | 39.80 | 50.3 | 0.0243 |
| LightGBM | solar | B (60 d, ±1 h) | tau_cal | 1,769.0 | 1,769.0 | -0.0423 | -0.0423 | 0 | 40.81 | 51.7 | 0.0249 |
| LightGBM | solar | B (60 d, ±1 h) | oracle_cal | 588.3 | 588.3 | +0.6534 | +0.6534 | 0 | 13.34 | 17.2 | 0.0083 |
| LightGBM | solar | B (60 d, ±1 h) | median_cal | 1,826.5 | 1,826.5 | -0.0761 | -0.0761 | 0 | 42.43 | 53.3 | 0.0257 |

- Cost identity with clipped bids: largest absolute difference 1.1e-08 TL over all arms and models. Estimated τ outside 0.05 to 0.95: 0.000 of the hours in every model.

### 23.5 Paired bootstrap, blocks of 1 day (main) and 7 days (sensitivity) (`bootstrap.csv`)

Reduction = 1 − cost of the arm / cost of the arm it is compared against.

| Family | Case | Track | Arm | Against | Reduction | 95% interval, 1-day blocks | 95% interval, 7-day blocks | Difference (M TL) |
|---|---|---|---|---|---|---|---|---|
| linear QR | wind | A long | tau_uncal | median_uncal | +0.0007 | -0.0475 to +0.0425 | -0.0439 to +0.0489 | -2.8 |
| linear QR | wind | A long | tau_cal | median_uncal | +0.0060 | -0.0393 to +0.0441 | -0.0372 to +0.0527 | -24.6 |
| linear QR | wind | A long | oracle_cal | median_uncal | +0.5507 | +0.5020 to +0.5908 | +0.5023 to +0.5938 | -2,262.8 |
| linear QR | wind | A long | median_cal | median_uncal | -0.0184 | -0.0450 to +0.0084 | -0.0460 to +0.0123 | +75.7 |
| linear QR | wind | A long | tau_cal | tau_uncal | +0.0053 | -0.0200 to +0.0302 | -0.0194 to +0.0322 | -21.8 |
| linear QR | wind | B | tau_uncal | median_uncal | +0.0307 | +0.0024 to +0.0567 | +0.0023 to +0.0587 | -86.8 |
| linear QR | wind | B | tau_cal | median_uncal | +0.0547 | +0.0145 to +0.0889 | +0.0138 to +0.0939 | -154.5 |
| linear QR | wind | B | oracle_cal | median_uncal | +0.6290 | +0.5928 to +0.6571 | +0.5992 to +0.6574 | -1,777.2 |
| linear QR | wind | B | median_cal | median_uncal | +0.0421 | +0.0215 to +0.0609 | +0.0138 to +0.0698 | -118.9 |
| linear QR | wind | B | tau_cal | tau_uncal | +0.0247 | +0.0039 to +0.0425 | +0.0010 to +0.0476 | -67.7 |
| linear QR | solar | A long | tau_uncal | median_uncal | +0.0664 | +0.0122 to +0.1188 | -0.0189 to +0.1445 | -166.5 |
| linear QR | solar | A long | tau_cal | median_uncal | +0.0578 | -0.0131 to +0.1292 | -0.0596 to +0.1584 | -144.9 |
| linear QR | solar | A long | oracle_cal | median_uncal | +0.7054 | +0.6707 to +0.7366 | +0.6541 to +0.7459 | -1,767.9 |
| linear QR | solar | A long | median_cal | median_uncal | -0.0154 | -0.0694 to +0.0374 | -0.1010 to +0.0515 | +38.6 |
| linear QR | solar | A long | tau_cal | tau_uncal | -0.0092 | -0.0662 to +0.0517 | -0.0877 to +0.0575 | +21.5 |
| linear QR | solar | B | tau_uncal | median_uncal | -0.0117 | -0.0669 to +0.0460 | -0.0908 to +0.0706 | +20.7 |
| linear QR | solar | B | tau_cal | median_uncal | -0.1216 | -0.1823 to -0.0587 | -0.2053 to -0.0437 | +215.2 |
| linear QR | solar | B | oracle_cal | median_uncal | +0.6090 | +0.5697 to +0.6492 | +0.5502 to +0.6589 | -1,077.4 |
| linear QR | solar | B | median_cal | median_uncal | -0.2555 | -0.3423 to -0.1689 | -0.3886 to -0.1434 | +452.0 |
| linear QR | solar | B | tau_cal | tau_uncal | -0.1087 | -0.1931 to -0.0298 | -0.2287 to -0.0081 | +194.5 |
| LightGBM | wind | A long | tau_uncal | median_uncal | +0.0005 | -0.0479 to +0.0411 | -0.0476 to +0.0525 | -2.0 |
| LightGBM | wind | A long | tau_cal | median_uncal | +0.0038 | -0.0428 to +0.0429 | -0.0378 to +0.0493 | -15.7 |
| LightGBM | wind | A long | oracle_cal | median_uncal | +0.5508 | +0.5031 to +0.5902 | +0.4964 to +0.5964 | -2,285.5 |
| LightGBM | wind | A long | median_cal | median_uncal | -0.0169 | -0.0417 to +0.0094 | -0.0452 to +0.0114 | +70.2 |
| LightGBM | wind | A long | tau_cal | tau_uncal | +0.0033 | -0.0211 to +0.0271 | -0.0203 to +0.0290 | -13.7 |
| LightGBM | wind | B | tau_uncal | median_uncal | +0.0405 | +0.0096 to +0.0730 | +0.0111 to +0.0708 | -109.5 |
| LightGBM | wind | B | tau_cal | median_uncal | +0.0669 | +0.0210 to +0.1043 | +0.0221 to +0.1128 | -180.9 |
| LightGBM | wind | B | oracle_cal | median_uncal | +0.6222 | +0.5830 to +0.6531 | +0.5745 to +0.6635 | -1,682.1 |
| LightGBM | wind | B | median_cal | median_uncal | +0.0345 | +0.0132 to +0.0533 | +0.0042 to +0.0648 | -93.2 |
| LightGBM | wind | B | tau_cal | tau_uncal | +0.0275 | +0.0048 to +0.0479 | +0.0008 to +0.0537 | -71.4 |
| LightGBM | solar | A long | tau_uncal | median_uncal | +0.0702 | +0.0186 to +0.1192 | -0.0037 to +0.1351 | -177.7 |
| LightGBM | solar | A long | tau_cal | median_uncal | +0.0800 | +0.0078 to +0.1501 | -0.0351 to +0.1739 | -202.7 |
| LightGBM | solar | A long | oracle_cal | median_uncal | +0.7174 | +0.6758 to +0.7527 | +0.6488 to +0.7701 | -1,816.9 |
| LightGBM | solar | A long | median_cal | median_uncal | +0.0278 | -0.0234 to +0.0792 | -0.0497 to +0.0909 | -70.5 |
| LightGBM | solar | A long | tau_cal | tau_uncal | +0.0106 | -0.0455 to +0.0679 | -0.0763 to +0.0805 | -25.0 |
| LightGBM | solar | B | tau_uncal | median_uncal | -0.0145 | -0.0559 to +0.0254 | -0.0749 to +0.0393 | +24.6 |
| LightGBM | solar | B | tau_cal | median_uncal | -0.0423 | -0.0953 to +0.0062 | -0.1201 to +0.0277 | +71.7 |
| LightGBM | solar | B | oracle_cal | median_uncal | +0.6534 | +0.6178 to +0.6877 | +0.5902 to +0.7019 | -1,109.0 |
| LightGBM | solar | B | median_cal | median_uncal | -0.0761 | -0.1204 to -0.0300 | -0.1412 to -0.0172 | +129.2 |
| LightGBM | solar | B | tau_cal | tau_uncal | -0.0274 | -0.0677 to +0.0134 | -0.0827 to +0.0211 | +47.2 |

### 23.6 Track B against track A long in the same arm (`model_comparison.csv`)

Common hours: wind 8,616, solar 3,976. Reduction = 1 − cost of B / cost of A long.

| Family | Case | Arm | Cost A long (M TL) | Cost B (M TL) | Difference B − A (M TL) | Reduction | 95% interval, 1-day blocks | 95% interval, 7-day blocks |
|---|---|---|---|---|---|---|---|---|
| linear QR | wind | median_uncal | 4,108.7 | 2,825.2 | -1,283.5 | +0.3124 | +0.2315 to +0.3878 | +0.2195 to +0.3962 |
| linear QR | wind | tau_uncal | 4,105.9 | 2,738.4 | -1,367.5 | +0.3331 | +0.2650 to +0.4007 | +0.2447 to +0.4102 |
| linear QR | wind | tau_cal | 4,084.1 | 2,670.7 | -1,413.4 | +0.3461 | +0.2770 to +0.4143 | +0.2642 to +0.4212 |
| linear QR | wind | oracle_cal | 1,845.9 | 1,048.0 | -797.8 | +0.4322 | +0.3746 to +0.4905 | +0.3490 to +0.4992 |
| linear QR | wind | median_cal | 4,184.4 | 2,706.3 | -1,478.1 | +0.3532 | +0.2787 to +0.4243 | +0.2663 to +0.4299 |
| linear QR | solar | median_uncal | 2,506.4 | 1,769.2 | -737.2 | +0.2941 | +0.2305 to +0.3506 | +0.2061 to +0.3731 |
| linear QR | solar | tau_uncal | 2,339.9 | 1,789.8 | -550.1 | +0.2351 | +0.1612 to +0.3062 | +0.1331 to +0.3302 |
| linear QR | solar | tau_cal | 2,361.4 | 1,984.4 | -377.1 | +0.1597 | +0.0899 to +0.2249 | +0.0791 to +0.2387 |
| linear QR | solar | oracle_cal | 738.5 | 691.7 | -46.7 | +0.0633 | -0.0504 to +0.1635 | -0.0587 to +0.1857 |
| linear QR | solar | median_cal | 2,545.0 | 2,221.2 | -323.8 | +0.1272 | +0.0555 to +0.1877 | +0.0500 to +0.2039 |
| LightGBM | wind | median_uncal | 4,149.5 | 2,703.3 | -1,446.2 | +0.3485 | +0.2749 to +0.4174 | +0.2588 to +0.4342 |
| LightGBM | wind | tau_uncal | 4,147.5 | 2,593.8 | -1,553.7 | +0.3746 | +0.3134 to +0.4355 | +0.2996 to +0.4457 |
| LightGBM | wind | tau_cal | 4,133.8 | 2,522.4 | -1,611.4 | +0.3898 | +0.3233 to +0.4522 | +0.3195 to +0.4583 |
| LightGBM | wind | oracle_cal | 1,864.0 | 1,021.2 | -842.8 | +0.4521 | +0.4104 to +0.4944 | +0.4040 to +0.4974 |
| LightGBM | wind | median_cal | 4,219.7 | 2,610.1 | -1,609.6 | +0.3815 | +0.3089 to +0.4485 | +0.2912 to +0.4597 |
| LightGBM | solar | median_uncal | 2,532.6 | 1,697.3 | -835.3 | +0.3298 | +0.2575 to +0.3922 | +0.2448 to +0.4036 |
| LightGBM | solar | tau_uncal | 2,354.8 | 1,721.9 | -633.0 | +0.2688 | +0.1953 to +0.3336 | +0.1800 to +0.3505 |
| LightGBM | solar | tau_cal | 2,329.8 | 1,769.0 | -560.8 | +0.2407 | +0.1722 to +0.3017 | +0.1626 to +0.3157 |
| LightGBM | solar | oracle_cal | 715.7 | 588.3 | -127.4 | +0.1780 | +0.0975 to +0.2518 | +0.0668 to +0.2687 |
| LightGBM | solar | median_cal | 2,462.1 | 1,826.5 | -635.6 | +0.2582 | +0.1865 to +0.3184 | +0.1833 to +0.3273 |

**Not verified:**

- Why the LightGBM quantiles cross before sorting in 88 to 100 percent of the hours. Nothing was tested to explain it.
- The reasons for the differences between families, tracks, arms and months. Nothing was tested to explain them.


## 24. Crossing size, seasonal calibration for solar and sensitivity analyses (2026-11-26)

Validation year 2025 only. The test year 2026 was not read (D-38); raw files unchanged; no network call except `git push`. Code: `src/evaluation/crossing_depth.py`, `src/models/run_solar_seasonal.py`, `src/decision/sensitivity.py`; `src/models/calibration.py` (`shifts_intervals`, `seasonal_interval`; `shifts` now calls `shifts_intervals`, results unchanged: the rolling variants recomputed here differ from `metrics.csv` by at most 0.0005 MWh, which is the rounding of the CSV); parameters with unchanged defaults: `daytime_share` in `build_features.build` and `run_baselines.baseline_forecasts`, `run` in `build_features.load_inputs`, `window` in `costs.estimate_tau`. Outputs: `reports/models/crossing/`, `reports/models/calibration_solar_seasonal/`, `reports/decision/solar_seasonal/`, `reports/decision/sensitivity/`. The main results in `reports/decision/` and the forecasts in `data/interim/calibration/` are not changed.

Implementation details chosen by Claude Code (**to confirm**; the seasonal window details were confirmed by the student on 2026-11-26):

- Crossing: depth of an adjacent pair = q(lower) − q(upper) where positive; "all levels" = per hour the largest q(i) − q(j) over all pairs i < j. MWh = normalized depth × target capacity of the day. Hours: the common hours of the forecast comparison (wind 8,616, solar 3,976). The LightGBM models are refit with the setting and trees of `chosen_params.csv` (deterministic; crossing shares and sorted pinball losses equal `reports/models/lightgbm/comparison.csv`).
- Seasonal window (a): the day one calendar year before D, plus or minus 45 days (91 days, both ends included), cut at the end of the M-2 window (the cut never applies in 2025). Union (b): (a) together with the rolling window of 30, 60, 90 or 180 days ending at the M-2 cutoff, a residual counted once. Each variant with own hour (pool 0) and hours h − 1 to h + 1 (pool 1). Residuals: the same out-of-sample residuals as `run_calibration` (2021 to 2024-10 cross-predicted with monthly blocks, from 2024-11 the fixed model). Track B residuals start on 2024-03-16, so for days of early 2025 the seasonal window holds few or no residuals; hours without residuals stay uncalibrated (D-41).
- Choice for solar: the best new variant is the lowest pinball loss among (a) and (b); the recommendation is the lowest pinball loss among all calibrated variants (rolling, (a), (b)), or "uncalibrated" if none is lower than the uncalibrated model.
- Sensitivity: only one setting changes at a time; each model keeps the calibration window and pooling of the main run (`recommendation.csv` of `run_calibration`; for solar these are the rolling windows, not the result of 24.2); LightGBM keeps the setting and trees of `chosen_params.csv` (no new tuning); linear models are refit. Weather run D-1 00 UTC: track B only, gap days of that run removed (6 days in the gap list, 5 of them in 2025), evaluation hours = baseline hours with these gap days removed. Daytime threshold: the threshold changes the training rows, the calibration residuals and the evaluated hours; the capacity indicator does not depend on it. Result = tau_cal against median_uncal, paired bootstrap as in D-46.
- Check: the main settings computed by `sensitivity.py` (τ window 30 days, daytime threshold 10 percent) equal `reports/decision/bootstrap.csv`: largest absolute difference 493 TL in the total difference (rounding of the CSV to 6 significant digits), 4.0e-07 in the lower interval end (`reports/decision/sensitivity/checks.csv`).

### 24.1 Crossing size before sorting (`reports/models/crossing/`)

All levels (largest inversion per hour):

| Case | Model | Hours | Crossing share | Mean depth if crossing (norm) | Mean depth if crossing (MWh) | Mean depth all hours (MWh) | Max depth (norm) | Max depth (MWh) |
|---|---|---|---|---|---|---|---|---|
| wind | linear QR, A long | 8,616 | 0.008 | 0.0114 | 106.8 | 0.9 | 0.0278 | 267 |
| wind | linear QR, A short | 8,616 | 0.077 | 0.0063 | 58.4 | 4.5 | 0.0408 | 373 |
| wind | linear QR, B | 8,616 | 0.093 | 0.0032 | 30.3 | 2.8 | 0.0309 | 282 |
| wind | LightGBM, A long | 8,616 | 0.880 | 0.0401 | 375.3 | 330.1 | 0.2349 | 2,247 |
| wind | LightGBM, B | 8,616 | 0.999 | 0.0318 | 297.4 | 297.2 | 0.1214 | 1,167 |
| solar | linear QR, A long | 3,976 | 0.017 | 0.0024 | 34.1 | 0.6 | 0.0123 | 177 |
| solar | linear QR, A short | 3,976 | 0.115 | 0.0032 | 47.8 | 5.5 | 0.0447 | 643 |
| solar | linear QR, B | 3,976 | 0.313 | 0.0044 | 64.0 | 20.0 | 0.0497 | 715 |
| solar | LightGBM, A long | 3,976 | 0.992 | 0.0230 | 317.8 | 315.4 | 0.1621 | 1,923 |
| solar | LightGBM, B | 3,976 | 1.000 | 0.0421 | 580.5 | 580.5 | 0.1561 | 2,274 |

Three adjacent pairs with the largest mean depth over all hours per model (all pairs in `depth_by_pair.csv`):

| Case | Model | Pair | Crossing share | Mean depth if crossing (norm) | Mean depth if crossing (MWh) | Max depth (norm) | Max depth (MWh) |
|---|---|---|---|---|---|---|---|
| wind | linear QR, A long | 0.05 / 0.10 | 0.007 | 0.0126 | 118.5 | 0.0278 | 267 |
| wind | linear QR, A long | 0.20 / 0.25 | 0.003 | 0.0045 | 41.2 | 0.0081 | 75 |
| wind | linear QR, A long | 0.90 / 0.95 | 0.001 | 0.0058 | 53.4 | 0.0149 | 136 |
| wind | linear QR, A short | 0.15 / 0.20 | 0.036 | 0.0051 | 47.1 | 0.0162 | 147 |
| wind | linear QR, A short | 0.90 / 0.95 | 0.007 | 0.0160 | 146.1 | 0.0408 | 373 |
| wind | linear QR, A short | 0.60 / 0.65 | 0.012 | 0.0057 | 52.5 | 0.0203 | 188 |
| wind | linear QR, B | 0.90 / 0.95 | 0.006 | 0.0098 | 89.8 | 0.0309 | 282 |
| wind | linear QR, B | 0.05 / 0.10 | 0.012 | 0.0035 | 33.2 | 0.0178 | 170 |
| wind | linear QR, B | 0.30 / 0.35 | 0.013 | 0.0031 | 29.9 | 0.0174 | 167 |
| wind | LightGBM, A long | 0.50 / 0.55 | 0.300 | 0.0483 | 452.0 | 0.2228 | 2,036 |
| wind | LightGBM, A long | 0.55 / 0.60 | 0.340 | 0.0372 | 348.6 | 0.1519 | 1,461 |
| wind | LightGBM, A long | 0.65 / 0.70 | 0.141 | 0.0310 | 290.1 | 0.1494 | 1,366 |
| wind | LightGBM, B | 0.30 / 0.35 | 0.530 | 0.0183 | 171.1 | 0.1023 | 984 |
| wind | LightGBM, B | 0.50 / 0.55 | 0.400 | 0.0179 | 168.0 | 0.0864 | 826 |
| wind | LightGBM, B | 0.45 / 0.50 | 0.384 | 0.0151 | 141.3 | 0.0809 | 753 |
| solar | linear QR, A long | 0.10 / 0.15 | 0.005 | 0.0039 | 56.4 | 0.0076 | 110 |
| solar | linear QR, A long | 0.05 / 0.10 | 0.007 | 0.0019 | 25.2 | 0.0049 | 71 |
| solar | linear QR, A long | 0.20 / 0.25 | 0.004 | 0.0013 | 17.8 | 0.0051 | 68 |
| solar | linear QR, A short | 0.25 / 0.30 | 0.026 | 0.0024 | 34.6 | 0.0071 | 102 |
| solar | linear QR, A short | 0.05 / 0.10 | 0.007 | 0.0093 | 121.4 | 0.0290 | 344 |
| solar | linear QR, A short | 0.60 / 0.65 | 0.030 | 0.0015 | 22.0 | 0.0075 | 100 |
| solar | linear QR, B | 0.40 / 0.45 | 0.121 | 0.0040 | 59.0 | 0.0185 | 293 |
| solar | linear QR, B | 0.30 / 0.35 | 0.109 | 0.0025 | 38.4 | 0.0128 | 211 |
| solar | linear QR, B | 0.50 / 0.55 | 0.061 | 0.0034 | 48.7 | 0.0211 | 329 |
| solar | LightGBM, A long | 0.40 / 0.45 | 0.316 | 0.0146 | 196.4 | 0.1221 | 1,454 |
| solar | LightGBM, A long | 0.15 / 0.20 | 0.279 | 0.0128 | 179.2 | 0.0857 | 1,410 |
| solar | LightGBM, A long | 0.50 / 0.55 | 0.313 | 0.0111 | 156.4 | 0.1008 | 1,358 |
| solar | LightGBM, B | 0.70 / 0.75 | 0.487 | 0.0193 | 271.2 | 0.0983 | 1,222 |
| solar | LightGBM, B | 0.05 / 0.10 | 0.393 | 0.0221 | 298.0 | 0.1271 | 1,507 |
| solar | LightGBM, B | 0.35 / 0.40 | 0.401 | 0.0185 | 256.2 | 0.1118 | 1,841 |

Pinball loss (mean over hours and 19 levels) of the raw and the sorted quantiles (per level in `pinball_sort_effect.csv`):

| Case | Model | Pinball raw (MWh) | Pinball sorted (MWh) | Sorted − raw (MWh) | Sorted − raw (norm) | Levels where sorted > raw |
|---|---|---|---|---|---|---|
| wind | linear QR, A long | 592.04 | 592.03 | -0.004 | -4.29e-07 | 4 of 19 |
| wind | linear QR, A short | 600.01 | 599.99 | -0.022 | -2.34e-06 | 8 of 19 |
| wind | linear QR, B | 338.46 | 338.45 | -0.014 | -1.44e-06 | 6 of 19 |
| wind | LightGBM, A long | 600.58 | 598.67 | -1.908 | -2.04e-04 | 8 of 19 |
| wind | LightGBM, B | 329.64 | 326.03 | -3.610 | -3.86e-04 | 1 of 19 |
| solar | linear QR, A long | 466.83 | 466.82 | -0.009 | -5.95e-07 | 6 of 19 |
| solar | linear QR, A short | 508.22 | 508.02 | -0.198 | -1.34e-05 | 4 of 19 |
| solar | linear QR, B | 399.45 | 399.07 | -0.382 | -2.60e-05 | 5 of 19 |
| solar | LightGBM, A long | 485.14 | 482.32 | -2.817 | -2.03e-04 | 3 of 19 |
| solar | LightGBM, B | 368.10 | 358.02 | -10.084 | -7.25e-04 | 0 of 19 |

### 24.2 Seasonal calibration for solar (`reports/models/calibration_solar_seasonal/`, `reports/decision/solar_seasonal/`)

Monthly median of the normalized out-of-sample residuals y − q(0.5) (`residual_months.csv`, figure `residual_median_by_month.png`; 2024: cross-prediction up to October, fixed model in November and December; 2025: fixed model):

| Family | Track | Year | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| linear QR | A long | 2024 | -0.067 | +0.050 | +0.039 | +0.092 | +0.016 | +0.082 | +0.016 | -0.008 | -0.009 | +0.034 | -0.013 | -0.057 |
| linear QR | A long | 2025 | +0.058 | +0.050 | +0.092 | +0.042 | +0.069 | +0.115 | +0.038 | -0.000 | +0.004 | +0.018 | +0.001 | -0.019 |
| linear QR | B | 2024 | – | – | -0.027 | +0.024 | -0.021 | +0.027 | -0.004 | -0.021 | +0.001 | +0.037 | -0.099 | -0.156 |
| linear QR | B | 2025 | -0.072 | -0.057 | +0.013 | -0.012 | +0.020 | +0.048 | +0.003 | -0.023 | -0.014 | -0.011 | -0.068 | -0.139 |
| LightGBM | A long | 2024 | -0.042 | +0.022 | +0.036 | +0.090 | +0.019 | +0.100 | +0.004 | -0.010 | -0.006 | +0.017 | +0.009 | -0.031 |
| LightGBM | A long | 2025 | +0.073 | +0.028 | +0.121 | +0.032 | +0.068 | +0.092 | +0.041 | +0.011 | +0.019 | +0.004 | +0.021 | -0.005 |
| LightGBM | B | 2024 | – | – | -0.011 | +0.031 | -0.029 | +0.043 | -0.039 | -0.028 | -0.017 | +0.068 | -0.045 | -0.070 |
| LightGBM | B | 2025 | +0.004 | -0.004 | +0.032 | +0.014 | +0.026 | +0.010 | -0.005 | -0.005 | -0.004 | -0.007 | -0.035 | -0.044 |

Share of hours below the median forecast (0.50 if the median is unbiased):

| Family | Track | Year | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| linear QR | A long | 2024 | 0.71 | 0.39 | 0.40 | 0.24 | 0.45 | 0.12 | 0.33 | 0.61 | 0.56 | 0.28 | 0.55 | 0.74 |
| linear QR | A long | 2025 | 0.30 | 0.39 | 0.28 | 0.33 | 0.24 | 0.04 | 0.16 | 0.51 | 0.46 | 0.42 | 0.49 | 0.57 |
| linear QR | B | 2024 | – | – | 0.57 | 0.41 | 0.60 | 0.33 | 0.54 | 0.63 | 0.48 | 0.21 | 0.77 | 0.95 |
| linear QR | B | 2025 | 0.68 | 0.68 | 0.47 | 0.54 | 0.38 | 0.16 | 0.47 | 0.69 | 0.63 | 0.59 | 0.77 | 0.89 |
| LightGBM | A long | 2024 | 0.65 | 0.43 | 0.40 | 0.25 | 0.42 | 0.10 | 0.44 | 0.60 | 0.54 | 0.37 | 0.47 | 0.65 |
| LightGBM | A long | 2025 | 0.25 | 0.41 | 0.28 | 0.38 | 0.25 | 0.03 | 0.17 | 0.37 | 0.33 | 0.48 | 0.41 | 0.52 |
| LightGBM | B | 2024 | – | – | 0.53 | 0.36 | 0.67 | 0.26 | 0.77 | 0.73 | 0.57 | 0.21 | 0.69 | 0.88 |
| LightGBM | B | 2025 | 0.47 | 0.52 | 0.38 | 0.45 | 0.33 | 0.40 | 0.56 | 0.58 | 0.54 | 0.54 | 0.72 | 0.74 |

All variants, solar daytime hours of 2025 (3,976 hours), pinball loss in MWh (`metrics.csv`):

| Family | Track | Variant | Rolling window (days) | Pool (± hours) | Pinball | Reliability MAD | Cover. 80 | Cover. 90 | Share of hours calibrated | Min residuals |
|---|---|---|---|---|---|---|---|---|---|---|
| linear QR | A long | none | – | – | 466.8 | 0.1238 | 0.762 | 0.883 | 0.000 | 0 |
| linear QR | A long | rolling | 30 | 0 | 512.1 | 0.0628 | 0.619 | 0.715 | 0.938 | 0 |
| linear QR | A long | rolling | 30 | 1 | 501.4 | 0.0664 | 0.621 | 0.730 | 0.999 | 0 |
| linear QR | A long | rolling | 60 | 0 | 497.5 | 0.0505 | 0.651 | 0.770 | 0.938 | 0 |
| linear QR | A long | rolling | 60 | 1 | 489.1 | 0.0600 | 0.652 | 0.766 | 0.999 | 0 |
| linear QR | A long | rolling | 90 | 0 | 493.3 | 0.0451 | 0.683 | 0.797 | 0.946 | 0 |
| linear QR | A long | rolling | 90 | 1 | 488.0 | 0.0557 | 0.672 | 0.783 | 0.999 | 0 |
| linear QR | A long | rolling | 180 | 0 | 502.3 | 0.0358 | 0.695 | 0.811 | 0.969 | 0 |
| linear QR | A long | rolling | 180 | 1 | 497.5 | 0.0380 | 0.701 | 0.826 | 1.000 | 60 |
| linear QR | A long | seasonal | – | 0 | 415.2 | 0.0578 | 0.822 | 0.910 | 1.000 | 46 |
| linear QR | A long | seasonal | – | 1 | 417.6 | 0.0571 | 0.835 | 0.921 | 1.000 | 137 |
| linear QR | A long | union | 30 | 0 | 421.0 | 0.0416 | 0.817 | 0.903 | 1.000 | 46 |
| linear QR | A long | union | 30 | 1 | 422.6 | 0.0394 | 0.832 | 0.914 | 1.000 | 137 |
| linear QR | A long | union | 60 | 0 | 424.1 | 0.0259 | 0.814 | 0.902 | 1.000 | 46 |
| linear QR | A long | union | 60 | 1 | 425.3 | 0.0245 | 0.827 | 0.912 | 1.000 | 137 |
| linear QR | A long | union | 90 | 0 | 429.9 | 0.0164 | 0.812 | 0.896 | 1.000 | 46 |
| linear QR | A long | union | 90 | 1 | 430.9 | 0.0156 | 0.824 | 0.909 | 1.000 | 137 |
| linear QR | A long | union | 180 | 0 | 449.6 | 0.0147 | 0.794 | 0.894 | 1.000 | 46 |
| linear QR | A long | union | 180 | 1 | 449.8 | 0.0136 | 0.802 | 0.901 | 1.000 | 197 |
| linear QR | B | none | – | – | 399.1 | 0.0696 | 0.713 | 0.812 | 0.000 | 0 |
| linear QR | B | rolling | 30 | 0 | 435.6 | 0.0735 | 0.558 | 0.664 | 0.938 | 0 |
| linear QR | B | rolling | 30 | 1 | 434.6 | 0.0726 | 0.573 | 0.698 | 0.999 | 0 |
| linear QR | B | rolling | 60 | 0 | 445.9 | 0.0683 | 0.601 | 0.709 | 0.938 | 0 |
| linear QR | B | rolling | 60 | 1 | 450.0 | 0.0667 | 0.592 | 0.725 | 0.999 | 0 |
| linear QR | B | rolling | 90 | 0 | 454.3 | 0.0609 | 0.620 | 0.751 | 0.946 | 0 |
| linear QR | B | rolling | 90 | 1 | 460.6 | 0.0570 | 0.610 | 0.759 | 0.999 | 0 |
| linear QR | B | rolling | 180 | 0 | 454.2 | 0.0299 | 0.702 | 0.817 | 0.969 | 0 |
| linear QR | B | rolling | 180 | 1 | 456.3 | 0.0257 | 0.707 | 0.832 | 1.000 | 60 |
| linear QR | B | seasonal | – | 0 | 336.2 | 0.0391 | 0.835 | 0.899 | 0.932 | 0 |
| linear QR | B | seasonal | – | 1 | 337.4 | 0.0402 | 0.846 | 0.910 | 0.932 | 0 |
| linear QR | B | union | 30 | 0 | 336.7 | 0.0182 | 0.846 | 0.919 | 1.000 | 2 |
| linear QR | B | union | 30 | 1 | 338.4 | 0.0237 | 0.867 | 0.930 | 1.000 | 34 |
| linear QR | B | union | 60 | 0 | 354.4 | 0.0233 | 0.836 | 0.915 | 1.000 | 3 |
| linear QR | B | union | 60 | 1 | 358.0 | 0.0223 | 0.847 | 0.926 | 1.000 | 66 |
| linear QR | B | union | 90 | 0 | 369.6 | 0.0286 | 0.826 | 0.913 | 1.000 | 32 |
| linear QR | B | union | 90 | 1 | 373.2 | 0.0254 | 0.837 | 0.922 | 1.000 | 108 |
| linear QR | B | union | 180 | 0 | 392.5 | 0.0281 | 0.818 | 0.920 | 1.000 | 46 |
| linear QR | B | union | 180 | 1 | 395.6 | 0.0255 | 0.824 | 0.926 | 1.000 | 197 |
| LightGBM | A long | none | – | – | 482.3 | 0.1403 | 0.697 | 0.797 | 0.000 | 0 |
| LightGBM | A long | rolling | 30 | 0 | 496.6 | 0.0514 | 0.651 | 0.750 | 0.938 | 0 |
| LightGBM | A long | rolling | 30 | 1 | 489.7 | 0.0428 | 0.683 | 0.783 | 0.999 | 0 |
| LightGBM | A long | rolling | 60 | 0 | 487.1 | 0.0451 | 0.673 | 0.782 | 0.938 | 0 |
| LightGBM | A long | rolling | 60 | 1 | 480.1 | 0.0378 | 0.710 | 0.812 | 0.999 | 0 |
| LightGBM | A long | rolling | 90 | 0 | 493.5 | 0.0390 | 0.703 | 0.806 | 0.946 | 0 |
| LightGBM | A long | rolling | 90 | 1 | 486.9 | 0.0345 | 0.726 | 0.834 | 0.999 | 0 |
| LightGBM | A long | rolling | 180 | 0 | 497.1 | 0.0255 | 0.722 | 0.839 | 0.969 | 0 |
| LightGBM | A long | rolling | 180 | 1 | 493.0 | 0.0202 | 0.740 | 0.856 | 1.000 | 60 |
| LightGBM | A long | seasonal | – | 0 | 429.2 | 0.0670 | 0.805 | 0.914 | 1.000 | 46 |
| LightGBM | A long | seasonal | – | 1 | 429.9 | 0.0666 | 0.819 | 0.923 | 1.000 | 137 |
| LightGBM | A long | union | 30 | 0 | 427.8 | 0.0476 | 0.808 | 0.911 | 1.000 | 46 |
| LightGBM | A long | union | 30 | 1 | 428.5 | 0.0475 | 0.818 | 0.920 | 1.000 | 137 |
| LightGBM | A long | union | 60 | 0 | 428.7 | 0.0326 | 0.815 | 0.905 | 1.000 | 46 |
| LightGBM | A long | union | 60 | 1 | 429.5 | 0.0325 | 0.826 | 0.913 | 1.000 | 137 |
| LightGBM | A long | union | 90 | 0 | 436.2 | 0.0251 | 0.813 | 0.905 | 1.000 | 46 |
| LightGBM | A long | union | 90 | 1 | 436.6 | 0.0244 | 0.823 | 0.912 | 1.000 | 137 |
| LightGBM | A long | union | 180 | 0 | 452.0 | 0.0273 | 0.807 | 0.899 | 1.000 | 46 |
| LightGBM | A long | union | 180 | 1 | 452.2 | 0.0269 | 0.814 | 0.903 | 1.000 | 197 |
| LightGBM | B | none | – | – | 358.0 | 0.0290 | 0.725 | 0.814 | 0.000 | 0 |
| LightGBM | B | rolling | 30 | 0 | 380.2 | 0.0419 | 0.682 | 0.768 | 0.938 | 0 |
| LightGBM | B | rolling | 30 | 1 | 370.8 | 0.0365 | 0.719 | 0.817 | 0.999 | 0 |
| LightGBM | B | rolling | 60 | 0 | 379.0 | 0.0494 | 0.702 | 0.798 | 0.938 | 0 |
| LightGBM | B | rolling | 60 | 1 | 369.2 | 0.0451 | 0.739 | 0.844 | 0.999 | 0 |
| LightGBM | B | rolling | 90 | 0 | 380.0 | 0.0447 | 0.728 | 0.805 | 0.946 | 0 |
| LightGBM | B | rolling | 90 | 1 | 371.5 | 0.0443 | 0.759 | 0.849 | 0.999 | 0 |
| LightGBM | B | rolling | 180 | 0 | 378.4 | 0.0235 | 0.752 | 0.827 | 0.969 | 0 |
| LightGBM | B | rolling | 180 | 1 | 372.9 | 0.0244 | 0.788 | 0.866 | 1.000 | 60 |
| LightGBM | B | seasonal | – | 0 | 328.9 | 0.0327 | 0.829 | 0.901 | 0.932 | 0 |
| LightGBM | B | seasonal | – | 1 | 335.2 | 0.0361 | 0.843 | 0.914 | 0.932 | 0 |
| LightGBM | B | union | 30 | 0 | 338.4 | 0.0334 | 0.823 | 0.902 | 1.000 | 2 |
| LightGBM | B | union | 30 | 1 | 341.8 | 0.0365 | 0.842 | 0.920 | 1.000 | 34 |
| LightGBM | B | union | 60 | 0 | 338.5 | 0.0228 | 0.830 | 0.910 | 1.000 | 3 |
| LightGBM | B | union | 60 | 1 | 341.1 | 0.0264 | 0.847 | 0.926 | 1.000 | 66 |
| LightGBM | B | union | 90 | 0 | 342.7 | 0.0203 | 0.822 | 0.903 | 1.000 | 32 |
| LightGBM | B | union | 90 | 1 | 345.0 | 0.0238 | 0.836 | 0.917 | 1.000 | 108 |
| LightGBM | B | union | 180 | 0 | 352.8 | 0.0162 | 0.812 | 0.897 | 1.000 | 46 |
| LightGBM | B | union | 180 | 1 | 355.1 | 0.0199 | 0.824 | 0.909 | 1.000 | 197 |

Choice (`recommendation.csv`):

| Family | Track | Pinball uncalibrated | Best rolling | Pinball | Best seasonal (a) | Pinball | Best union (b) | Pinball | Best new − uncalibrated | Recommendation |
|---|---|---|---|---|---|---|---|---|---|---|
| linear QR | A long | 466.8 | 90 d, pool 1 | 488.0 | pool 0 | 415.2 | 30 d, pool 0 | 421.0 | -51.6 | seasonal 0 d, pool 0 |
| linear QR | B | 399.1 | 30 d, pool 1 | 434.6 | pool 0 | 336.2 | 30 d, pool 0 | 336.7 | -62.9 | seasonal 0 d, pool 0 |
| LightGBM | A long | 482.3 | 60 d, pool 1 | 480.1 | pool 0 | 429.2 | 30 d, pool 0 | 427.8 | -54.6 | union 30 d, pool 0 |
| LightGBM | B | 358.0 | 60 d, pool 1 | 369.2 | pool 0 | 328.9 | 30 d, pool 0 | 338.4 | -29.1 | seasonal 0 d, pool 0 |

Decision simulation for solar with the best new variant as calibrated distribution (D-46; τ window 30 days; 3,976 hours, 359 days). Cost identity: largest absolute difference 1.1e-08 TL.

| Family | Track (calibration) | Arm | Cost (M TL) | Reduction vs median_uncal | 95% interval, 1-day blocks | 95% interval, 7-day blocks | Hours bid set to 0 |
|---|---|---|---|---|---|---|---|
| linear QR | A long (seasonal, pool 0) | median_uncal | 2,506.4 | +0.0000 | – | – | 21 |
| linear QR | A long (seasonal, pool 0) | tau_uncal | 2,339.9 | +0.0664 | +0.0122 to +0.1188 | -0.0189 to +0.1445 | 17 |
| linear QR | A long (seasonal, pool 0) | tau_cal | 2,231.7 | +0.1096 | +0.0327 to +0.1839 | -0.0110 to +0.2191 | 7 |
| linear QR | A long (seasonal, pool 0) | oracle_cal | 513.5 | +0.7951 | +0.7677 to +0.8217 | +0.7552 to +0.8302 | 23 |
| linear QR | A long (seasonal, pool 0) | median_cal | 2,349.7 | +0.0625 | +0.0175 to +0.1052 | -0.0023 to +0.1261 | 7 |
| linear QR | B (seasonal, pool 0) | median_uncal | 1,769.2 | +0.0000 | – | – | 0 |
| linear QR | B (seasonal, pool 0) | tau_uncal | 1,789.8 | -0.0117 | -0.0669 to +0.0460 | -0.0908 to +0.0706 | 0 |
| linear QR | B (seasonal, pool 0) | tau_cal | 1,703.8 | +0.0369 | -0.0486 to +0.1192 | -0.0879 to +0.1602 | 0 |
| linear QR | B (seasonal, pool 0) | oracle_cal | 441.5 | +0.7504 | +0.7217 to +0.7775 | +0.7080 to +0.7848 | 0 |
| linear QR | B (seasonal, pool 0) | median_cal | 1,631.6 | +0.0777 | +0.0258 to +0.1265 | +0.0087 to +0.1537 | 0 |
| LightGBM | A long (union + 30 d, pool 0) | median_uncal | 2,532.6 | +0.0000 | – | – | 0 |
| LightGBM | A long (union + 30 d, pool 0) | tau_uncal | 2,354.8 | +0.0702 | +0.0186 to +0.1192 | -0.0037 to +0.1351 | 0 |
| LightGBM | A long (union + 30 d, pool 0) | tau_cal | 2,207.0 | +0.1286 | +0.0392 to +0.2079 | -0.0046 to +0.2450 | 0 |
| LightGBM | A long (union + 30 d, pool 0) | oracle_cal | 539.4 | +0.7870 | +0.7523 to +0.8147 | +0.7389 to +0.8266 | 0 |
| LightGBM | A long (union + 30 d, pool 0) | median_cal | 2,274.5 | +0.1019 | +0.0511 to +0.1503 | +0.0264 to +0.1662 | 0 |
| LightGBM | B (seasonal, pool 0) | median_uncal | 1,697.3 | +0.0000 | – | – | 0 |
| LightGBM | B (seasonal, pool 0) | tau_uncal | 1,721.9 | -0.0145 | -0.0559 to +0.0254 | -0.0749 to +0.0393 | 0 |
| LightGBM | B (seasonal, pool 0) | tau_cal | 1,731.4 | -0.0201 | -0.0987 to +0.0635 | -0.1521 to +0.1043 | 0 |
| LightGBM | B (seasonal, pool 0) | oracle_cal | 461.6 | +0.7280 | +0.6988 to +0.7579 | +0.6851 to +0.7626 | 1 |
| LightGBM | B (seasonal, pool 0) | median_cal | 1,657.4 | +0.0235 | -0.0196 to +0.0683 | -0.0435 to +0.0895 | 0 |

tau_cal against tau_uncal (reduction, 95% interval with 1-day blocks; 7-day blocks): linear QR A long +0.0462 (−0.0034 to +0.0952; −0.0287 to +0.1217), linear QR B +0.0481 (−0.0047 to +0.0984; −0.0209 to +0.1276), LightGBM A long +0.0628 (+0.0029 to +0.1187; −0.0269 to +0.1461), LightGBM B −0.0055 (−0.0535 to +0.0500; −0.0867 to +0.0805).

### 24.3 Sensitivity analyses (`reports/decision/sensitivity/sensitivity.csv`)

tau_cal against median_uncal. Reduction = 1 − cost of tau_cal / cost of median_uncal; difference = tau_cal − median_uncal. 95% paired bootstrap intervals over delivery days, 1000 resamples. Solar uses the rolling calibration windows of the main run (24.2 not applied here).

| Analysis | Setting | Family | Case | Track | Hours | Cost median_uncal (M TL) | Cost tau_cal (M TL) | Difference (M TL) | 95% interval (M TL), 1-day blocks | Reduction | 95% interval, 1-day blocks | 95% interval, 7-day blocks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tau_window | 7 days | LightGBM | wind | B | 8,616 | 2,703.3 | 2,819.3 | +116.0 | -40.9 to +266.2 | -0.0429 | -0.1028 to +0.0149 | -0.1015 to +0.0108 |
| tau_window | 14 days | LightGBM | wind | B | 8,616 | 2,703.3 | 2,556.3 | -147.1 | -288.1 to -3.5 | +0.0544 | +0.0014 to +0.1004 | +0.0033 to +0.1050 |
| tau_window | 30 days (main) | LightGBM | wind | B | 8,616 | 2,703.3 | 2,522.4 | -180.9 | -296.9 to -52.9 | +0.0669 | +0.0210 to +0.1043 | +0.0221 to +0.1128 |
| tau_window | 60 days | LightGBM | wind | B | 8,616 | 2,703.3 | 2,508.5 | -194.8 | -312.7 to -70.3 | +0.0721 | +0.0268 to +0.1097 | +0.0225 to +0.1195 |
| tau_window | 7 days | LightGBM | wind | A long | 8,616 | 4,149.5 | 4,553.5 | +404.0 | +167.7 to +652.8 | -0.0974 | -0.1671 to -0.0387 | -0.1636 to -0.0349 |
| tau_window | 14 days | LightGBM | wind | A long | 8,616 | 4,149.5 | 4,198.1 | +48.6 | -133.0 to +243.5 | -0.0117 | -0.0636 to +0.0299 | -0.0625 to +0.0428 |
| tau_window | 30 days (main) | LightGBM | wind | A long | 8,616 | 4,149.5 | 4,133.8 | -15.7 | -183.8 to +167.9 | +0.0038 | -0.0428 to +0.0429 | -0.0378 to +0.0493 |
| tau_window | 60 days | LightGBM | wind | A long | 8,616 | 4,149.5 | 4,085.8 | -63.7 | -209.4 to +94.5 | +0.0154 | -0.0240 to +0.0485 | -0.0246 to +0.0613 |
| tau_window | 7 days | linear QR | wind | B | 8,616 | 2,825.2 | 2,903.4 | +78.2 | -53.4 to +212.3 | -0.0277 | -0.0809 to +0.0184 | -0.0812 to +0.0247 |
| tau_window | 14 days | linear QR | wind | B | 8,616 | 2,825.2 | 2,719.6 | -105.6 | -240.0 to +26.0 | +0.0374 | -0.0097 to +0.0812 | -0.0122 to +0.0837 |
| tau_window | 30 days (main) | linear QR | wind | B | 8,616 | 2,825.2 | 2,670.7 | -154.5 | -263.2 to -40.8 | +0.0547 | +0.0145 to +0.0889 | +0.0138 to +0.0939 |
| tau_window | 60 days | linear QR | wind | B | 8,616 | 2,825.2 | 2,648.8 | -176.3 | -284.1 to -66.7 | +0.0624 | +0.0243 to +0.0968 | +0.0180 to +0.1026 |
| tau_window | 7 days | linear QR | wind | A long | 8,616 | 4,108.7 | 4,500.8 | +392.1 | +174.5 to +619.0 | -0.0954 | -0.1563 to -0.0402 | -0.1563 to -0.0304 |
| tau_window | 14 days | linear QR | wind | A long | 8,616 | 4,108.7 | 4,155.0 | +46.3 | -148.5 to +241.8 | -0.0113 | -0.0601 to +0.0344 | -0.0646 to +0.0476 |
| tau_window | 30 days (main) | linear QR | wind | A long | 8,616 | 4,108.7 | 4,084.1 | -24.6 | -189.6 to +152.1 | +0.0060 | -0.0393 to +0.0441 | -0.0372 to +0.0527 |
| tau_window | 60 days | linear QR | wind | A long | 8,616 | 4,108.7 | 4,052.1 | -56.6 | -192.8 to +93.5 | +0.0138 | -0.0239 to +0.0456 | -0.0259 to +0.0577 |
| tau_window | 7 days | LightGBM | solar | B | 3,976 | 1,697.3 | 1,905.1 | +207.8 | +51.3 to +385.4 | -0.1224 | -0.2340 to -0.0296 | -0.2811 to +0.0072 |
| tau_window | 14 days | LightGBM | solar | B | 3,976 | 1,697.3 | 1,811.0 | +113.8 | +1.2 to +238.4 | -0.0670 | -0.1431 to -0.0006 | -0.1711 to +0.0149 |
| tau_window | 30 days (main) | LightGBM | solar | B | 3,976 | 1,697.3 | 1,769.0 | +71.7 | -10.4 to +151.0 | -0.0423 | -0.0953 to +0.0062 | -0.1201 to +0.0277 |
| tau_window | 60 days | LightGBM | solar | B | 3,976 | 1,697.3 | 1,707.5 | +10.2 | -67.1 to +81.5 | -0.0060 | -0.0511 to +0.0374 | -0.0781 to +0.0581 |
| tau_window | 7 days | LightGBM | solar | A long | 3,976 | 2,532.6 | 2,517.1 | -15.5 | -271.2 to +233.3 | +0.0061 | -0.0956 to +0.1028 | -0.1681 to +0.1596 |
| tau_window | 14 days | LightGBM | solar | A long | 3,976 | 2,532.6 | 2,367.7 | -164.9 | -366.9 to +30.5 | +0.0651 | -0.0135 to +0.1380 | -0.0566 to +0.1703 |
| tau_window | 30 days (main) | LightGBM | solar | A long | 3,976 | 2,532.6 | 2,329.8 | -202.7 | -407.0 to -19.2 | +0.0800 | +0.0078 to +0.1501 | -0.0351 to +0.1739 |
| tau_window | 60 days | LightGBM | solar | A long | 3,976 | 2,532.6 | 2,228.7 | -303.9 | -524.2 to -107.0 | +0.1200 | +0.0445 to +0.1923 | +0.0027 to +0.2138 |
| tau_window | 7 days | linear QR | solar | B | 3,976 | 1,769.2 | 2,123.9 | +354.7 | +185.3 to +549.2 | -0.2005 | -0.3176 to -0.1037 | -0.3526 to -0.0727 |
| tau_window | 14 days | linear QR | solar | B | 3,976 | 1,769.2 | 2,024.6 | +255.4 | +120.6 to +395.4 | -0.1444 | -0.2235 to -0.0649 | -0.2373 to -0.0570 |
| tau_window | 30 days (main) | linear QR | solar | B | 3,976 | 1,769.2 | 1,984.4 | +215.2 | +107.1 to +321.8 | -0.1216 | -0.1823 to -0.0587 | -0.2053 to -0.0437 |
| tau_window | 60 days | linear QR | solar | B | 3,976 | 1,769.2 | 1,956.0 | +186.9 | +92.6 to +281.0 | -0.1056 | -0.1609 to -0.0501 | -0.1785 to -0.0459 |
| tau_window | 7 days | linear QR | solar | A long | 3,976 | 2,506.4 | 2,532.9 | +26.5 | -211.0 to +265.5 | -0.0106 | -0.1089 to +0.0835 | -0.1679 to +0.1196 |
| tau_window | 14 days | linear QR | solar | A long | 3,976 | 2,506.4 | 2,393.6 | -112.7 | -317.0 to +84.3 | +0.0450 | -0.0353 to +0.1197 | -0.0774 to +0.1526 |
| tau_window | 30 days (main) | linear QR | solar | A long | 3,976 | 2,506.4 | 2,361.4 | -144.9 | -334.7 to +34.5 | +0.0578 | -0.0131 to +0.1292 | -0.0596 to +0.1584 |
| tau_window | 60 days | linear QR | solar | A long | 3,976 | 2,506.4 | 2,287.8 | -218.5 | -408.7 to -45.9 | +0.0872 | +0.0184 to +0.1537 | -0.0226 to +0.1759 |
| weather_run | D-1 00 UTC | LightGBM | wind | B | 8,640 | 2,659.5 | 2,470.4 | -189.1 | -304.3 to -67.5 | +0.0711 | +0.0267 to +0.1087 | +0.0284 to +0.1113 |
| weather_run | D-1 00 UTC | linear QR | wind | B | 8,640 | 2,696.2 | 2,562.3 | -133.9 | -241.7 to -23.1 | +0.0496 | +0.0092 to +0.0858 | +0.0061 to +0.0848 |
| weather_run | D-1 00 UTC | LightGBM | solar | B | 3,988 | 1,712.6 | 1,760.2 | +47.6 | -44.7 to +136.9 | -0.0278 | -0.0824 to +0.0251 | -0.1173 to +0.0529 |
| weather_run | D-1 00 UTC | linear QR | solar | B | 3,988 | 1,740.2 | 1,951.8 | +211.6 | +100.1 to +323.9 | -0.1216 | -0.1883 to -0.0562 | -0.2097 to -0.0350 |
| daytime_share | 5% | LightGBM | solar | B | 4,122 | 1,710.5 | 1,760.4 | +49.8 | -36.5 to +132.9 | -0.0291 | -0.0807 to +0.0207 | -0.1113 to +0.0430 |
| daytime_share | 10% (main) | LightGBM | solar | B | 3,976 | 1,697.3 | 1,769.0 | +71.7 | -10.4 to +151.0 | -0.0423 | -0.0953 to +0.0062 | -0.1201 to +0.0277 |
| daytime_share | 20% | LightGBM | solar | B | 3,676 | 1,682.8 | 1,809.3 | +126.4 | +41.3 to +209.8 | -0.0751 | -0.1273 to -0.0235 | -0.1568 to -0.0009 |
| daytime_share | 5% | LightGBM | solar | A long | 4,122 | 2,547.4 | 2,323.3 | -224.1 | -428.3 to -36.1 | +0.0880 | +0.0155 to +0.1566 | -0.0239 to +0.1804 |
| daytime_share | 10% (main) | LightGBM | solar | A long | 3,976 | 2,532.6 | 2,329.8 | -202.7 | -407.0 to -19.2 | +0.0800 | +0.0078 to +0.1501 | -0.0351 to +0.1739 |
| daytime_share | 20% | LightGBM | solar | A long | 3,676 | 2,482.1 | 2,292.0 | -190.1 | -399.9 to +5.1 | +0.0766 | -0.0022 to +0.1496 | -0.0400 to +0.1754 |
| daytime_share | 5% | linear QR | solar | B | 4,122 | 1,790.7 | 2,010.7 | +220.0 | +112.8 to +328.0 | -0.1229 | -0.1841 to -0.0626 | -0.2080 to -0.0462 |
| daytime_share | 10% (main) | linear QR | solar | B | 3,976 | 1,769.2 | 1,984.4 | +215.2 | +107.1 to +321.8 | -0.1216 | -0.1823 to -0.0587 | -0.2053 to -0.0437 |
| daytime_share | 20% | linear QR | solar | B | 3,676 | 1,735.1 | 1,983.0 | +248.0 | +120.6 to +373.5 | -0.1429 | -0.2168 to -0.0687 | -0.2427 to -0.0506 |
| daytime_share | 5% | linear QR | solar | A long | 4,122 | 2,495.3 | 2,379.0 | -116.3 | -306.3 to +59.1 | +0.0466 | -0.0253 to +0.1165 | -0.0673 to +0.1456 |
| daytime_share | 10% (main) | linear QR | solar | A long | 3,976 | 2,506.4 | 2,361.4 | -144.9 | -334.7 to +34.5 | +0.0578 | -0.0131 to +0.1292 | -0.0596 to +0.1584 |
| daytime_share | 20% | linear QR | solar | A long | 3,676 | 2,502.6 | 2,343.2 | -159.4 | -359.4 to +27.8 | +0.0637 | -0.0108 to +0.1366 | -0.0611 to +0.1712 |

**Not verified:**

- Why the seasonal windows give a lower pinball loss than the rolling windows for solar. Nothing was tested to explain it beyond the monthly residual medians above.
- The cause of the crossing size of LightGBM. Nothing was tested to explain it.


## 25. Test on 2026 (2026-11-26)

Run by `docs/TEST_PLAN.md`. Order of events: the points of TEST_PLAN marked "to confirm" were confirmed by the student and committed before any 2026 data was read (commit `93472ba`); the test code `src/evaluation/run_test.py` was committed before the test (commit `5f5b74b`); the test was run once at commit `5f5b74b` (`python -m src.evaluation.run_test --period test`, 1,269.5 s, exit code 0). After the test only the axis range of the figure `monthly_coverage.png` was changed (values below 0.4 were cut off); the tables were rebuilt from the saved CSV files with `--combine`, and no result changed. Raw files unchanged; no network call except `git push`.

The same code was run on the validation year 2025 before the test (`--period validation`, reads no 2026 data). It reproduces the 2025 results exactly (`reports/test/validation_reproduction.csv`): 40 decision totals (wind from `reports/decision/totals.csv`, solar with the seasonal windows from `reports/decision/solar_seasonal/totals.csv`) and 16 pinball losses (`reports/models/lightgbm/comparison.csv`), largest absolute difference 0. The 2025 columns below come from this run; for solar they use the seasonal windows of D-48.

Outputs: `reports/test/test_2026/` and `reports/test/validation_2025/` (one set of tables per period), `reports/test/` (side-by-side tables and figures: `pinball_by_method.png`, `reliability_before_after.png`, `monthly_coverage.png`, `cost_reduction.png`, `monthly_reduction.png`, `model_comparison.png`, `tau_by_hour.png`).

Retraining (`fit_info.csv`): wind fixed models trained up to 2025-12-31 09:00 (A long 43,810 rows from 2021-01-01, B 15,586 rows from 2024-03-16); solar up to 2025-10-31 (A long 19,412 rows, B 6,751 rows). Cross-prediction blocks: wind A long 60 + fixed model, wind B 22 + fixed, solar A long 57 + fixed, solar B 20 + fixed. Every calibrated hour of 2026 has residuals in its window (share 1.0; at least 120 residuals for wind A long, 348 for wind B, 46 for solar A long, 40 for solar B).

**Found and not fixed (waiting for the student, TEST_PLAN section 4 step 5):** in the retraining of the linear QR wind B, 12 of the 22 cross-prediction block models (blocks 2024-03, 04, 06, 07, 08, 2025-02, 03, 05, 06, 07, 09, 12) have at least one quantile level where the interior-point solver stopped at its iteration limit of 100 without reaching its tolerance. A diagnostic refit of three of these blocks (training data up to 2025 only) gave: 2024-03 level 0.30, relative gap 1.6e-02; 2025-12 levels 0.10 and 0.95, relative gaps 3.3e-02 and 5.4e-02; 2024-05 converged in the diagnostic. The fixed model that forecasts 2026 converged at every level. These block models give the calibration residuals of linear QR wind B in 2026 (secondary hypothesis 4). In all 2025 runs every model converged.

**Correction (2026-11-26, DATA_NOTES 26):** the three gap values in the paragraph above are absolute duality gaps, not relative gaps; in the same order (2024-03 level 0.30; 2025-12 levels 0.10 and 0.95) the relative gaps are 2.9e-06, 5.1e-06 and 1.0e-04. Deviation 1 and the full solver status are in section 26.1.

### 25.1 Evaluated days and hours (`run_info.csv`)

| Period | Wind days / hours | Solar days / hours | Gap days in period | Seconds |
|---|---|---|---|---|
| 2025 (validation) | 359 / 8,616 | 359 / 3,976 | 6 | 796.1 |
| 2026 (test) | 272 / 6,528 | 242 / 2,815 | 1 | 1269.5 |

### 25.2 Primary and secondary comparisons with the reading rule (`comparisons.csv`)

Reduction = 1 − cost of the first / cost of the second (`tau_cal_vs_median_uncal`, `tau_cal_vs_tau_uncal`), or 1 − cost of B / cost of A long in arm `tau_cal` (`B_vs_A`). Reading rule (TEST_PLAN 2.1): "supported" if the lower end of the 95 percent interval is above 0, "contradicted" if the upper end is below 0, otherwise "no clear difference"; "fragile" if 1-day and 7-day blocks give different categories. Paired bootstrap over delivery days, 1000 resamples, seed 20251125.

| Role | Family | Case | Track | Comparison | 2025 reduction | 2025 interval 1 d | 2025 interval 7 d | 2025 reading | 2026 reduction | 2026 difference (M TL) | 2026 interval 1 d | 2026 interval 7 d | 2026 reading 1 d / 7 d | 2026 fragile |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| primary | LightGBM | wind | B | tau_cal_vs_median_uncal | +0.0669 | +0.0210 to +0.1043 | +0.0221 to +0.1128 | supported | +0.0753 | -309.7 | +0.0189 to +0.1302 | +0.0131 to +0.1455 | supported / supported | no |
| secondary_1_calibration | LightGBM | wind | B | tau_cal_vs_tau_uncal | +0.0275 | +0.0048 to +0.0479 | +0.0008 to +0.0537 | supported | -0.0087 | +32.9 | -0.0547 to +0.0341 | -0.0633 to +0.0497 | no clear difference / no clear difference | no |
| secondary_2_weather | LightGBM | wind | B vs A long | B_vs_A | +0.3898 | +0.3233 to +0.4522 | +0.3195 to +0.4583 | supported | +0.3766 | -2,298.4 | +0.2955 to +0.4443 | +0.2847 to +0.4583 | supported / supported | no |
| secondary_3_solar | LightGBM | solar | B vs A long | B_vs_A | +0.2155 | +0.1429 to +0.2781 | +0.1398 to +0.2916 | supported | +0.1942 | -596.3 | +0.1181 to +0.2592 | +0.1141 to +0.2675 | supported / supported | no |
| secondary_3_solar | LightGBM | solar | B | tau_cal_vs_median_uncal | -0.0201 | -0.0987 to +0.0635 | -0.1521 to +0.1043 | no clear difference | +0.0594 | -156.3 | -0.0014 to +0.1167 | -0.0451 to +0.1434 | no clear difference / no clear difference | no |
| secondary_3_solar | LightGBM | solar | B | tau_cal_vs_tau_uncal | -0.0055 | -0.0535 to +0.0500 | -0.0867 to +0.0805 | no clear difference | -0.1099 | +245.0 | -0.1380 to -0.0814 | -0.1412 to -0.0746 | contradicted / contradicted | no |
| secondary_3_solar | LightGBM | solar | A long | tau_cal_vs_median_uncal | +0.1286 | +0.0392 to +0.2079 | -0.0046 to +0.2450 | supported (fragile) | -0.0225 | +67.4 | -0.0842 to +0.0369 | -0.1016 to +0.0582 | no clear difference / no clear difference | no |
| secondary_3_solar | LightGBM | solar | A long | tau_cal_vs_tau_uncal | +0.0628 | +0.0029 to +0.1187 | -0.0269 to +0.1461 | supported (fragile) | -0.1110 | +306.7 | -0.1580 to -0.0604 | -0.1685 to -0.0459 | contradicted / contradicted | no |
| secondary_4_linear | linear QR | wind | B vs A long | B_vs_A | +0.3461 | +0.2770 to +0.4143 | +0.2642 to +0.4212 | supported | +0.3566 | -2,214.6 | +0.2759 to +0.4224 | +0.2751 to +0.4318 | supported / supported | no |
| secondary_4_linear | linear QR | wind | B | tau_cal_vs_median_uncal | +0.0547 | +0.0145 to +0.0889 | +0.0138 to +0.0939 | supported | +0.0564 | -238.7 | -0.0031 to +0.1119 | -0.0117 to +0.1319 | no clear difference / no clear difference | no |
| secondary_4_linear | linear QR | wind | B | tau_cal_vs_tau_uncal | +0.0247 | +0.0039 to +0.0425 | +0.0010 to +0.0476 | supported | -0.0335 | +129.4 | -0.0689 to +0.0002 | -0.0781 to +0.0143 | no clear difference / no clear difference | no |
| secondary_4_linear | linear QR | wind | A long | tau_cal_vs_median_uncal | +0.0060 | -0.0393 to +0.0441 | -0.0372 to +0.0527 | no clear difference | -0.0024 | +14.6 | -0.0562 to +0.0438 | -0.0548 to +0.0446 | no clear difference / no clear difference | no |
| secondary_4_linear | linear QR | wind | A long | tau_cal_vs_tau_uncal | +0.0053 | -0.0200 to +0.0302 | -0.0194 to +0.0322 | no clear difference | -0.0032 | +19.5 | -0.0347 to +0.0257 | -0.0383 to +0.0277 | no clear difference / no clear difference | no |
| secondary_4_linear | linear QR | solar | B vs A long | B_vs_A | +0.2365 | +0.1775 to +0.2942 | +0.1603 to +0.3133 | supported | +0.3091 | -1,003.6 | +0.2466 to +0.3692 | +0.2469 to +0.3641 | supported / supported | no |
| secondary_4_linear | linear QR | solar | B | tau_cal_vs_median_uncal | +0.0369 | -0.0486 to +0.1192 | -0.0879 to +0.1602 | no clear difference | +0.0186 | -42.6 | -0.0408 to +0.0747 | -0.0721 to +0.0944 | no clear difference / no clear difference | no |
| secondary_4_linear | linear QR | solar | B | tau_cal_vs_tau_uncal | +0.0481 | -0.0047 to +0.0984 | -0.0209 to +0.1276 | no clear difference | -0.1038 | +211.0 | -0.1375 to -0.0704 | -0.1403 to -0.0621 | contradicted / contradicted | no |
| secondary_4_linear | linear QR | solar | A long | tau_cal_vs_median_uncal | +0.1096 | +0.0327 to +0.1839 | -0.0110 to +0.2191 | supported (fragile) | -0.0581 | +178.3 | -0.1181 to +0.0025 | -0.1245 to +0.0119 | no clear difference / no clear difference | no |
| secondary_4_linear | linear QR | solar | A long | tau_cal_vs_tau_uncal | +0.0462 | -0.0034 to +0.0952 | -0.0287 to +0.1217 | no clear difference | -0.1230 | +355.7 | -0.1939 to -0.0503 | -0.2051 to -0.0293 | contradicted / contradicted | no |
| additional | LightGBM | wind | A long | tau_cal_vs_median_uncal | +0.0038 | -0.0428 to +0.0429 | -0.0378 to +0.0493 | no clear difference | +0.0215 | -134.3 | -0.0311 to +0.0686 | -0.0203 to +0.0658 | no clear difference / no clear difference | no |
| additional | LightGBM | wind | A long | tau_cal_vs_tau_uncal | +0.0033 | -0.0211 to +0.0271 | -0.0203 to +0.0290 | no clear difference | -0.0054 | +33.1 | -0.0321 to +0.0196 | -0.0334 to +0.0199 | no clear difference / no clear difference | no |

### 25.3 Forecast quality (`forecast_quality.csv`)

MWh. `_uncal`: sorted quantiles of the model; `_cal`: calibrated with the frozen window. Crossing before sorting is not defined for the calibrated quantiles (–).

| Case | Method | MAE 2025 | MAE 2026 | Pinball 2025 | Pinball 2026 | Cover. 80 2025 | Cover. 80 2026 | Cover. 90 2025 | Cover. 90 2026 | Width 80 2026 | Reliability MAD 2025 | Reliability MAD 2026 | Crossing before sort 2026 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| solar | climatology | 1,358 | 1,739 | 525.9 | 659.6 | 0.734 | 0.776 | 0.835 | 0.867 | 5,037 | 0.1057 | 0.0669 | 0.000 |
| solar | last_value | 2,065 | 2,883 | 785.3 | 1078.4 | 0.846 | 0.768 | 0.926 | 0.911 | 8,409 | 0.1183 | 0.1638 | 0.000 |
| solar | lightgbm_A_cal | 1,127 | 1,785 | 427.8 | 663.9 | 0.808 | 0.720 | 0.911 | 0.840 | 5,002 | 0.0476 | 0.1009 | – |
| solar | lightgbm_A_uncal | 1,296 | 1,530 | 482.3 | 579.2 | 0.697 | 0.707 | 0.797 | 0.819 | 4,291 | 0.1403 | 0.0225 | 0.988 |
| solar | lightgbm_B_cal | 863 | 1,616 | 328.9 | 609.7 | 0.829 | 0.664 | 0.901 | 0.779 | 3,735 | 0.0327 | 0.1749 | – |
| solar | lightgbm_B_uncal | 893 | 1,426 | 358.0 | 543.2 | 0.725 | 0.707 | 0.814 | 0.790 | 4,207 | 0.0290 | 0.1623 | 1.000 |
| solar | linear_A_cal | 1,134 | 1,849 | 415.2 | 691.6 | 0.822 | 0.702 | 0.910 | 0.798 | 4,403 | 0.0578 | 0.1098 | – |
| solar | linear_A_uncal | 1,259 | 1,607 | 466.8 | 596.8 | 0.762 | 0.787 | 0.883 | 0.892 | 4,905 | 0.1238 | 0.0274 | 0.026 |
| solar | linear_B_cal | 895 | 1,385 | 336.2 | 526.1 | 0.835 | 0.710 | 0.899 | 0.811 | 3,557 | 0.0391 | 0.1097 | – |
| solar | linear_B_uncal | 1,041 | 1,217 | 399.1 | 475.0 | 0.713 | 0.768 | 0.812 | 0.862 | 3,821 | 0.0696 | 0.1211 | 0.091 |
| solar | same_hour_d2 | 1,965 | 2,715 | 751.7 | 1022.6 | 0.839 | 0.759 | 0.923 | 0.878 | 8,039 | 0.0897 | 0.1141 | 0.000 |
| solar | same_hour_d7 | 2,230 | 2,776 | 845.2 | 1045.7 | 0.820 | 0.785 | 0.921 | 0.899 | 8,681 | 0.0808 | 0.1202 | 0.000 |
| wind | climatology | 1,966 | 2,146 | 707.6 | 774.7 | 0.788 | 0.831 | 0.891 | 0.926 | 7,264 | 0.0075 | 0.0121 | 0.000 |
| wind | last_value | 1,814 | 2,146 | 682.7 | 814.1 | 0.798 | 0.784 | 0.909 | 0.885 | 6,817 | 0.0160 | 0.0291 | 0.000 |
| wind | lightgbm_A_cal | 1,635 | 1,893 | 600.4 | 691.0 | 0.779 | 0.779 | 0.881 | 0.874 | 5,864 | 0.0075 | 0.0139 | – |
| wind | lightgbm_A_uncal | 1,621 | 1,899 | 598.7 | 690.9 | 0.763 | 0.754 | 0.882 | 0.866 | 5,587 | 0.0112 | 0.0179 | 0.891 |
| wind | lightgbm_B_cal | 839 | 1,041 | 320.1 | 391.8 | 0.796 | 0.786 | 0.896 | 0.888 | 3,462 | 0.0230 | 0.0369 | – |
| wind | lightgbm_B_uncal | 861 | 1,060 | 326.0 | 409.2 | 0.721 | 0.648 | 0.840 | 0.775 | 2,885 | 0.0497 | 0.0820 | 0.998 |
| wind | linear_A_cal | 1,616 | 1,893 | 593.7 | 701.0 | 0.777 | 0.771 | 0.877 | 0.868 | 5,948 | 0.0077 | 0.0110 | – |
| wind | linear_A_uncal | 1,603 | 1,900 | 592.0 | 696.4 | 0.811 | 0.782 | 0.903 | 0.878 | 6,027 | 0.0125 | 0.0290 | 0.001 |
| wind | linear_B_cal | 889 | 1,101 | 328.2 | 404.7 | 0.793 | 0.783 | 0.895 | 0.884 | 3,353 | 0.0323 | 0.0395 | – |
| wind | linear_B_uncal | 915 | 1,097 | 338.4 | 406.4 | 0.739 | 0.728 | 0.859 | 0.835 | 3,018 | 0.0659 | 0.0692 | 0.030 |
| wind | same_hour_d2 | 2,331 | 2,604 | 867.0 | 969.6 | 0.804 | 0.812 | 0.904 | 0.913 | 8,873 | 0.0130 | 0.0037 | 0.000 |
| wind | same_hour_d7 | 2,675 | 2,794 | 978.2 | 1049.2 | 0.805 | 0.817 | 0.901 | 0.915 | 10,002 | 0.0113 | 0.0167 | 0.000 |

Reliability per level: `reliability.csv`; monthly coverage: `monthly_coverage.csv`.

### 25.4 Decision totals by arm (`decision_totals.csv`)

| Family | Case | Track | Arm | Cost 2025 (M TL) | Reduction 2025 | Cost 2026 (M TL) | Cost 2026 (M EUR) | TL per MWh 2026 | Share of PTF revenue 2026 | Reduction 2026 | Hours bid set to 0, 2026 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| LightGBM | solar | A long | median_cal | 2,274.5 | +0.1019 | 3,587.9 | 68.74 | 131.3 | 0.1068 | -0.1948 | 0 |
| LightGBM | solar | A long | median_uncal | 2,532.6 | +0.0000 | 3,002.9 | 57.58 | 109.9 | 0.0894 | +0.0000 | 0 |
| LightGBM | solar | A long | oracle_cal | 539.4 | +0.7870 | 834.5 | 15.92 | 30.5 | 0.0248 | +0.7221 | 0 |
| LightGBM | solar | A long | tau_cal | 2,207.0 | +0.1286 | 3,070.3 | 58.96 | 112.4 | 0.0914 | -0.0225 | 0 |
| LightGBM | solar | A long | tau_uncal | 2,354.8 | +0.0702 | 2,763.6 | 53.06 | 101.1 | 0.0823 | +0.0797 | 0 |
| LightGBM | solar | B | median_cal | 1,657.4 | +0.0235 | 2,916.4 | 55.73 | 106.7 | 0.0868 | -0.1088 | 0 |
| LightGBM | solar | B | median_uncal | 1,697.3 | +0.0000 | 2,630.3 | 50.22 | 96.3 | 0.0783 | +0.0000 | 0 |
| LightGBM | solar | B | oracle_cal | 461.6 | +0.7280 | 911.6 | 17.36 | 33.4 | 0.0271 | +0.6534 | 0 |
| LightGBM | solar | B | tau_cal | 1,731.4 | -0.0201 | 2,474.0 | 47.37 | 90.5 | 0.0736 | +0.0594 | 0 |
| LightGBM | solar | B | tau_uncal | 1,721.9 | -0.0145 | 2,228.9 | 42.66 | 81.6 | 0.0663 | +0.1526 | 0 |
| LightGBM | wind | A long | median_cal | 4,219.7 | -0.0169 | 6,034.8 | 114.65 | 179.0 | 0.0858 | +0.0324 | 0 |
| LightGBM | wind | A long | median_uncal | 4,149.5 | +0.0000 | 6,236.6 | 118.40 | 184.9 | 0.0886 | +0.0000 | 0 |
| LightGBM | wind | A long | oracle_cal | 1,864.0 | +0.5508 | 1,734.8 | 32.95 | 51.4 | 0.0247 | +0.7218 | 0 |
| LightGBM | wind | A long | tau_cal | 4,133.8 | +0.0038 | 6,102.3 | 115.82 | 181.0 | 0.0867 | +0.0215 | 0 |
| LightGBM | wind | A long | tau_uncal | 4,147.5 | +0.0005 | 6,069.2 | 115.11 | 180.0 | 0.0862 | +0.0268 | 0 |
| LightGBM | wind | B | median_cal | 2,610.1 | +0.0345 | 4,062.4 | 77.17 | 120.5 | 0.0577 | +0.0124 | 0 |
| LightGBM | wind | B | median_uncal | 2,703.3 | +0.0000 | 4,113.6 | 78.13 | 122.0 | 0.0585 | +0.0000 | 0 |
| LightGBM | wind | B | oracle_cal | 1,021.2 | +0.6222 | 985.4 | 18.73 | 29.2 | 0.0140 | +0.7605 | 14 |
| LightGBM | wind | B | tau_cal | 2,522.4 | +0.0669 | 3,803.9 | 72.26 | 112.8 | 0.0541 | +0.0753 | 2 |
| LightGBM | wind | B | tau_uncal | 2,593.8 | +0.0405 | 3,771.0 | 71.66 | 111.8 | 0.0536 | +0.0833 | 0 |
| linear QR | solar | A long | median_cal | 2,349.7 | +0.0625 | 3,662.3 | 70.21 | 134.0 | 0.1090 | -0.1934 | 13 |
| linear QR | solar | A long | median_uncal | 2,506.4 | +0.0000 | 3,068.8 | 58.90 | 112.3 | 0.0913 | +0.0000 | 40 |
| linear QR | solar | A long | oracle_cal | 513.5 | +0.7951 | 1,015.7 | 19.38 | 37.2 | 0.0302 | +0.6690 | 34 |
| linear QR | solar | A long | tau_cal | 2,231.7 | +0.1096 | 3,247.1 | 62.37 | 118.8 | 0.0966 | -0.0581 | 10 |
| linear QR | solar | A long | tau_uncal | 2,339.9 | +0.0664 | 2,891.4 | 55.52 | 105.8 | 0.0861 | +0.0578 | 42 |
| linear QR | solar | B | median_cal | 1,631.6 | +0.0777 | 2,599.7 | 49.66 | 95.1 | 0.0774 | -0.1371 | 2 |
| linear QR | solar | B | median_uncal | 1,769.2 | +0.0000 | 2,286.1 | 43.68 | 83.7 | 0.0680 | +0.0000 | 2 |
| linear QR | solar | B | oracle_cal | 441.5 | +0.7504 | 759.4 | 14.46 | 27.8 | 0.0226 | +0.6678 | 6 |
| linear QR | solar | B | tau_cal | 1,703.8 | +0.0369 | 2,243.5 | 42.93 | 82.1 | 0.0668 | +0.0186 | 2 |
| linear QR | solar | B | tau_uncal | 1,789.8 | -0.0117 | 2,032.5 | 38.90 | 74.4 | 0.0605 | +0.1109 | 2 |
| linear QR | wind | A long | median_cal | 4,184.4 | -0.0184 | 6,160.6 | 116.99 | 182.7 | 0.0875 | +0.0057 | 0 |
| linear QR | wind | A long | median_uncal | 4,108.7 | +0.0000 | 6,196.1 | 117.61 | 183.7 | 0.0880 | +0.0000 | 0 |
| linear QR | wind | A long | oracle_cal | 1,845.9 | +0.5507 | 1,766.3 | 33.54 | 52.4 | 0.0251 | +0.7149 | 3 |
| linear QR | wind | A long | tau_cal | 4,084.1 | +0.0060 | 6,210.7 | 117.87 | 184.2 | 0.0883 | -0.0024 | 0 |
| linear QR | wind | A long | tau_uncal | 4,105.9 | +0.0007 | 6,191.2 | 117.44 | 183.6 | 0.0880 | +0.0008 | 0 |
| linear QR | wind | B | median_cal | 2,706.3 | +0.0421 | 4,193.0 | 79.60 | 124.3 | 0.0596 | +0.0099 | 17 |
| linear QR | wind | B | median_uncal | 2,825.2 | +0.0000 | 4,234.9 | 80.37 | 125.6 | 0.0602 | +0.0000 | 5 |
| linear QR | wind | B | oracle_cal | 1,048.0 | +0.6290 | 1,068.5 | 20.28 | 31.7 | 0.0152 | +0.7477 | 60 |
| linear QR | wind | B | tau_cal | 2,670.7 | +0.0547 | 3,996.1 | 75.85 | 118.5 | 0.0568 | +0.0564 | 30 |
| linear QR | wind | B | tau_uncal | 2,738.4 | +0.0307 | 3,866.7 | 73.41 | 114.7 | 0.0549 | +0.0869 | 8 |

Bootstrap of every arm against `median_uncal` and of `tau_cal` against `tau_uncal`, 1-day and 7-day blocks: `bootstrap.csv`.

### 25.5 Track B against track A long, all arms (`model_comparison.csv`)

Reduction = 1 − cost of B / cost of A long, common hours.

| Family | Case | Arm | Reduction B vs A 2025 | Interval 1 d 2025 | Reduction B vs A 2026 | Interval 1 d 2026 | Interval 7 d 2026 |
|---|---|---|---|---|---|---|---|
| LightGBM | solar | median_cal | +0.2713 | +0.1934 to +0.3335 | +0.1872 | +0.1153 to +0.2533 | +0.1038 to +0.2671 |
| LightGBM | solar | median_uncal | +0.3298 | +0.2575 to +0.3922 | +0.1241 | +0.0296 to +0.2132 | -0.0182 to +0.2548 |
| LightGBM | solar | oracle_cal | +0.1443 | +0.0583 to +0.2316 | -0.0924 | -0.2765 to +0.0634 | -0.2557 to +0.0663 |
| LightGBM | solar | tau_cal | +0.2155 | +0.1429 to +0.2781 | +0.1942 | +0.1181 to +0.2592 | +0.1141 to +0.2675 |
| LightGBM | solar | tau_uncal | +0.2688 | +0.1953 to +0.3336 | +0.1935 | +0.1009 to +0.2724 | +0.0822 to +0.2925 |
| LightGBM | wind | median_cal | +0.3815 | +0.3089 to +0.4485 | +0.3268 | +0.2284 to +0.4045 | +0.2139 to +0.4208 |
| LightGBM | wind | median_uncal | +0.3485 | +0.2749 to +0.4174 | +0.3404 | +0.2486 to +0.4196 | +0.2352 to +0.4239 |
| LightGBM | wind | oracle_cal | +0.4521 | +0.4104 to +0.4944 | +0.4320 | +0.3626 to +0.4892 | +0.3430 to +0.5013 |
| LightGBM | wind | tau_cal | +0.3898 | +0.3233 to +0.4522 | +0.3766 | +0.2955 to +0.4443 | +0.2847 to +0.4583 |
| LightGBM | wind | tau_uncal | +0.3746 | +0.3134 to +0.4355 | +0.3787 | +0.2993 to +0.4496 | +0.2775 to +0.4601 |
| linear QR | solar | median_cal | +0.3056 | +0.2440 to +0.3574 | +0.2902 | +0.2313 to +0.3461 | +0.2223 to +0.3493 |
| linear QR | solar | median_uncal | +0.2941 | +0.2305 to +0.3506 | +0.2550 | +0.1770 to +0.3238 | +0.1520 to +0.3436 |
| linear QR | solar | oracle_cal | +0.1401 | +0.0599 to +0.2160 | +0.2523 | +0.0950 to +0.3925 | +0.1256 to +0.3576 |
| linear QR | solar | tau_cal | +0.2365 | +0.1775 to +0.2942 | +0.3091 | +0.2466 to +0.3692 | +0.2469 to +0.3641 |
| linear QR | solar | tau_uncal | +0.2351 | +0.1612 to +0.3062 | +0.2970 | +0.2191 to +0.3622 | +0.2190 to +0.3700 |
| linear QR | wind | median_cal | +0.3532 | +0.2787 to +0.4243 | +0.3194 | +0.2264 to +0.3934 | +0.2235 to +0.4004 |
| linear QR | wind | median_uncal | +0.3124 | +0.2315 to +0.3878 | +0.3165 | +0.2169 to +0.3965 | +0.2088 to +0.4086 |
| linear QR | wind | oracle_cal | +0.4322 | +0.3746 to +0.4905 | +0.3951 | +0.3172 to +0.4622 | +0.2930 to +0.4738 |
| linear QR | wind | tau_cal | +0.3461 | +0.2770 to +0.4143 | +0.3566 | +0.2759 to +0.4224 | +0.2751 to +0.4318 |
| linear QR | wind | tau_uncal | +0.3331 | +0.2650 to +0.4007 | +0.3754 | +0.2918 to +0.4460 | +0.2852 to +0.4533 |

### 25.6 Monthly reduction of `tau_cal` against `median_uncal`, 2026 (`monthly.csv`)

| Family | Case | Track | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| LightGBM | wind | B | +0.073 | +0.121 | -0.097 | +0.102 | +0.227 | +0.372 | -0.263 | +0.065 | +0.029 |
| LightGBM | wind | A long | +0.009 | +0.012 | +0.012 | +0.078 | +0.209 | +0.021 | -0.134 | -0.009 | +0.031 |
| linear QR | wind | B | -0.032 | +0.067 | -0.057 | +0.129 | +0.246 | +0.376 | -0.365 | +0.057 | -0.005 |
| linear QR | wind | A long | -0.019 | +0.035 | -0.003 | -0.036 | +0.160 | -0.038 | -0.124 | -0.003 | +0.020 |
| LightGBM | solar | B | -0.023 | -0.301 | -0.191 | +0.038 | +0.176 | +0.378 | -0.187 | +0.006 | – |
| LightGBM | solar | A long | -0.052 | -0.262 | -0.033 | -0.042 | +0.084 | +0.112 | -0.173 | +0.192 | – |
| linear QR | solar | B | +0.053 | -0.253 | -0.184 | +0.047 | +0.146 | +0.325 | -0.198 | -0.105 | – |
| linear QR | solar | A long | -0.040 | -0.250 | -0.025 | -0.085 | -0.024 | -0.038 | +0.007 | +0.121 | – |

### 25.7 Reduction of `tau_cal` against `median_uncal` by system status (`system_status.csv`)

| Family | Case | Track | System status | Hours 2025 | Reduction 2025 | Hours 2026 | Reduction 2026 | Difference 2026 (M TL) |
|---|---|---|---|---|---|---|---|---|
| LightGBM | solar | A long | balanced | 34 | +0.2294 | 8 | +0.0479 | -0.0 |
| LightGBM | solar | A long | energy_deficit | 2,402 | -0.7520 | 1,274 | -0.0879 | +180.2 |
| LightGBM | solar | A long | energy_surplus | 1,540 | +0.4142 | 1,533 | +0.1185 | -112.8 |
| LightGBM | solar | B | balanced | 34 | -0.1864 | 8 | -0.0111 | +0.0 |
| LightGBM | solar | B | energy_deficit | 2,402 | -0.2374 | 1,274 | +0.0704 | -149.9 |
| LightGBM | solar | B | energy_surplus | 1,540 | +0.1764 | 1,533 | +0.0129 | -6.5 |
| LightGBM | wind | A long | balanced | 203 | -0.1121 | 89 | -0.1315 | +1.6 |
| LightGBM | wind | A long | energy_deficit | 5,567 | -0.2215 | 3,345 | +0.0171 | -42.3 |
| LightGBM | wind | A long | energy_surplus | 2,846 | +0.1437 | 3,094 | +0.0249 | -93.6 |
| LightGBM | wind | B | balanced | 203 | -0.0531 | 89 | -0.2871 | +1.4 |
| LightGBM | wind | B | energy_deficit | 5,567 | -0.2770 | 3,345 | +0.1828 | -430.3 |
| LightGBM | wind | B | energy_surplus | 2,846 | +0.2343 | 3,094 | -0.0679 | +119.2 |
| linear QR | solar | A long | balanced | 34 | +0.1734 | 8 | +0.0853 | -0.0 |
| linear QR | solar | A long | energy_deficit | 2,402 | -0.5159 | 1,274 | -0.2072 | +421.7 |
| linear QR | solar | A long | energy_surplus | 1,540 | +0.3551 | 1,533 | +0.2356 | -243.3 |
| linear QR | solar | B | balanced | 34 | +0.1093 | 8 | -0.0345 | +0.0 |
| linear QR | solar | B | energy_deficit | 2,402 | -0.1178 | 1,274 | +0.0773 | -137.1 |
| linear QR | solar | B | energy_surplus | 1,540 | +0.2172 | 1,533 | -0.1845 | +94.4 |
| linear QR | wind | A long | balanced | 203 | -0.0988 | 89 | -0.1248 | +1.6 |
| linear QR | wind | A long | energy_deficit | 5,567 | -0.2288 | 3,345 | -0.1034 | +233.4 |
| linear QR | wind | A long | energy_surplus | 2,846 | +0.1475 | 3,094 | +0.0561 | -220.3 |
| linear QR | wind | B | balanced | 203 | -0.0776 | 89 | -0.3012 | +1.5 |
| linear QR | wind | B | energy_deficit | 5,567 | -0.2617 | 3,345 | +0.2172 | -542.2 |
| linear QR | wind | B | energy_surplus | 2,846 | +0.2125 | 3,094 | -0.1741 | +301.9 |

### 25.8 Sensitivity analyses (`sensitivity.csv`)

`tau_cal` against `median_uncal`, 1-day blocks (7-day blocks for 2026 in the last column). Solar uses the frozen seasonal windows in both years, so the 2025 solar rows differ from DATA_NOTES 24.3 (rolling windows).

| Analysis | Setting | Family | Case | Track | Reduction 2025 | Interval 1 d 2025 | Hours 2026 | Reduction 2026 | Interval 1 d 2026 | Interval 7 d 2026 |
|---|---|---|---|---|---|---|---|---|---|---|
| tau_window | 7 days | LightGBM | wind | B | -0.0429 | -0.1028 to +0.0149 | 6,528 | -0.0194 | -0.0917 to +0.0474 | -0.0935 to +0.0577 |
| tau_window | 14 days | LightGBM | wind | B | +0.0544 | +0.0014 to +0.1004 | 6,528 | +0.0588 | -0.0007 to +0.1149 | -0.0004 to +0.1224 |
| tau_window | 30 days (main) | LightGBM | wind | B | +0.0669 | +0.0210 to +0.1043 | 6,528 | +0.0753 | +0.0189 to +0.1302 | +0.0131 to +0.1455 |
| tau_window | 60 days | LightGBM | wind | B | +0.0721 | +0.0268 to +0.1097 | 6,528 | +0.0519 | -0.0055 to +0.1071 | -0.0197 to +0.1295 |
| tau_window | 7 days | LightGBM | wind | A long | -0.0974 | -0.1671 to -0.0387 | 6,528 | -0.1066 | -0.1892 to -0.0384 | -0.1906 to -0.0283 |
| tau_window | 14 days | LightGBM | wind | A long | -0.0117 | -0.0636 to +0.0299 | 6,528 | -0.0125 | -0.0767 to +0.0402 | -0.0712 to +0.0451 |
| tau_window | 30 days (main) | LightGBM | wind | A long | +0.0038 | -0.0428 to +0.0429 | 6,528 | +0.0215 | -0.0311 to +0.0686 | -0.0203 to +0.0658 |
| tau_window | 60 days | LightGBM | wind | A long | +0.0154 | -0.0240 to +0.0485 | 6,528 | +0.0168 | -0.0375 to +0.0638 | -0.0346 to +0.0687 |
| tau_window | 7 days | linear QR | wind | B | -0.0277 | -0.0809 to +0.0184 | 6,528 | -0.0444 | -0.1171 to +0.0210 | -0.1289 to +0.0398 |
| tau_window | 14 days | linear QR | wind | B | +0.0374 | -0.0097 to +0.0812 | 6,528 | +0.0416 | -0.0226 to +0.0985 | -0.0255 to +0.1128 |
| tau_window | 30 days (main) | linear QR | wind | B | +0.0547 | +0.0145 to +0.0889 | 6,528 | +0.0564 | -0.0031 to +0.1119 | -0.0117 to +0.1319 |
| tau_window | 60 days | linear QR | wind | B | +0.0624 | +0.0243 to +0.0968 | 6,528 | +0.0429 | -0.0175 to +0.0974 | -0.0268 to +0.1208 |
| tau_window | 7 days | linear QR | wind | A long | -0.0954 | -0.1563 to -0.0402 | 6,528 | -0.1294 | -0.2083 to -0.0610 | -0.2181 to -0.0447 |
| tau_window | 14 days | linear QR | wind | A long | -0.0113 | -0.0601 to +0.0344 | 6,528 | -0.0398 | -0.1023 to +0.0108 | -0.1024 to +0.0152 |
| tau_window | 30 days (main) | linear QR | wind | A long | +0.0060 | -0.0393 to +0.0441 | 6,528 | -0.0024 | -0.0562 to +0.0438 | -0.0548 to +0.0446 |
| tau_window | 60 days | linear QR | wind | A long | +0.0138 | -0.0239 to +0.0456 | 6,528 | -0.0038 | -0.0565 to +0.0395 | -0.0614 to +0.0515 |
| tau_window | 7 days | LightGBM | solar | B | -0.0976 | -0.2069 to -0.0034 | 2,815 | +0.0481 | -0.0372 to +0.1268 | -0.1022 to +0.1609 |
| tau_window | 14 days | LightGBM | solar | B | -0.0231 | -0.1094 to +0.0617 | 2,815 | +0.0724 | +0.0064 to +0.1373 | -0.0456 to +0.1668 |
| tau_window | 30 days (main) | LightGBM | solar | B | -0.0201 | -0.0987 to +0.0635 | 2,815 | +0.0594 | -0.0014 to +0.1167 | -0.0451 to +0.1434 |
| tau_window | 60 days | LightGBM | solar | B | +0.0208 | -0.0562 to +0.1001 | 2,815 | -0.0090 | -0.0705 to +0.0536 | -0.1298 to +0.0904 |
| tau_window | 7 days | LightGBM | solar | A long | +0.0559 | -0.0456 to +0.1527 | 2,815 | -0.0398 | -0.1340 to +0.0404 | -0.1519 to +0.0543 |
| tau_window | 14 days | LightGBM | solar | A long | +0.1201 | +0.0388 to +0.1955 | 2,815 | -0.0149 | -0.0823 to +0.0540 | -0.1054 to +0.0596 |
| tau_window | 30 days (main) | LightGBM | solar | A long | +0.1286 | +0.0392 to +0.2079 | 2,815 | -0.0225 | -0.0842 to +0.0369 | -0.1016 to +0.0582 |
| tau_window | 60 days | LightGBM | solar | A long | +0.1518 | +0.0655 to +0.2319 | 2,815 | -0.0809 | -0.1433 to -0.0241 | -0.1655 to -0.0066 |
| tau_window | 7 days | linear QR | solar | B | -0.0436 | -0.1522 to +0.0496 | 2,815 | -0.0128 | -0.0995 to +0.0718 | -0.1549 to +0.0982 |
| tau_window | 14 days | linear QR | solar | B | +0.0338 | -0.0555 to +0.1148 | 2,815 | +0.0229 | -0.0415 to +0.0850 | -0.0899 to +0.1107 |
| tau_window | 30 days (main) | linear QR | solar | B | +0.0369 | -0.0486 to +0.1192 | 2,815 | +0.0186 | -0.0408 to +0.0747 | -0.0721 to +0.0944 |
| tau_window | 60 days | linear QR | solar | B | +0.0831 | +0.0039 to +0.1626 | 2,815 | -0.0457 | -0.1092 to +0.0159 | -0.1557 to +0.0463 |
| tau_window | 7 days | linear QR | solar | A long | +0.0485 | -0.0479 to +0.1370 | 2,815 | -0.0629 | -0.1485 to +0.0142 | -0.1607 to +0.0268 |
| tau_window | 14 days | linear QR | solar | A long | +0.1043 | +0.0264 to +0.1758 | 2,815 | -0.0447 | -0.1108 to +0.0207 | -0.1279 to +0.0347 |
| tau_window | 30 days (main) | linear QR | solar | A long | +0.1096 | +0.0327 to +0.1839 | 2,815 | -0.0581 | -0.1181 to +0.0025 | -0.1245 to +0.0119 |
| tau_window | 60 days | linear QR | solar | A long | +0.1299 | +0.0487 to +0.2065 | 2,815 | -0.1207 | -0.1831 to -0.0571 | -0.1880 to -0.0402 |
| weather_run | D-2 12 UTC (main) | LightGBM | wind | B | +0.0669 | +0.0210 to +0.1043 | 6,528 | +0.0753 | +0.0189 to +0.1302 | +0.0131 to +0.1455 |
| weather_run | D-1 00 UTC | LightGBM | wind | B | +0.0711 | +0.0267 to +0.1087 | 6,528 | +0.0825 | +0.0238 to +0.1383 | +0.0176 to +0.1553 |
| weather_run | D-2 12 UTC (main) | linear QR | wind | B | +0.0547 | +0.0145 to +0.0889 | 6,528 | +0.0564 | -0.0031 to +0.1119 | -0.0117 to +0.1319 |
| weather_run | D-1 00 UTC | linear QR | wind | B | +0.0496 | +0.0092 to +0.0858 | 6,528 | +0.0501 | -0.0081 to +0.1038 | -0.0111 to +0.1208 |
| weather_run | D-2 12 UTC (main) | LightGBM | solar | B | -0.0201 | -0.0987 to +0.0635 | 2,815 | +0.0594 | -0.0014 to +0.1167 | -0.0451 to +0.1434 |
| weather_run | D-1 00 UTC | LightGBM | solar | B | -0.0109 | -0.0957 to +0.0680 | 2,815 | +0.0819 | +0.0252 to +0.1321 | -0.0179 to +0.1599 |
| weather_run | D-2 12 UTC (main) | linear QR | solar | B | +0.0369 | -0.0486 to +0.1192 | 2,815 | +0.0186 | -0.0408 to +0.0747 | -0.0721 to +0.0944 |
| weather_run | D-1 00 UTC | linear QR | solar | B | +0.0305 | -0.0560 to +0.1152 | 2,815 | +0.0597 | +0.0082 to +0.1091 | -0.0263 to +0.1319 |
| daytime_share | 5% | LightGBM | solar | B | -0.0142 | -0.0938 to +0.0704 | 2,905 | +0.0552 | -0.0035 to +0.1153 | -0.0511 to +0.1415 |
| daytime_share | 10% (main) | LightGBM | solar | B | -0.0201 | -0.0987 to +0.0635 | 2,815 | +0.0594 | -0.0014 to +0.1167 | -0.0451 to +0.1434 |
| daytime_share | 20% | LightGBM | solar | B | -0.0233 | -0.0994 to +0.0605 | 2,602 | +0.0712 | +0.0108 to +0.1310 | -0.0326 to +0.1546 |
| daytime_share | 5% | LightGBM | solar | A long | +0.1306 | +0.0417 to +0.2093 | 2,905 | -0.0296 | -0.0875 to +0.0292 | -0.1058 to +0.0453 |
| daytime_share | 10% (main) | LightGBM | solar | A long | +0.1286 | +0.0392 to +0.2079 | 2,815 | -0.0225 | -0.0842 to +0.0369 | -0.1016 to +0.0582 |
| daytime_share | 20% | LightGBM | solar | A long | +0.1197 | +0.0296 to +0.1962 | 2,602 | -0.0253 | -0.0836 to +0.0376 | -0.1068 to +0.0544 |
| daytime_share | 5% | linear QR | solar | B | +0.0481 | -0.0362 to +0.1305 | 2,905 | +0.0038 | -0.0562 to +0.0617 | -0.0919 to +0.0813 |
| daytime_share | 10% (main) | linear QR | solar | B | +0.0369 | -0.0486 to +0.1192 | 2,815 | +0.0186 | -0.0408 to +0.0747 | -0.0721 to +0.0944 |
| daytime_share | 20% | linear QR | solar | B | +0.0372 | -0.0522 to +0.1149 | 2,602 | +0.0443 | -0.0119 to +0.0964 | -0.0431 to +0.1180 |
| daytime_share | 5% | linear QR | solar | A long | +0.1002 | +0.0250 to +0.1731 | 2,905 | -0.0590 | -0.1160 to -0.0032 | -0.1197 to +0.0079 |
| daytime_share | 10% (main) | linear QR | solar | A long | +0.1096 | +0.0327 to +0.1839 | 2,815 | -0.0581 | -0.1181 to +0.0025 | -0.1245 to +0.0119 |
| daytime_share | 20% | linear QR | solar | A long | +0.1175 | +0.0354 to +0.1936 | 2,602 | -0.0728 | -0.1379 to -0.0088 | -0.1468 to +0.0024 |

### 25.9 τ (`tau_summary.csv`, `tau_by_hour.png`)

LightGBM B hours of each case.

| Case | tau | Mean 2025 | Mean 2026 | Median 2025 | Median 2026 | 5% 2026 | 95% 2026 |
|---|---|---|---|---|---|---|---|
| solar | tau_hat | 0.557 | 0.424 | 0.571 | 0.433 | 0.158 | 0.696 |
| solar | tau_oracle | 0.512 | 0.490 | 0.500 | 0.407 | 0.004 | 0.982 |
| wind | tau_hat | 0.567 | 0.452 | 0.578 | 0.455 | 0.189 | 0.706 |
| wind | tau_oracle | 0.500 | 0.482 | 0.500 | 0.333 | 0.007 | 0.981 |

### 25.10 Checks (`checks.csv`)

- 2025 (validation): largest identity difference 1.09e-08 TL; hours with ptf <= 0: wind 42, solar 42; hours c_short <= 0: wind 42, solar 42; hours c_surplus <= 0: wind 42, solar 42; missing tau: 0; days without EUR rate: 0; tau_hat flags (wind): ok 8616
- 2026 (test): largest identity difference 1.09e-08 TL; hours with ptf <= 0: wind 395, solar 381; hours c_short <= 0: wind 0, solar 0; hours c_surplus <= 0: wind 0, solar 0; missing tau: 0; days without EUR rate: 0; tau_hat flags (wind): ok 6528


## 26. Deviation 1 and post-hoc diagnostics (2026-11-26)

No pre-registered result was changed. Raw files unchanged; no network call except `git push`. Code: `src/evaluation/deviation_1.py`, `src/evaluation/posthoc.py`; in existing modules (defaults unchanged, so the pre-registered run is reproduced): optional solver limit `max_iter` (`run_linear_quantile.fit_quantiles`, `run_calibration.fit_model`, `out_of_sample(_raw)`, `run_test.forecasts`, which also takes `families`), the true relative gap and non-finite detection in the solver status (`quantile_regression.QRResult.relative_gap`, `run_calibration.solver_summary`), `quantile_regression.fit_exact` (HiGHS, diagnostic only). Outputs: `reports/test/deviation_1/`, `reports/test/posthoc/`. TEST_PLAN: section 6 "Deviations" appended; sections 1 to 5 unchanged (`git diff 93472ba -- docs/TEST_PLAN.md` shows only added lines).

**Update (2026-11-26, closing step of the modelling).** D-50 closed by the student without a corrected result (one line appended to TEST_PLAN section 6, existing text unchanged); code safety changes D-51 with the reproduction of the pre-registered results (26.4); post-hoc check (c) on solar residuals in hours with PTF ≤ 1 TL/MWh (26.5).

**Correction of DATA_NOTES 25.** The values 1.6e-02, 3.3e-02 and 5.4e-02 given there as "relative gaps" are the absolute duality gaps of the solver. The relative gaps of these levels are 2.9e-06 (2024-03, level 0.30), 5.1e-06 (2025-12, 0.10) and 1.0e-04 (2025-12, 0.95). The column `relative_gap` of the earlier file `reports/models/linear_quantile/fit_info.csv` also holds the absolute gap (file not regenerated; `fit_quantiles` now writes `duality_gap` and `relative_gap`).

### 26.1 Deviation 1: solver of the linear quantile regression (`reports/test/deviation_1/`)

Decided by the student: raise the iteration limit (500) for the affected fits and rerun the affected part (linear QR wind B: calibration residuals, secondary hypothesis 4); the pre-registered result stays the official result (TEST_PLAN section 6). Implementation chosen by Claude Code: every linear fit of the test run is refit with the limit 100; the fits with a level not converged are refit with the limit 500; a fit that converged at the limit 100 stopped before 100 iterations and is not refit; results of the limit 500 are computed only if every refit is finite.

**Verified:**

Solver status of every linear fit of the test run (`convergence.csv`, per model `convergence_models.csv`):

| Limit | Configuration | Case | Track | Models | Models not converged | Levels fitted | Levels not converged | Levels non-finite | Largest relative gap | Largest finite relative gap | Largest iterations | Fixed model converged |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 100 | main | wind | A long | 61 | 0 | 1,159 | 0 | 0 | 9.977e-09 | 9.977e-09 | 60 | yes |
| 100 | main | wind | B | 23 | 12 | 437 | 17 | 0 | 2.779e-04 | 2.779e-04 | 100 | yes |
| 500 | main | wind | B | 23 | 12 | 437 | 17 | 17 | NaN | 9.954e-09 | 128 | yes |
| 100 | main | solar | A long | 58 | 0 | 1,102 | 0 | 0 | 9.953e-09 | 9.953e-09 | 48 | yes |
| 100 | main | solar | B | 21 | 0 | 399 | 0 | 0 | 9.951e-09 | 9.951e-09 | 35 | yes |
| 100 | weather_run D-1 00 UTC | wind | B | 23 | 11 | 437 | 18 | 0 | 3.021e-03 | 3.021e-03 | 100 | no |
| 500 | weather_run D-1 00 UTC | wind | B | 23 | 11 | 437 | 18 | 18 | NaN | 9.809e-09 | 129 | no |
| 100 | weather_run D-1 00 UTC | solar | B | 21 | 0 | 399 | 0 | 0 | 9.829e-09 | 9.829e-09 | 36 | yes |
| 100 | daytime_share 5% | solar | A long | 58 | 0 | 1,102 | 0 | 0 | 9.984e-09 | 9.984e-09 | 58 | yes |
| 100 | daytime_share 5% | solar | B | 21 | 0 | 399 | 0 | 0 | 9.978e-09 | 9.978e-09 | 37 | yes |
| 100 | daytime_share 20% | solar | A long | 58 | 0 | 1,102 | 0 | 0 | 9.998e-09 | 9.998e-09 | 53 | yes |
| 100 | daytime_share 20% | solar | B | 21 | 0 | 399 | 0 | 0 | 9.927e-09 | 9.927e-09 | 35 | yes |

Blocks with a level not converged at the limit 100: main wind B 2024-03 2024-04 2024-06 2024-07 2024-08 2025-02 2025-03 2025-05 2025-06 2025-07 2025-09 2025-12; weather run wind B fixed 2024-03 2024-04 2024-05 2024-07 2024-08 2024-11 2025-02 2025-03 2025-05 2025-11.

- Limit 500: every one of the 35 affected levels ended with a non-finite duality gap and non-finite coefficients after more than 100 and at most 129 iterations (the models with such a level stopped after 111 to 129 iterations; `status.csv`, `convergence_models.csv`). For one level checked in detail (2024-03, level 0.30) all 45 coefficients are NaN, and overflow warnings occur in `_bound` (division) and `1 / s`. "Largest finite relative gap" in the rows of the limit 500 is over the levels that were already converged. **No result with the limit 500 is reported.**
- For five levels (2024-03 0.30; 2025-06 0.35 and 0.65; 2025-12 0.10 and 0.95) the relative gap and the check loss at the last finite iterate (iteration 111 to 126) are equal to those at iteration 100 (three significant digits for the gap, six decimals for the loss); this check was run interactively and is not saved as a file.
- The rerun with the limit 100 reproduces the saved test results (`check_limit100_vs_preregistered.csv`; largest relative difference 3.5e-06, the rounding of the CSV files to 6 significant digits; reading categories identical):

| Table | Column | Largest abs. difference | Largest rel. difference |
|---|---|---|---|
| comparisons | reduction | 5.90e-08 | 1.39e-06 |
| comparisons | reduction_ci_low_1d | 4.16e-07 | 1.51e-06 |
| comparisons | reduction_ci_high_1d | 2.29e-07 | 1.27e-06 |
| comparisons | reduction_ci_low_7d | 1.38e-07 | 1.26e-06 |
| comparisons | reduction_ci_high_7d | 4.55e-07 | 3.45e-06 |
| comparisons | diff_tl | 1.95e+03 | 2.30e-06 |
| comparisons | category_1d | 0.00e+00 | 0.00e+00 |
| comparisons | category_7d | 0.00e+00 | 0.00e+00 |
| comparisons | fragile | 0.00e+00 | 0.00e+00 |
| totals | total_cost_tl | 3.02e+03 | 2.49e-06 |
| totals | reduction_vs_median_uncal | 1.50e-07 | 1.39e-06 |
| totals | hours_bid_set_to_zero | 0.00e+00 | 0.00e+00 |
| model_comparison | cost_A_tl | 3.01e+03 | 4.85e-07 |
| model_comparison | cost_B_tl | 3.02e+03 | 2.49e-06 |
| model_comparison | reduction | 4.60e-07 | 1.45e-06 |
| model_comparison | reduction_ci_low | 4.80e-07 | 1.51e-06 |
| model_comparison | reduction_ci_high | 4.92e-07 | 1.24e-06 |
| forecast_quality | pinball_mwh | 3.65e-04 | 8.99e-07 |
| forecast_quality | mae_mwh | 5.00e-03 | 3.35e-06 |
| forecast_quality | coverage_80 | 4.41e-07 | 5.64e-07 |
| forecast_quality | coverage_90 | 3.53e-07 | 4.02e-07 |
| forecast_quality | width_80_mwh | 4.62e-03 | 8.35e-07 |
| forecast_quality | reliability_mad | 4.10e-08 | 3.45e-06 |

Pre-registered result of secondary hypothesis 4 (official) next to the deviation (`old_new_comparisons.csv`; also `old_new_totals.csv`, `old_new_model_comparison.csv`, `old_new_forecast_quality.csv`):

| Comparison | Track | Pre-registered reduction (official) | 95% interval 1 d | 95% interval 7 d | Reading 1 d / 7 d | Rerun with limit 100 | Deviation 1, limit 500 |
|---|---|---|---|---|---|---|---|
| tau_cal_vs_median_uncal | B | +0.0564 | -0.0031 to +0.1119 | -0.0117 to +0.1319 | no clear difference / no clear difference | +0.0564 (no clear difference / no clear difference) | not available (numerical breakdown) |
| tau_cal_vs_tau_uncal | B | -0.0335 | -0.0689 to +0.0002 | -0.0781 to +0.0143 | no clear difference / no clear difference | -0.0335 (no clear difference / no clear difference) | not available (numerical breakdown) |
| tau_cal_vs_median_uncal | A long | -0.0024 | -0.0562 to +0.0438 | -0.0548 to +0.0446 | no clear difference / no clear difference | -0.0024 (no clear difference / no clear difference) | not available (numerical breakdown) |
| tau_cal_vs_tau_uncal | A long | -0.0032 | -0.0347 to +0.0257 | -0.0383 to +0.0277 | no clear difference / no clear difference | -0.0032 (no clear difference / no clear difference) | not available (numerical breakdown) |
| B_vs_A | B vs A long | +0.3566 | +0.2759 to +0.4224 | +0.2751 to +0.4318 | supported / supported | +0.3566 (supported / supported) | not available (numerical breakdown) |

Exact LP reference for every level not converged at the limit 100 (`exact_reference.csv`; HiGHS through `scipy.optimize.linprog`, default tolerances; prediction differences on the rows each model forecasts, in MWh with the target capacity of the day; for the fixed model of the weather run these are the 2026 test hours):

| Configuration | Block | Level | Relative gap (limit 100) | Check loss, pre-registered fit | Check loss, HiGHS | Relative excess | Mean / max abs. prediction difference (normalized) | Mean / max abs. prediction difference (MWh) | Forecast rows |
|---|---|---|---|---|---|---|---|---|---|
| main | 2024-03 | 0.30 | 2.903e-06 | 565.18 | 565.179 | +2.54e-07 | 3.52e-05 / 1.36e-04 | 0.3 / 1.2 | 384 |
| main | 2024-04 | 0.80 | 1.713e-04 | 465.425 | 465.422 | +6.51e-06 | 8.38e-04 / 4.16e-03 | 7.5 / 37.2 | 720 |
| main | 2024-06 | 0.70 | 4.729e-05 | 574.616 | 574.625 | -1.52e-05 | 5.49e-04 / 2.28e-03 | 4.9 / 20.4 | 720 |
| main | 2024-07 | 0.85 | 4.688e-06 | 393.12 | 393.12 | -8.39e-10 | 3.45e-05 / 1.62e-04 | 0.3 / 1.5 | 744 |
| main | 2024-07 | 0.95 | 3.742e-06 | 178.306 | 178.306 | +3.84e-09 | 8.30e-05 / 3.33e-04 | 0.7 / 3.0 | 744 |
| main | 2024-08 | 0.25 | 1.510e-06 | 495.585 | 495.583 | +2.50e-06 | 4.21e-04 / 1.31e-03 | 3.8 / 11.8 | 744 |
| main | 2025-02 | 0.15 | 6.772e-06 | 350.283 | 350.283 | -1.02e-06 | 2.38e-05 / 9.57e-05 | 0.2 / 0.9 | 672 |
| main | 2025-02 | 0.95 | 2.602e-06 | 176.847 | 176.846 | +3.18e-06 | 1.96e-04 / 7.55e-04 | 1.8 / 6.8 | 672 |
| main | 2025-03 | 0.10 | 7.209e-05 | 258.56 | 258.455 | +4.05e-04 | 4.20e-03 / 1.45e-02 | 38.2 / 131.1 | 744 |
| main | 2025-05 | 0.90 | 1.531e-05 | 294.315 | 294.314 | +1.15e-06 | 1.85e-04 / 6.70e-04 | 1.7 / 6.2 | 744 |
| main | 2025-06 | 0.35 | 2.779e-04 | 583.342 | 583.176 | +2.85e-04 | 2.67e-03 / 1.16e-02 | 24.7 / 107.6 | 720 |
| main | 2025-06 | 0.65 | 8.092e-07 | 606.308 | 606.308 | +2.23e-07 | 6.62e-05 / 2.71e-04 | 0.6 / 2.5 | 720 |
| main | 2025-07 | 0.45 | 1.092e-06 | 635.822 | 635.822 | -7.16e-08 | 1.42e-04 / 7.48e-04 | 1.3 / 7.0 | 744 |
| main | 2025-07 | 0.70 | 4.084e-06 | 573.341 | 573.341 | -4.81e-08 | 5.83e-05 / 2.85e-04 | 0.5 / 2.6 | 744 |
| main | 2025-09 | 0.25 | 1.773e-06 | 486.274 | 486.274 | -2.62e-07 | 3.85e-05 / 2.25e-04 | 0.4 / 2.2 | 720 |
| main | 2025-12 | 0.10 | 5.099e-06 | 260.609 | 260.608 | +3.38e-07 | 1.78e-04 / 7.10e-04 | 1.7 / 6.8 | 730 |
| main | 2025-12 | 0.95 | 1.042e-04 | 170.648 | 170.647 | +6.97e-06 | 7.16e-04 / 3.17e-03 | 6.8 / 30.3 | 730 |
| weather run D-1 00 UTC | fixed | 0.75 | 3.021e-03 | 549.839 | 548.757 | +1.97e-03 | 5.08e-03 / 3.77e-02 | 54.7 / 404.0 | 6,542 |
| weather run D-1 00 UTC | 2024-03 | 0.65 | 5.323e-05 | 615.261 | 615.258 | +6.06e-06 | 5.22e-04 / 2.25e-03 | 4.7 / 20.1 | 384 |
| weather run D-1 00 UTC | 2024-03 | 0.70 | 1.375e-04 | 580.676 | 579.653 | +1.76e-03 | 5.33e-03 / 2.09e-02 | 47.7 / 186.7 | 384 |
| weather run D-1 00 UTC | 2024-04 | 0.20 | 7.064e-07 | 419.886 | 419.886 | +2.98e-08 | 1.25e-06 / 5.44e-06 | 0.0 / 0.0 | 720 |
| weather run D-1 00 UTC | 2024-04 | 0.95 | 9.470e-05 | 171.068 | 171.066 | +1.71e-05 | 9.00e-04 / 3.55e-03 | 8.0 / 31.8 | 720 |
| weather run D-1 00 UTC | 2024-05 | 0.45 | 1.251e-04 | 620.759 | 620.717 | +6.88e-05 | 1.00e-03 / 3.97e-03 | 8.9 / 35.5 | 744 |
| weather run D-1 00 UTC | 2024-07 | 0.30 | 9.078e-06 | 536.598 | 536.598 | +2.51e-07 | 2.07e-04 / 9.06e-04 | 1.9 / 8.1 | 744 |
| weather run D-1 00 UTC | 2024-07 | 0.90 | 5.828e-05 | 292.007 | 292 | +2.32e-05 | 3.17e-04 / 1.31e-03 | 2.8 / 11.8 | 744 |
| weather run D-1 00 UTC | 2024-08 | 0.10 | 1.101e-05 | 258.952 | 258.95 | +5.57e-06 | 4.79e-04 / 1.59e-03 | 4.3 / 14.3 | 744 |
| weather run D-1 00 UTC | 2024-11 | 0.30 | 3.969e-07 | 532.554 | 532.551 | +4.65e-06 | 4.67e-04 / 1.91e-03 | 4.2 / 17.5 | 720 |
| weather run D-1 00 UTC | 2024-11 | 0.35 | 2.353e-06 | 571.34 | 571.34 | +2.36e-08 | 6.39e-05 / 3.03e-04 | 0.6 / 2.8 | 720 |
| weather run D-1 00 UTC | 2024-11 | 0.90 | 1.986e-04 | 285.611 | 285.586 | +9.04e-05 | 1.70e-03 / 9.52e-03 | 15.4 / 87.4 | 720 |
| weather run D-1 00 UTC | 2025-02 | 0.05 | 3.834e-05 | 148.17 | 148.159 | +7.68e-05 | 1.05e-03 / 4.34e-03 | 9.6 / 39.4 | 672 |
| weather run D-1 00 UTC | 2025-02 | 0.85 | 8.100e-08 | 380.515 | 380.514 | +1.82e-07 | 2.20e-06 / 1.07e-05 | 0.0 / 0.1 | 672 |
| weather run D-1 00 UTC | 2025-03 | 0.25 | 1.964e-05 | 479.125 | 479.127 | -3.45e-06 | 2.23e-04 / 1.51e-03 | 2.0 / 13.7 | 744 |
| weather run D-1 00 UTC | 2025-03 | 0.85 | 2.518e-04 | 377.553 | 377.544 | +2.52e-05 | 1.04e-03 / 5.14e-03 | 9.4 / 46.7 | 744 |
| weather run D-1 00 UTC | 2025-05 | 0.20 | 3.007e-06 | 418.793 | 418.793 | +2.27e-07 | 5.47e-05 / 7.72e-04 | 0.5 / 7.1 | 744 |
| weather run D-1 00 UTC | 2025-11 | 0.05 | 2.638e-05 | 149.036 | 149.016 | +1.36e-04 | 2.94e-03 / 1.55e-02 | 28.3 / 150.2 | 720 |

- In 7 of the 35 levels the pre-registered fit has a lower check loss than the HiGHS solution (relative −1.5e-05 to −8.4e-10).

**Not verified:**

- Why the solver stalls at these levels. Not analysed beyond the comparison of iteration 100 with the last finite iterate; the stall table of 26.4 shows when the gap stops improving (iterations 20 to 38), not why.
- Whether the HiGHS solutions are optimal to better than about 1.5e-05 relative (see the negative excesses).
- The effect of exact fits on the results of secondary hypothesis 4 and on the weather-run sensitivity row of linear QR wind B. Not computed: D-50 was closed on 2026-11-26 without a corrected result (decided by the student); the pre-registered result is the official result and the solver status is reported as a limitation (TEST_PLAN section 6, last line).

### 26.2 Post-hoc (a): wind track B, τ and the value of the calibration (`reports/test/posthoc/wind_*.csv`, `tau_estimated_vs_realized.png`)

**Post-hoc, not pre-registered.** Forecasts recomputed with the pre-registered settings (solver limit 100). Checks: costs equal the saved totals of 2025 and 2026 up to the CSV rounding (largest relative difference 1.7e-06); the weighted pinball loss at the realized τ equals the cost (largest difference 9.5e-07 TL) (`wind_check.csv`). Realized τ = τ of the realized costs of the hour (oracle τ of D-46). Mean pinball loss per hour, MWh; same side = both τ above 0.5 or both below 0.5 (an hour with a τ of exactly 0.5 is not counted as same side).

**Verified (computed):**

Estimated against realized τ (`wind_tau_relation.csv`; hours of LightGBM B, the same as linear B):

| Year | Hours | Mean estimated τ | Mean realized τ | Pearson | Spearman | Mean abs. difference | Mean abs. difference (realized clipped to 0.05–0.95) | Same side of 0.5 | Estimated > 0.5 | Realized > 0.5 | Realized = 0.5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2025 | 8,616 | 0.567 | 0.500 | 0.110 | 0.092 | 0.285 | 0.282 | 0.406 | 0.698 | 0.325 | 0.181 |
| 2026 | 6,528 | 0.452 | 0.482 | 0.091 | 0.074 | 0.366 | 0.355 | 0.552 | 0.406 | 0.418 | 0.009 |

Per arm (`wind_pinball.csv`):

| Year | Family | Arm | Mean pinball at estimated τ (MWh) | Mean pinball at realized τ (MWh) | Cost = weighted pinball at realized τ (M TL) | Mean bid (MWh) |
|---|---|---|---|---|---|---|
| 2025 | LightGBM | median_uncal | 447.4 | 448.8 | 2,703.3 | 4,152 |
| 2025 | LightGBM | tau_uncal | 409.3 | 456.9 | 2,593.8 | 4,366 |
| 2025 | LightGBM | tau_cal | 397.4 | 455.9 | 2,522.4 | 4,483 |
| 2025 | LightGBM | median_cal | 432.3 | 440.1 | 2,610.1 | 4,269 |
| 2025 | linear QR | median_uncal | 467.6 | 469.8 | 2,825.2 | 4,136 |
| 2025 | linear QR | tau_uncal | 426.5 | 476.9 | 2,738.4 | 4,312 |
| 2025 | linear QR | tau_cal | 413.8 | 476.9 | 2,670.7 | 4,448 |
| 2025 | linear QR | median_cal | 448.6 | 457.7 | 2,706.3 | 4,250 |
| 2026 | LightGBM | median_uncal | 583.7 | 581.1 | 4,113.6 | 5,380 |
| 2026 | LightGBM | tau_uncal | 504.5 | 553.0 | 3,771.0 | 5,309 |
| 2026 | LightGBM | tau_cal | 470.1 | 552.4 | 3,803.9 | 5,201 |
| 2026 | LightGBM | median_cal | 555.3 | 567.9 | 4,062.4 | 5,368 |
| 2026 | linear QR | median_uncal | 597.3 | 605.0 | 4,234.9 | 5,465 |
| 2026 | linear QR | tau_uncal | 502.9 | 577.1 | 3,866.7 | 5,299 |
| 2026 | linear QR | tau_cal | 493.3 | 593.8 | 3,996.1 | 5,182 |
| 2026 | linear QR | median_cal | 579.1 | 602.6 | 4,193.0 | 5,367 |

Differences (`wind_differences.csv`):

| Year | Family | Difference | Pinball at estimated τ (MWh) | Pinball at realized τ (MWh) | Cost (M TL) | Relative cost change | Mean bid change (MWh) | Hours bid higher | Hours bid lower |
|---|---|---|---|---|---|---|---|---|---|
| 2025 | LightGBM | tau_cal - tau_uncal | -11.84 | -1.03 | -71.4 | -0.0275 | +116.4 | 0.646 | 0.354 |
| 2025 | LightGBM | tau_uncal - median_uncal | -38.09 | +8.11 | -109.5 | -0.0405 | +214.5 | 0.698 | 0.301 |
| 2025 | LightGBM | tau_cal - median_uncal | -49.93 | +7.08 | -180.9 | -0.0669 | +330.9 | 0.776 | 0.224 |
| 2025 | linear QR | tau_cal - tau_uncal | -12.67 | +0.02 | -67.7 | -0.0247 | +135.5 | 0.683 | 0.317 |
| 2025 | linear QR | tau_uncal - median_uncal | -41.12 | +7.04 | -86.8 | -0.0307 | +176.7 | 0.697 | 0.301 |
| 2025 | linear QR | tau_cal - median_uncal | -53.78 | +7.06 | -154.5 | -0.0547 | +312.2 | 0.772 | 0.228 |
| 2026 | LightGBM | tau_cal - tau_uncal | -34.45 | -0.58 | +32.9 | +0.0087 | -108.4 | 0.436 | 0.564 |
| 2026 | LightGBM | tau_uncal - median_uncal | -79.19 | -28.10 | -342.6 | -0.0833 | -71.3 | 0.406 | 0.594 |
| 2026 | LightGBM | tau_cal - median_uncal | -113.64 | -28.67 | -309.7 | -0.0753 | -179.7 | 0.465 | 0.535 |
| 2026 | linear QR | tau_cal - tau_uncal | -9.63 | +16.70 | +129.4 | +0.0335 | -117.0 | 0.441 | 0.557 |
| 2026 | linear QR | tau_uncal - median_uncal | -94.38 | -27.90 | -368.1 | -0.0869 | -166.6 | 0.406 | 0.593 |
| 2026 | linear QR | tau_cal - median_uncal | -104.01 | -11.20 | -238.7 | -0.0564 | -283.6 | 0.401 | 0.599 |

Mean realized τ by decile of the estimated τ (`wind_tau_bins.csv`):

| Decile of estimated τ | 2025 mean estimated | 2025 mean realized | 2025 realized > 0.5 | 2026 mean estimated | 2026 mean realized | 2026 realized > 0.5 |
|---|---|---|---|---|---|---|
| 1 | 0.308 | 0.409 | 0.256 | 0.185 | 0.408 | 0.314 |
| 2 | 0.421 | 0.474 | 0.294 | 0.270 | 0.448 | 0.361 |
| 3 | 0.482 | 0.494 | 0.241 | 0.330 | 0.472 | 0.389 |
| 4 | 0.522 | 0.509 | 0.331 | 0.385 | 0.466 | 0.396 |
| 5 | 0.560 | 0.496 | 0.302 | 0.430 | 0.472 | 0.412 |
| 6 | 0.595 | 0.500 | 0.328 | 0.479 | 0.491 | 0.432 |
| 7 | 0.631 | 0.508 | 0.355 | 0.524 | 0.496 | 0.448 |
| 8 | 0.666 | 0.537 | 0.361 | 0.571 | 0.493 | 0.440 |
| 9 | 0.707 | 0.524 | 0.381 | 0.633 | 0.515 | 0.458 |
| 10 | 0.780 | 0.554 | 0.407 | 0.716 | 0.560 | 0.527 |

**Not verified:** the reasons for these numbers. Nothing was tested to explain them.

### 26.3 Post-hoc (b): solar, LightGBM, the calibration in 2026 (`reports/test/posthoc/solar_*.csv`, `solar_residual_medians.png`)

**Post-hoc, not pre-registered.** Forecasts recomputed with the pre-registered settings; pinball losses equal the saved test results up to 0.00035 MWh (CSV rounding; `solar_check.csv`). Residual = target − q(0.5) on the normalized scale (D-36). "2025 residuals feeding the windows": the out-of-sample residuals of the test retraining in 2025 (cross-prediction with monthly blocks up to 2025-10, the fixed model out of sample in 2025-11 and 2025-12); the seasonal window of a day of 2026 holds those of the same day of 2025 ± 45 days (D-48; for A long also the 30 days up to the M-2 cutoff). "2025 retrained fixed model": the model fitted on all rows up to 2025-10-31 (the model that forecasts 2026), evaluated on its own training rows in 2025-01 to 2025-10 (in sample) and on 2025-11 and 2025-12 (out of sample). "Mean shift at 0.5": mean over the hours of the month of the calibration shift at level 0.5, which is the median of the level-0.5 residuals in the window. 2026: the 2,815 evaluated solar hours.

**Verified (computed):**

LightGBM B:

| Month | 2025 residuals feeding the windows: median (source) | 2025 retrained fixed model: median (in training) | 2026 uncalibrated: median | 2026 calibrated: median | 2026 mean shift at 0.5 | 2026 share below 0, uncalibrated / calibrated | Hours 2025 / 2026 |
|---|---|---|---|---|---|---|---|
| 1 | +0.0365 (cross-pred.) | +0.0025 (yes) | -0.0750 | -0.0898 | +0.0159 | 0.946 / 0.961 | 279 / 279 |
| 2 | +0.0244 (cross-pred.) | +0.0008 (yes) | -0.0486 | -0.0757 | +0.0336 | 0.746 / 0.843 | 280 / 280 |
| 3 | +0.0301 (cross-pred.) | +0.0020 (yes) | -0.0372 | -0.0650 | +0.0308 | 0.692 / 0.809 | 341 / 341 |
| 4 | +0.0052 (cross-pred.) | -0.0014 (yes) | -0.0426 | -0.0699 | +0.0275 | 0.750 / 0.825 | 360 / 360 |
| 5 | +0.0207 (cross-pred.) | +0.0019 (yes) | -0.1509 | -0.1707 | +0.0187 | 0.948 / 0.955 | 403 / 403 |
| 6 | +0.0069 (cross-pred.) | +0.0016 (yes) | -0.0571 | -0.0674 | +0.0102 | 0.873 / 0.894 | 390 / 377 |
| 7 | -0.0031 (cross-pred.) | -0.0012 (yes) | +0.0004 | +0.0038 | -0.0022 | 0.499 / 0.459 | 403 / 403 |
| 8 | -0.0101 (cross-pred.) | -0.0008 (yes) | +0.0296 | +0.0352 | -0.0055 | 0.199 / 0.151 | 300 / 372 |
| 9 | -0.0052 (cross-pred.) | -0.0002 (yes) | – | – | – | – | 330 / – |
| 10 | -0.0043 (cross-pred.) | -0.0002 (yes) | – | – | – | – | 341 / – |
| 11 | +0.0130 (fixed, out of sample) | +0.0130 (no) | – | – | – | – | 270 / – |
| 12 | -0.0020 (fixed, out of sample) | -0.0020 (no) | – | – | – | – | 279 / – |

LightGBM A long:

| Month | 2025 residuals feeding the windows: median (source) | 2025 retrained fixed model: median (in training) | 2026 uncalibrated: median | 2026 calibrated: median | 2026 mean shift at 0.5 | 2026 share below 0, uncalibrated / calibrated | Hours 2025 / 2026 |
|---|---|---|---|---|---|---|---|
| 1 | +0.0770 (cross-pred.) | +0.0423 (yes) | -0.0250 | -0.0441 | +0.0329 | 0.616 / 0.677 | 279 / 279 |
| 2 | +0.0257 (cross-pred.) | +0.0089 (yes) | -0.0469 | -0.0894 | +0.0618 | 0.654 / 0.793 | 280 / 280 |
| 3 | +0.1224 (cross-pred.) | +0.0855 (yes) | -0.0108 | -0.0484 | +0.0459 | 0.513 / 0.619 | 341 / 341 |
| 4 | +0.0332 (cross-pred.) | +0.0194 (yes) | -0.0083 | -0.0519 | +0.0524 | 0.558 / 0.733 | 360 / 360 |
| 5 | +0.0653 (cross-pred.) | +0.0388 (yes) | -0.0843 | -0.1588 | +0.0669 | 0.841 / 0.940 | 403 / 403 |
| 6 | +0.0827 (cross-pred.) | +0.0455 (yes) | +0.0071 | -0.0414 | +0.0523 | 0.438 / 0.753 | 390 / 377 |
| 7 | +0.0333 (cross-pred.) | +0.0118 (yes) | +0.0324 | +0.0143 | +0.0205 | 0.266 / 0.375 | 403 / 403 |
| 8 | +0.0058 (cross-pred.) | +0.0014 (yes) | +0.0420 | +0.0247 | +0.0171 | 0.156 / 0.228 | 372 / 372 |
| 9 | +0.0158 (cross-pred.) | +0.0069 (yes) | – | – | – | – | 330 / – |
| 10 | +0.0023 (cross-pred.) | +0.0022 (yes) | – | – | – | – | 341 / – |
| 11 | +0.0127 (fixed, out of sample) | +0.0127 (no) | – | – | – | – | 270 / – |
| 12 | -0.0009 (fixed, out of sample) | -0.0009 (no) | – | – | – | – | 279 / – |

**Not verified:** the reasons for these numbers. Nothing was tested to explain them.


### 26.4 Code safety (D-51) and reproduction of the pre-registered results (`reports/test/code_safety/`)

Instructed by the student: the solver stops when its progress stops or a value stops being finite, returns the last finite solution with a non-convergence flag, and keeps the default limit 100; the calibration and decision code raise an error on NaN or infinite forecasts or residuals instead of dropping them; the results must not change. Implementation by Claude Code:

- `quantile_regression.fit`: status per fit (`converged`, `max_iter`, `stalled`, `nonfinite`, `singular`; only `converged` counts as converged). Stall: the smallest relative gap of the last 30 iterations is not below (1 − 1e-6) times the smallest relative gap before them (`STALL_ITER`, `STALL_TOL`). A candidate iterate with a non-finite value is rejected and the previous (last finite) iterate is returned; a singular Newton system stops the fit the same way; non-finite X or y raise `ValueError`. Overflow warnings inside an iteration are suppressed (`np.errstate`); the finiteness check of the iterate replaces them. Optional `trace` of the relative gaps (diagnostics only).
- `run_linear_quantile.fit_quantiles` writes the status per level; `run_calibration.solver_summary` counts the levels per stop reason (`levels_stopped_<status>`).
- `calibration.require_finite`: `shifts_intervals` raises on a non-finite residual (before: rows with a NaN residual were dropped by `dropna`); `calibrate` raises on a non-finite forecast (a NaN shift, meaning no residual in the window, still means no shift, as before); `simulate.simulate` raises on a non-finite target, forecast on the hours of the target (a missing hour counts), estimated τ, bid or cost (before: NaN costs were skipped by the sums).
- The files in `reports/test/deviation_1/` were produced with the solver before D-51 (commit `9aefcd6`) and are not regenerated; with the current solver the 35 levels stop at the stall with the coefficients of the limit 100 (table below).

**Verified:**

Stall rule on the levels where it matters (`solver_stall.csv`; the 35 levels of Deviation 1 and the one 2025 level affected by the first window of 20; every fit with the limit 100):

| Period | Run | Levels | Status with the stall rule (window 30) | Iterations at the stop | Iterations with window 20 | Status without the rule (pre-registered solver) | Last iteration with a gap improvement | Largest abs. difference: coefficients / check loss / predictions (MWh) |
|---|---|---|---|---|---|---|---|---|
| 2026 (test) | main | 17 | stalled | 50 to 68 | 40 to 58 (stalled) | max_iter at 100 | 20 to 38 | 0 / 0 / 0 |
| 2026 (test) | weather run D-1 00 UTC | 18 | stalled | 51 to 68 | 41 to 58 (stalled) | max_iter at 100 | 21 to 38 | 0 / 0 / 0 |
| 2025 (validation) | main | 1 | converged | 46 | 42 (stalled) | converged at 46 | 46 | 0 / 0 / 0 |

- The 2025 level (linear QR wind B, block 2024-11, level 0.75): with the window 20 it stopped as `stalled` at iteration 42; the solver of the pre-registered run reports convergence at iteration 46, where the relative gap is −3.6e-06 (negative). In a check not saved as a file, the relative gap of this fit stayed at 5.303e-07 from iteration 22 to 45. Coefficients identical in both cases. The window was then set to 30 (D-51).

Reproduction (`reproduce_preregistered.py`: `run_test.py` for 2025 and 2026 rerun with the current code into `data/interim/reproduction/`, every saved table of `reports/test/validation_2025/` and `reports/test/test_2026/` compared cell by cell; `reproduction.csv`, `reproduction_summary.csv`; the first try with the window 20 in `reproduction_stall_window_20.csv` and `reproduction_summary_stall_window_20.csv`):

| Stall window | Period | Tables | Numeric columns | Largest abs. difference | Largest rel. difference | Numeric cells differing | Other columns | Other cells differing | Row count mismatches | Columns missing in rerun |
|---|---|---|---|---|---|---|---|---|---|---|
| window 30 (final) | validation | 16 | 137 | 0 | 0 | 0 | 67 | 0 | 0 | 0 |
| window 30 (final) | test | 16 | 136 | 0 | 0 | 0 | 67 | 0 | 0 | 0 |
| window 20 (first try) | validation | 16 | 137 | 0 | 0 | 0 | 67 | 1 | 0 | 0 |
| window 20 (first try) | test | 16 | 136 | 0 | 0 | 0 | 67 | 0 | 0 | 0 |

- Compared at the saved precision (CSV files with 6 significant digits), 34,676 cells with the final window 30. Run times (`fit_seconds`, `seconds`) are not compared. The columns of the solver status are new in `fit_info` of the rerun and not compared (the pre-registered `fit_info` has only `all_converged`, which is identical).
- With the window 20 the one differing cell was `all_converged` of that 2025 model (True pre-registered, False in the rerun).
- Tests (`tests/test_code_safety.py`, 11 tests, synthetic data): the stall rule on gap histories; a fit stops as `stalled` with finite coefficients; overflowing iterates (stall rule off) and a simulated non-finite Newton step return the last finite iterate (identical to a fit with the limit set to the accepted iterations); non-finite input raises; stop reasons are counted; calibration raises on NaN or infinite residuals and on NaN forecasts; the decision raises on an infinite or missing forecast, a NaN target, a NaN τ and a NaN price (cost).

**Not verified:**

- Whether the stall rule stops a fit that would converge after a plateau of more than 30 iterations in runs other than the reproduced ones. In the reproduced 2025 and 2026 runs (including the refits of the sensitivity analyses) all results are identical.
- The earlier scripts of 2025 (`run_calibration`, `simulate`, `run_solar_seasonal`, `sensitivity`, outputs in `reports/models/` and `reports/decision/`) were not rerun with the new code; their 2025 results are reproduced by the validation run of `run_test.py` (DATA_NOTES 25), which was rerun here.

### 26.5 Post-hoc (c): solar residuals in hours with PTF ≤ 1 TL/MWh (`reports/test/posthoc/solar_zero_price_*.csv`)

**Post-hoc, not pre-registered.** Hypothesis given by the student, **not verified**: solar generation may be curtailed in hours with a zero price. Code: `src/evaluation/posthoc_price.py`. Hours: the evaluated (daytime) solar hours of the pre-registered runs (2025: 3,976; 2026: 2,815; daytime threshold 10 %). Residual: target − q(0.5) of the uncalibrated LightGBM forecast on the normalized scale (D-36), forecasts recomputed with the pre-registered settings. PTF: the market clearing price of the hour (`ptf`, TL/MWh); groups PTF ≤ 1 and PTF > 1. Check: 2025 B: 3976 hours (pre-registered 3976), |pinball diff| 0.000352 MWh; 2025 A: 3976 hours (pre-registered 3976), |pinball diff| 0.000337 MWh; 2026 B: 2815 hours (pre-registered 2815), |pinball diff| 0.000004 MWh; 2026 A: 2815 hours (pre-registered 2815), |pinball diff| 0.000075 MWh (CSV rounding).

**Verified (computed):**

Evaluated daytime hours with PTF ≤ 1 per month (`solar_zero_price_hours.csv`):

| Month | 2025: evaluated daytime hours | 2025: hours with PTF ≤ 1 | 2025: share | 2026: evaluated daytime hours | 2026: hours with PTF ≤ 1 | 2026: share |
|---|---|---|---|---|---|---|
| 1 | 279 | 0 | 0.000 | 279 | 0 | 0.000 |
| 2 | 280 | 0 | 0.000 | 280 | 14 | 0.050 |
| 3 | 341 | 7 | 0.021 | 341 | 19 | 0.056 |
| 4 | 360 | 0 | 0.000 | 360 | 96 | 0.267 |
| 5 | 403 | 0 | 0.000 | 403 | 214 | 0.531 |
| 6 | 390 | 32 | 0.082 | 377 | 40 | 0.106 |
| 7 | 403 | 0 | 0.000 | 403 | 0 | 0.000 |
| 8 | 300 | 0 | 0.000 | 372 | 0 | 0.000 |
| 9 | 330 | 7 | 0.021 | – | – | – |
| 10 | 341 | 2 | 0.006 | – | – | – |
| 11 | 270 | 0 | 0.000 | – | – | – |
| 12 | 279 | 0 | 0.000 | – | – | – |
| all | 3,976 | 48 | 0.012 | 2,815 | 383 | 0.136 |

Median and mean of the uncalibrated residual by month and price group (`solar_zero_price_residuals.csv`; "all": all months of the year):

LightGBM B:

| Year | Month | PTF > 1: hours | PTF > 1: median | PTF > 1: mean | PTF ≤ 1: hours | PTF ≤ 1: median | PTF ≤ 1: mean |
|---|---|---|---|---|---|---|---|
| 2025 | 1 | 279 | +0.0041 | +0.0091 | 0 | – | – |
| 2025 | 2 | 280 | -0.0038 | -0.0072 | 0 | – | – |
| 2025 | 3 | 334 | +0.0277 | +0.0238 | 7 | +0.0890 | +0.0844 |
| 2025 | 4 | 360 | +0.0139 | +0.0067 | 0 | – | – |
| 2025 | 5 | 403 | +0.0257 | +0.0414 | 0 | – | – |
| 2025 | 6 | 358 | +0.0076 | +0.0148 | 32 | +0.0685 | +0.0415 |
| 2025 | 7 | 403 | -0.0048 | +0.0008 | 0 | – | – |
| 2025 | 8 | 300 | -0.0047 | -0.0086 | 0 | – | – |
| 2025 | 9 | 323 | -0.0031 | -0.0144 | 7 | -0.0211 | -0.0188 |
| 2025 | 10 | 339 | -0.0067 | -0.0263 | 2 | -0.0648 | -0.0648 |
| 2025 | 11 | 270 | -0.0348 | -0.0489 | 0 | – | – |
| 2025 | 12 | 279 | -0.0441 | -0.0611 | 0 | – | – |
| 2025 | all | 3,928 | -0.0013 | -0.0034 | 48 | +0.0602 | +0.0346 |
| 2026 | 1 | 279 | -0.0750 | -0.0866 | 0 | – | – |
| 2026 | 2 | 266 | -0.0512 | -0.0748 | 14 | -0.0084 | -0.0446 |
| 2026 | 3 | 322 | -0.0398 | -0.0458 | 19 | -0.0178 | -0.0372 |
| 2026 | 4 | 264 | -0.0384 | -0.0737 | 96 | -0.0691 | -0.0805 |
| 2026 | 5 | 189 | -0.0836 | -0.1110 | 214 | -0.2117 | -0.2181 |
| 2026 | 6 | 337 | -0.0501 | -0.0653 | 40 | -0.1541 | -0.1380 |
| 2026 | 7 | 403 | +0.0004 | +0.0014 | 0 | – | – |
| 2026 | 8 | 372 | +0.0296 | +0.0326 | 0 | – | – |
| 2026 | all | 2,432 | -0.0266 | -0.0446 | 383 | -0.1541 | -0.1600 |

LightGBM A long:

| Year | Month | PTF > 1: hours | PTF > 1: median | PTF > 1: mean | PTF ≤ 1: hours | PTF ≤ 1: median | PTF ≤ 1: mean |
|---|---|---|---|---|---|---|---|
| 2025 | 1 | 279 | +0.0731 | +0.0752 | 0 | – | – |
| 2025 | 2 | 280 | +0.0279 | +0.0123 | 0 | – | – |
| 2025 | 3 | 334 | +0.1147 | +0.1214 | 7 | +0.3025 | +0.3129 |
| 2025 | 4 | 360 | +0.0316 | +0.0418 | 0 | – | – |
| 2025 | 5 | 403 | +0.0681 | +0.0780 | 0 | – | – |
| 2025 | 6 | 358 | +0.0837 | +0.1037 | 32 | +0.2239 | +0.2210 |
| 2025 | 7 | 403 | +0.0407 | +0.0467 | 0 | – | – |
| 2025 | 8 | 300 | +0.0101 | +0.0102 | 0 | – | – |
| 2025 | 9 | 323 | +0.0180 | +0.0063 | 7 | +0.0550 | +0.0579 |
| 2025 | 10 | 339 | +0.0035 | -0.0157 | 2 | +0.0135 | +0.0135 |
| 2025 | 11 | 270 | +0.0212 | +0.0313 | 0 | – | – |
| 2025 | 12 | 279 | -0.0051 | +0.0015 | 0 | – | – |
| 2025 | all | 3,928 | +0.0346 | +0.0448 | 48 | +0.2153 | +0.2020 |
| 2026 | 1 | 279 | -0.0250 | -0.0459 | 0 | – | – |
| 2026 | 2 | 266 | -0.0504 | -0.0739 | 14 | +0.0861 | +0.0334 |
| 2026 | 3 | 322 | -0.0182 | -0.0169 | 19 | +0.0592 | +0.0429 |
| 2026 | 4 | 264 | -0.0195 | -0.0413 | 96 | +0.0138 | -0.0071 |
| 2026 | 5 | 189 | -0.0522 | -0.0940 | 214 | -0.1155 | -0.1453 |
| 2026 | 6 | 337 | +0.0078 | -0.0021 | 40 | -0.0156 | -0.0201 |
| 2026 | 7 | 403 | +0.0324 | +0.0270 | 0 | – | – |
| 2026 | 8 | 372 | +0.0420 | +0.0393 | 0 | – | – |
| 2026 | all | 2,432 | +0.0054 | -0.0172 | 383 | -0.0556 | -0.0817 |

**Not verified:** whether generation was curtailed in these hours, and the reasons for these numbers. Nothing was tested to explain them; the hours with PTF ≤ 1 are not compared with any other variable.

## 27. Dashboard data and the post-hoc recomputation (2026-12-15)

Decisions D-52 and D-53 (given by the student). Nothing of 2026 is recomputed; no model is fitted or called.

### 27.1 Hourly data of 2025 for the dashboard (`reports/dashboard/`)

Script: `python -m src.app.export_dashboard_data` (`--check-only` runs the checks and writes nothing). Inputs: `data/interim/calibration/lightgbm_{wind,solar}_B.parquet` (out-of-sample quantiles of 2025 written by `run_calibration.py`, not committed) and the prices of `data/processed/hourly_master.parquet` from 2024-11-01 to 2025-12-31. Estimated τ, bids and costs: the functions of `src/decision/costs.py` in the order of `simulate.simulate`. `simulate` itself is not imported, because it imports `run_calibration` and through it LightGBM and the model fitting code. `tests/test_dashboard_data.py` checks both points: the same bids and costs as `simulate` on synthetic data, and no model module loaded by `src/app`, directly or indirectly.

| File | Rows | Columns | Size (bytes) | Content |
|---|---|---|---|---|
| `hourly_fan_lightgbm_wind_B_2025.csv` | 8,616 | 42 | 4,003,481 | label, time, `y_mwh`, `capacity_target`, 19 uncalibrated and 19 calibrated quantiles (MWh) |
| `hourly_decision_lightgbm_wind_B_2025.csv` | 8,616 | 18 | 2,139,075 | label, time, `y_mwh`, `ptf`, `c_surplus`, `c_short`, `tau_hat`, `tau_star`, bid and cost of the arms `median_uncal`, `median_cal`, `tau_uncal`, `tau_cal`, `oracle_cal` |
| `hourly_fan_lightgbm_solar_B_2025.csv` | 3,976 | 23 | 1,216,528 | label, time, `y_mwh`, `capacity_target`, 19 uncalibrated quantiles |
| `hourly_decision_lightgbm_solar_B_2025.csv` | 3,976 | 12 | 776,750 | as for wind, arms `median_uncal` and `tau_uncal` only |
| `manifest.csv` | 4 | 11 | 2,846 | per file: label, period, rows, columns, content, source paths and their SHA-256, files checked against, SHA-256 of the file (LF line endings), command |

Label of every row and of the manifest: "2025 validation; re-derived from saved quantiles and prices; reproduces saved totals". Precision: MWh 3 decimals, prices and unit costs 4, hourly cost (TL) 2, τ 6. `tau_star` is the τ of the realized costs of the hour as in `costs.tau_from_costs` (0.05, 0.95 or 0.5 when a unit cost is not positive), the τ of the arm `oracle_cal`.

**Verified (computed):** 67 checks on the CSV text as written (parsed back), before anything was written; printed by the script:

| Check | Expected | Found |
|---|---|---|
| Rows = 2025 hours of `reports/test/run_info.csv` | wind 8,616, solar 3,976 | equal (all four files) |
| Time: offset +03:00, equal to the index of the forecast file, unique, increasing, only 2025 | every row | every row |
| 19 levels; hours with crossing quantiles (nothing is sorted by the script) | 0 | 0 (wind uncalibrated, wind calibrated, solar uncalibrated) |
| Pinball loss = `reports/test/forecast_quality.csv`, 2025 (MWh) | wind uncalibrated 326.029, wind calibrated 320.09, solar uncalibrated 358.017 | equal at 6 significant digits |
| Yearly cost per arm, wind = `reports/test/validation_2025/totals.csv` and `reports/decision/totals.csv` (TL) | `median_uncal` 2.70333e9, `median_cal` 2.61009e9, `tau_uncal` 2.59379e9, `tau_cal` 2.52238e9, `oracle_cal` 1.02124e9 | equal at 6 significant digits, both files |
| Yearly cost per arm, solar = the same two files and `reports/decision/solar_seasonal/totals.csv` (TL) | `median_uncal` 1.6973e9, `tau_uncal` 1.72186e9 | equal at 6 significant digits, all three files |
| Hours per arm | 8,616 / 3,976 | equal |
| No calibrated columns in the solar files | 0 | 0 |

Tests: `tests/test_dashboard_data.py` (18 tests; the output tests read only committed files).

**Not included (limitation for the thesis):**

- 2026: `run_test.py` keeps only the summary tables of the test run (`tables, _ = decision(fcs, p)`); the hourly table of 2026 was not saved, and the test is not run again (D-38, D-52). The dashboard therefore shows 2026 only through the summaries in `reports/test/` (forecast quality, reliability, monthly coverage, decision totals, comparisons, sensitivity, τ). An hourly view of 2026 would need a new run that was not pre-registered.
- Calibrated solar quantiles: the forecast file holds the rolling 60-day window (pinball 369.178 MWh, `reports/models/calibration_lightgbm/metrics.csv`), not the frozen seasonal window of D-48 (328.883 MWh, `reports/test/forecast_quality.csv`). The hourly quantiles of the seasonal window were never saved. Not exported (D-53).
- LightGBM A long and linear QR are not exported (D-53 covers LightGBM B).

### 27.2 Post-hoc recomputation against the pre-registered results (`reports/test/posthoc/recompute_deviation.csv`, `recompute_display_margins.csv`)

**Post-hoc, not pre-registered.** Script `python -m src.evaluation.recompute_deviation`: reads only the saved checks of `posthoc.py` and `posthoc_price.py` and the pre-registered tables; nothing is recomputed or corrected. The pre-registered references hold 6 significant digits, so a difference up to half a unit of the 6th digit ("saved half unit") cannot be told apart from the rounding of the reference.

**Verified (computed):**

| Saved check | Rows | Quantity | Largest abs. difference | Saved half unit | Largest ratio to the half unit | Largest rel. difference | Within saved precision |
|---|---|---|---|---|---|---|---|
| `wind_check.csv` (2025 and 2026; LightGBM B and linear QR B; 4 arms) | 16 | yearly cost (TL) | 4,672.13 (2025, LightGBM, `median_uncal`) | 5,000 | 0.934 | 1.73e-06 | 16 of 16 |
| `solar_check.csv` (2026; LightGBM A long and B; uncalibrated and calibrated) | 4 | pinball loss (MWh) | 0.000348 (B, calibrated) | 0.0005 | 0.696 | 5.7e-07 | 4 of 4 |
| `solar_zero_price_check.csv` (2025 and 2026; LightGBM A long and B; uncalibrated) | 4 | pinball loss (MWh) | 0.000352 (2025, B) | 0.0005 | 0.704 | 9.8e-07 | 4 of 4 |

Hours of the post-hoc tables equal the pre-registered hours: wind 8,616 (2025) and 6,528 (2026), solar 3,976 (2025) and 2,815 (2026). Result: no difference between the post-hoc recomputation and the pre-registered results is measurable at the saved precision.

Post-hoc numbers quoted in Progress Report 2 (post-hoc diagnostic 1), against the saved values (`recompute_display_margins.csv`). Distance = distance of the saved value to the nearest rounding boundary of the decimal shown. Margin factor = that distance relative to the value, divided by the largest relative difference the saved cost checks of 2026 cannot resolve (5,000 / 3.771e9 = 1.33e-06):

| Shown | Saved value | Quantity (file) | Depends on the forecasts | Distance | Margin factor |
|---|---|---|---|---|---|
| 0.110 | 0.110461 | Pearson, estimated against realized τ, 2025 (`wind_tau_relation.csv`) | no | 0.000039 | – |
| 0.091 | 0.0913254 | Pearson, 2026 | no | 0.000175 | – |
| 0.567 | 0.567089 | mean estimated τ, 2025 | no | 0.000411 | – |
| 0.452 | 0.452313 | mean estimated τ, 2026 | no | 0.000187 | – |
| 0.482 | 0.481977 | mean realized τ, 2026 | no | 0.000477 | – |
| 504.5 | 504.547 | mean pinball at estimated τ, `tau_uncal`, LightGBM B, 2026 (`wind_pinball.csv`) | yes | 0.003 | 4.5 |
| 470.1 | 470.095 | mean pinball at estimated τ, `tau_cal` | yes | 0.045 | 72 |
| 553.0 | 553.018 | mean pinball at realized τ, `tau_uncal` | yes | 0.032 | 44 |
| 552.4 | 552.442 | mean pinball at realized τ, `tau_cal` | yes | 0.008 | 11 |
| 34.5 | −34.4517 | `tau_cal − tau_uncal`, pinball at estimated τ (`wind_differences.csv`) | yes | 0.0017 | 37 |

- All ten shown values equal the saved values rounded to the decimal shown.
- The five τ numbers depend only on the prices and on the evaluated hours (equal counts above); a recomputation of the forecasts cannot change them.
- The five pinball numbers depend on the bids, so on the recomputed forecasts. A change of the decimal shown would need a relative change of 4.5 to 72 times the largest relative difference the saved cost checks cannot resolve. 504.5 is the closest: 0.003 MWh from the boundary 504.55.
- 34.5 is the rounded difference of the saved values (34.4517); the difference of the rounded values 504.5 and 470.1 is 34.4.

**Not verified:**

- The hourly forecasts and bids of the pre-registered run were not saved, so it is not checked whether the recomputation is identical hour by hour, nor whether 504.5 would read 504.6 with the forecasts of the pre-registered run. The margin factor compares a relative difference of a mean pinball loss with a relative difference of a cost total: an indication, not a bound.
