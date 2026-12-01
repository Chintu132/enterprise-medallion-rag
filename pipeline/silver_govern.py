#!/usr/bin/env python3
"""Validate Bronze ERP/CRM records, quarantine failures, and redact PII into Silver."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, ConfigDict, EmailStr, Field, ValidationError, field_validator


ROOT = Path(__file__).resolve().parents[1]
BRONZE_JSONL = ROOT / "data" / "bronze" / "erp_crm_records.jsonl"
SILVER_DIR = ROOT / "data" / "silver"
SILVER_DB = SILVER_DIR / "silver.duckdb"
DLQ_DIR = ROOT / "dlq"
DLQ_JSONL = DLQ_DIR / "invalid_records.jsonl"
SSN_PATTERN = re.compile(r"(?<!\d)(?:\d{3}-\d{2}-\d{4}|\d{9})(?!\d)")
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)


class ErpCrmRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    record_id: str = Field(min_length=4, max_length=40, pattern=r"^[A-Z0-9-]+$")
    entity_type: Literal["invoice", "customer"]
    source_system: Literal["ERP", "CRM"]
    customer_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    ssn: str = Field(pattern=r"^\d{3}-\d{2}-\d{4}$")
    vendor: str = Field(min_length=2, max_length=160)
    vendor_code: str = Field(min_length=3, max_length=30)
    amount: float = Field(ge=0, le=10_000_000)
    status: Literal["approved", "pending", "paid", "open", "disputed"]
    created_at: datetime
    notes: str = Field(max_length=2_000)

    @field_validator("amount", mode="before")
    @classmethod
    def parse_amount(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("amount cannot be a boolean")
        return value


def redact_value(value: Any) -> Any:
    if isinstance(value, str):
        redacted = SSN_PATTERN.sub("[REDACTED_SSN]", value)
        redacted = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", redacted)
        return redacted
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, dict):
        return {key: redact_value(item) for key, item in value.items()}
    return value


def hide_name(value: Any, name: str) -> Any:
    # Hide the customer name wherever it shows up, with the same marker Silver uses.
    # Each part of the name is hidden too, because notes only use the first name.
    if not isinstance(name, str) or not name:
        return value
    parts = [part for part in name.split() if len(part) >= 2]
    if isinstance(value, str):
        clean = value
        for part in parts:
            clean = clean.replace(part, "[REDACTED_NAME]")
        return clean
    if isinstance(value, list):
        return [hide_name(item, name) for item in value]
    if isinstance(value, dict):
        return {key: hide_name(item, name) for key, item in value.items()}
    return value


def stable_id(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def read_bronze_rows() -> list[dict[str, Any]]:
    if not BRONZE_JSONL.exists():
        raise FileNotFoundError(f"Bronze JSON landing file not found: {BRONZE_JSONL}; run pipeline/bronze_ingest.py first")
    rows = []
    for line_number, line in enumerate(BRONZE_JSONL.read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            row = json.loads(line)
            if not isinstance(row, dict) or not isinstance(row.get("_raw"), dict):
                raise ValueError(f"Malformed Bronze row on line {line_number}")
            rows.append(row)
    return rows


def main() -> None:
    SILVER_DIR.mkdir(parents=True, exist_ok=True)
    DLQ_DIR.mkdir(parents=True, exist_ok=True)
    rows = read_bronze_rows()
    valid_records: list[dict[str, Any]] = []
    invalid_records: list[dict[str, Any]] = []
    processed_at = datetime.now(timezone.utc).isoformat()

    for bronze_row in rows:
        raw = bronze_row["_raw"]
        try:
            parsed = ErpCrmRecord.model_validate(raw)
            clean = parsed.model_dump(mode="json")
            clean.update({
                "silver_id": stable_id(str(bronze_row.get("_source_hash", "")) + str(parsed.record_id)),
                "source_hash": bronze_row.get("_source_hash"),
                "source_file": bronze_row.get("_source_file"),
                "ingested_at": bronze_row.get("_ingested_at"),
                "governed_at": processed_at,
                "customer_name": "[REDACTED_NAME]",
                "email": "[REDACTED_EMAIL]",
                "ssn": "[REDACTED_SSN]",
                "notes": redact_value(parsed.notes),
            })
            valid_records.append(clean)
        except ValidationError as error:
            # The raw record still has the plain customer name. Hide it the same way Silver does.
            # The error text can carry the whole raw record too, so hide the name there as well.
            name = raw.get("customer_name", "")
            clean_record = redact_value(raw)
            if isinstance(clean_record, dict):
                clean_record["customer_name"] = "[REDACTED_NAME]"
            invalid_records.append({
                "bronze_record_id": bronze_row.get("_bronze_record_id"),
                "source_file": bronze_row.get("_source_file"),
                "source_hash": bronze_row.get("_source_hash"),
                "ingested_at": bronze_row.get("_ingested_at"),
                "quarantined_at": processed_at,
                "errors": hide_name(redact_value(error.errors(include_url=False)), name),
                "record": hide_name(clean_record, name),
            })

    # Replace outputs on every full run so rerunning the pipeline is idempotent.
    DLQ_JSONL.write_text("", encoding="utf-8")
    with DLQ_JSONL.open("a", encoding="utf-8") as file_handle:
        for item in invalid_records:
            file_handle.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")

    with duckdb.connect(str(SILVER_DB)) as connection:
        connection.execute("DROP TABLE IF EXISTS silver_erp_crm")
        connection.execute("""
            CREATE TABLE silver_erp_crm (
                silver_id VARCHAR PRIMARY KEY,
                record_id VARCHAR NOT NULL,
                entity_type VARCHAR NOT NULL,
                source_system VARCHAR NOT NULL,
                customer_name VARCHAR NOT NULL,
                email VARCHAR NOT NULL,
                ssn VARCHAR NOT NULL,
                vendor VARCHAR NOT NULL,
                vendor_code VARCHAR NOT NULL,
                amount DOUBLE NOT NULL,
                status VARCHAR NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                notes VARCHAR NOT NULL,
                source_hash VARCHAR NOT NULL,
                source_file VARCHAR NOT NULL,
                ingested_at TIMESTAMPTZ NOT NULL,
                governed_at TIMESTAMPTZ NOT NULL
            )
        """)
        if valid_records:
            connection.executemany(
                """INSERT INTO silver_erp_crm VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )""",
                [
                    (
                        item["silver_id"], item["record_id"], item["entity_type"], item["source_system"],
                        item["customer_name"], item["email"], item["ssn"], item["vendor"], item["vendor_code"],
                        float(item["amount"]), item["status"], item["created_at"], item["notes"],
                        item["source_hash"], item["source_file"], item["ingested_at"], item["governed_at"],
                    )
                    for item in valid_records
                ],
            )

    print(f"Silver governance complete: {len(valid_records)} valid records, {len(invalid_records)} quarantined")
    print(f"PII-redacted Silver database: {SILVER_DB}")
    print(f"Redacted DLQ: {DLQ_JSONL}")


if __name__ == "__main__":
    main()
