# Probabilistic Forecasting of Wind and Solar Generation and Its Decision Value

Course project (Mathematical Engineering, Multidisciplinary Design Project).

**Research question:** Do calibrated probabilistic forecast intervals reduce the imbalance cost of day-ahead bidding compared with a single point forecast?

Main case: hourly wind generation in Türkiye. Second case: solar generation (daytime hours only). Data: EPIAS Transparency Platform (generation, day-ahead price, imbalance prices).

This is a course project and a retrospective analysis. It is not a real trading system and gives no investment advice.

## Setup

```
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env   # then fill in EPTR_USERNAME and EPTR_PASSWORD
```

## Layout

See `docs/PLAN.md` for the plan, `docs/DECISIONS.md` for decisions and `docs/DATA_NOTES.md` for data notes.

## Status

Stage 1 (data) not started.
