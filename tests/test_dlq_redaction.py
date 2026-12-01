"""The error file must never show a name, email or SSN from the raw data.

Bad records go to dlq/invalid_records.jsonl. The file already hides emails
and SSNs, but the customer name used to show in plain text. This test fails
if any name, email or SSN from a bad raw record shows up in that file.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))

import silver_govern


def good_record() -> dict:
    # A normal record that passes every check.
    return {
        "record_id": "ERP-00001",
        "entity_type": "invoice",
        "source_system": "ERP",
        "customer_name": "Avery Bennett",
        "email": "avery.bennett1@example.com",
        "ssn": "123-45-6789",
        "vendor": "Northstar Industrial Supply",
        "vendor_code": "NIS-1042",
        "amount": 42.50,
        "status": "approved",
        "created_at": "2026-01-05",
        "notes": "Contact Avery at avery.bennett1@example.com; account review complete.",
    }


def bad_amount_record() -> dict:
    # Bad amount, so this record lands in the error file.
    record = good_record()
    record["record_id"] = "ERP-00002"
    record["amount"] = "not-a-number"
    return record


def missing_id_record() -> dict:
    # Missing record_id, so this record lands in the error file too.
    # The error for a missing field carries the whole raw record,
    # so the name can leak through the error text as well.
    record = good_record()
    del record["record_id"]
    return record


def bronze_row(record: dict, record_id: str) -> dict:
    return {
        "_bronze_record_id": record_id,
        "_source_file": "test_records.json",
        "_source_hash": "testhash",
        "_ingested_at": "2026-12-01T00:00:00+00:00",
        "_raw": record,
    }


def test_dlq_hides_names_emails_and_ssns(tmp_path, monkeypatch):
    # Point the pipeline at a small test folder, not the real data folders.
    monkeypatch.setattr(silver_govern, "BRONZE_JSONL", tmp_path / "bronze.jsonl")
    monkeypatch.setattr(silver_govern, "SILVER_DIR", tmp_path / "silver")
    monkeypatch.setattr(silver_govern, "SILVER_DB", tmp_path / "silver" / "silver.duckdb")
    monkeypatch.setattr(silver_govern, "DLQ_DIR", tmp_path / "dlq")
    monkeypatch.setattr(silver_govern, "DLQ_JSONL", tmp_path / "dlq" / "invalid_records.jsonl")

    bad = bad_amount_record()
    missing = missing_id_record()
    rows = [
        bronze_row(good_record(), "hash-00001"),
        bronze_row(bad, "hash-00002"),
        bronze_row(missing, "hash-00003"),
    ]
    (tmp_path / "bronze.jsonl").write_text(
        "\n".join(json.dumps(row) for row in rows), encoding="utf-8"
    )

    silver_govern.main()

    dlq_text = (tmp_path / "dlq" / "invalid_records.jsonl").read_text(encoding="utf-8")
    assert dlq_text.strip(), "the error file should hold the two bad records"
    for record in (bad, missing):
        secrets = [record["customer_name"], *record["customer_name"].split(),
                   record["email"], record["ssn"]]
        for secret in secrets:
            assert secret not in dlq_text, f"{secret!r} leaked into the error file"
    # The bad rows are still there, just with the names hidden.
    assert "[REDACTED_NAME]" in dlq_text
