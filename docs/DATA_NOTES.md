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

Not defined in this account: `imbalance-price`, `dpp`. Present but untested: `kgup`, `kgup-v1`, `dpp-bulk`.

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

