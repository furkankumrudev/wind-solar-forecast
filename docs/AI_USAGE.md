# AI_USAGE

Log of meaningful help from AI tools (Claude Code). It is used to fill in the course AI ethics declaration honestly. The report text itself (interpretation and conclusions) is written by the student.

| Date | Tool | What help was received | Student's own contribution |
|---|---|---|---|
| 2026-10-08 | Claude Code | Repository skeleton: folder structure, `.gitignore`, `.env.example`, skeletons for `docs/PLAN.md` and `docs/AI_USAGE.md`, README and `pyproject.toml` skeleton | Project topic, data audit in Colab, `CLAUDE.md`, `DATA_NOTES.md`, `DECISIONS.md` |
| 2026-10-08 | Claude Code | Python 3.13 virtual environment setup, `requirements*.txt`, D-16 entry, first commit | Chose the Python version and approved each step |
| 2026-10-08 | Claude Code | Fetch script `src/data/fetch_epias.py` with tests, full raw download run, fetch status notes in `DATA_NOTES.md`, D-17 entry | Defined the validation and storage rules, approved each step |
| 2026-10-08 | Claude Code | Probe script `src/data/probe_services.py` for `kgup`, `eak`, `ren-capacity`; comparison with `rt-gen`/`uevm`; "Candidate services" notes in `DATA_NOTES.md` | Chose the services and probe dates; will choose which services to use |
| 2026-10-08 | Claude Code | `kgup` and `eak` support in `fetch_epias.py` (region parameter, notes file, `--pause` for the rate limit) with tests; bulk download; audit script `src/data/audit_kgup_eak.py` with tests; search for the publication time in `eptr2` and EPIAS documentation; DATA_NOTES section 8 and D-18 entry | Chose the services, the metrics of the audit and the content of D-18; approved each step |
| 2026-10-08 | Claude Code | D-19 to D-21 and regulatory notes (text given by the student); hourly master table `src/data/build_master.py` with generated `DATA_DICTIONARY.md`; imbalance rule check `src/data/check_imbalance_rule.py`; solar evidence `src/data/solar_evidence.py` with figure; tests; DATA_NOTES section 10 | Wrote the decisions and regulatory sources, defined the table, checks and evidence to produce; target series and cost model choices stay with the student |
| 2026-10-09 | Claude Code | Relative cost columns in `build_master.py` (regenerated `DATA_DICTIONARY.md`); 2026 imbalance regime script `src/data/imbalance_regime.py` with tests; DATA_NOTES section 11 and update of 10.2; D-22 and D-23 entries (text given by the student) | Defined the analyses, wrote the content of D-22 and D-23; approval of D-22 stays with the student and advisor |
