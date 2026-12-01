# Incidents: enterprise-medallion-rag

Every error hit and how it was fixed. Real problems are marked "real".
Drills (break it on purpose) are marked "drill".

## 2026-12-01 The error file was gone after updating main (real)

What happened: After `git pull`, the file `dlq/invalid_records.jsonl` no
longer existed, even though the 2026-11-30 note said it was there with
plain customer names.

How I noticed: `ls dlq/` said no such file or directory.

Why it happened: An upstream commit (579b705, "Keep generated pipeline
outputs out of repository") removed generated files from the repo and added
`dlq/` to `.gitignore`. The error file is made by the pipeline, not stored
in GitHub.

How I fixed it: Nothing to fix in the code. I ran the pipeline
(`bronze_ingest.py`, then `silver_govern.py`) to make a fresh error file,
then checked that file.

How I'd stop it next time: Remember the error file is made by the
pipeline, not stored in GitHub. Always run the pipeline before checking it.

## 2026-12-01 pip install failed on system Python (real)

What happened: `python3 -m pip install pytest ...` failed with
"externally-managed-environment".

How I noticed: The error message printed by pip.

Why it happened: This Linux setup blocks system-wide pip installs
(PEP 668).

How I fixed it: Made a venv in the repo (`.venv`, already in
`.gitignore`) and installed the packages there.

How I'd stop it next time: Always use the repo `.venv` for Python work.
Never pip install into system Python.

## 2026-12-01 The name check found one match: 'not-an-email' (real)

What happened: A check of all 151 names, emails and SSNs from the raw
data found one string in the error file: `not-an-email`.

How I noticed: The check script printed it as the only match.

Why it happened: `generate_data.py` sets one test record's email to the
fake value `not-an-email` on purpose, to test bad-email handling. It is
not a real email address and holds no personal info.

How I fixed it: No fix needed. The value stays because it helps debug
bad records and hides nothing real.

How I'd stop it next time: When checking for leaks, treat a match as a
leak only if it is a real name, email or SSN.
