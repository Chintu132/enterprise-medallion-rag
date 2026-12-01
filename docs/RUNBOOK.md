# Runbook: enterprise-medallion-rag

Every command that worked, in order, with one plain line saying what it does.
All commands run from the repo folder. Python commands use the repo `.venv`.

## Task 1: hide customer names in the error file (2026-12-01)

- `git fetch origin` — Get the latest code from GitHub.
- `git pull --ff-only` — Update local main to match GitHub (4 new commits).
- `git checkout -b deploy-v1` — Make a new branch for the deploy work.
- `python3 -m venv .venv` — Make a private Python folder for this project.
- `.venv/bin/pip install pytest duckdb pydantic email-validator` — Install the tools the test and pipeline need.
- `.venv/bin/python -m pytest tests/` — Run the test that checks the error file.
- `.venv/bin/python pipeline/bronze_ingest.py` — Load the raw files into Bronze.
- `.venv/bin/python pipeline/silver_govern.py` — Check records, hide personal info, write Silver and the error file.
- `grep -c "Avery Bennett" dlq/invalid_records.jsonl` — Search the error file for a real customer name (0 means clean).

Notes:

- The error file `dlq/invalid_records.jsonl` is made fresh each time the
  pipeline runs. It is not stored in GitHub (`dlq/` is in `.gitignore`),
  so run the pipeline before checking it.
- The test run for Task 1: 1 passed. The pipeline run: 50 records in,
  40 valid, 10 quarantined. A search of all 151 names, emails and SSNs
  from the raw data found none in the error file. The only match was the
  fake value `not-an-email`, which is not a real email address (see
  `docs/INCIDENTS.md`).
