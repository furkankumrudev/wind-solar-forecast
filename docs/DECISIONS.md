# DECISIONS

Record every decision here with date, reason and status. Newest at the bottom. A decision with status "open" is waiting for the student (or the advisor).

| ID | Date | Decision | Reason | Status |
|---|---|---|---|---|
| D-01 | 2026-10 | Topic A is the project: probabilistic forecasting of wind and solar generation in Türkiye and the decision value of prediction intervals. Topic B (Istanbul traffic index, events) stays as a fallback only. | Data access verified, clear design layer (forecast to decision), strong statistics and ML content. | Decided. Advisor approved A and B; formal title update to English pending. |
| D-02 | 2026-10 | Wind is the main case, solar is the second case (daytime hours only). | Wind series from two services agree; solar coverage changed over time. | Decided |
| D-03 | 2026-10 | Primary generation source for wind: `rt-gen` (`uevm` as cross-check). | Both agree (ratio 0.99 to 1.04). `rt-gen` is real time. | Decided, revisit if issues appear |
| D-04 | open | Solar target series: `rt-gen` from 2023 on, or `uevm`. | `rt-gen` covers about one fifth of total solar; `uevm` is more complete but delayed and empty for 2026-09. | **Open**, decide in weeks 1 and 2 |
| D-05 | 2026-10 | Cost model is built from `mcp-smp-imb`: `c_short = negativeImbalance - ptf`, `c_surplus = ptf - positiveImbalance`. Optimal bid is the quantile `tau = c_surplus / (c_surplus + c_short)` of the generation forecast distribution. | Real prices instead of an assumed penalty; costs are asymmetric and change with the system state. | Decided as simplified model. Settlement rules are simplified, say so in the report. |
| D-06 | 2026-10 | All timestamps are timezone-aware `Europe/Istanbul`. Join services on the `date` column, never on `hour` or `time`. | The time columns have different formats in different services. | Decided |
| D-07 | 2026-10 | Raw data is immutable. Missing values stay missing and get flags; nothing is silently filled or dropped. | Reproducibility and honesty about data quality. | Decided |
| D-08 | 2026-10 | Empty responses count as failures. Every download is validated by row count. | Services can return empty tables without errors (seen with `uevm` 2026-09). | Decided |
| D-09 | 2026-10 | Ex-post cost columns (`c_short`, `c_surplus`) are never features. | They are only known after the hour (leakage). | Decided |
| D-10 | 2026-10 | Validation is rolling-origin (time ordered). No random shuffling. Weather features must be forecast based or lagged, not observed values of the target hour. | Avoid time leakage. | Decided, weather source open |
| D-11 | 2026-10 | Language: the student chats in Turkish. Everything produced for the project (code, comments, docs, figures, dashboard text, report) is in English. | The student is in the English program. | Decided, confirm with advisor |
| D-12 | 2026-10 | Credentials only in `.env`, never read or printed by Claude Code or any tool. | Security. | Decided |
| D-13 | 2026-10 | Work step by step with Claude Code: one command, one result, then a commit. Subagents are not used for now. | Simpler to control and to understand while learning the tools. | Decided, may revisit |
| D-14 | open | Dashboard tool (Streamlit or Power BI). | Decide in weeks 9 to 10. | **Open** |
| D-15 | open | Report language and format details, midterm and jury schedule. | Waiting for advisor. | **Open** |
| D-16 | 2026-10-08 | Python 3.13 is used for the project environment (`.venv`). Dependencies are listed in `requirements.txt` and `requirements-dev.txt` and installed from there (no editable install). | Same Python version as the Colab environment where the data audit was verified (`eptr2` 1.3.9 also installed and imports correctly). | Decided |
| D-17 | 2026-10-08 | Raw files that are non-empty but fail validation are saved as delivered and marked `invalid` in `reports/data_audit/fetch_log.csv`. Empty responses are not saved (status `empty`). In the cleaning stage, `fetch_log.csv` is the authoritative source of file status: a file in `data/raw` is not assumed valid just because it exists. | Keeps raw data unchanged (D-07) while making problems explicit; an empty file would carry no information and could be mistaken for a real download (D-08). | Decided |
