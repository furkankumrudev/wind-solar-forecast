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

Not defined in this account: `imbalance-price`, `dpp`. Present but untested: `kgup-v1`, `dpp-bulk`. `kgup`, `eak` and `ren-capacity` were probed on 2026-10-08, see section 7.

Units of the generation columns (MW or MWh per hour) are **not verified**.

## 3. Raw data inventory

- Location of the first full download: Google Drive folder `wind-solar-forecast/raw`.
- 486 CSV files named `{gen,mcp,imb,lep,cons,uevm}_{YYYY-MM}.csv` (81 months from 2020-01 to 2026-09 times 6 services).
- Completeness: for every month, `gen`, `mcp`, `imb`, `cons` have exactly the expected number of hourly rows. Exceptions:
  - `lep` 2026-05: 720 rows instead of 744. The missing day is 2026-05-12 (all 24 hours), found in the local re-download on 2026-10-08 (see section 6).
  - `uevm` 2026-09: empty file (0 rows). Possibly published with a delay (**not verified**).
- No duplicated timestamps in `gen`. No missing wind values in `gen` (81 months).
- Time per monthly request: about 4 to 6 seconds. No sign of rate limiting.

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

Probe only, no bulk download. Script: `python -m src.data.probe_services`. Windows: 2025-08-01 to 2025-08-03, plus the single days 2020-08-01 and 2022-08-01. Raw responses, a summary and a comparison with local `rt-gen` and `uevm` are in `reports/data_audit/probe/` (`probe_summary.csv`, `probe_comparison.csv`). Every number below comes from those files. The choice of services is the student's (not decided yet).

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

1. Publication time of `kgup` and `eak` relative to the day-ahead gate closure.
2. First date with non-zero `kgup` solar and non-empty `eak` solar.
3. Difference between `kgup` and `kgup-v1` (first version), not probed.
4. Meaning of the empty-type row in `ren-capacity` 2025-08.
5. Whether a total (non-YEKDEM) installed capacity series exists outside `eptr2`.

