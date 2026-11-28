#!/usr/bin/env python3
"""Copy raw JSON and PDF assets into an immutable, hashed Bronze landing area."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
BRONZE_DIR = ROOT / "data" / "bronze"
BRONZE_FILES = BRONZE_DIR / "files"
MANIFEST = BRONZE_DIR / "bronze_manifest.jsonl"
JSON_LANDING = BRONZE_DIR / "erp_crm_records.jsonl"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for block in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json_records(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [item for item in parsed if isinstance(item, dict)]
        if isinstance(parsed, dict):
            return [parsed]
    except json.JSONDecodeError:
        records: list[dict[str, Any]] = []
        for line_number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            item = json.loads(line)
            if not isinstance(item, dict):
                raise ValueError(f"JSONL item on line {line_number} in {path} is not an object")
            records.append(item)
        return records
    raise ValueError(f"Expected a JSON object, array, or JSONL file: {path}")


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("a", encoding="utf-8") as file_handle:
        for row in rows:
            file_handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def main() -> None:
    if not RAW_DIR.exists():
        raise FileNotFoundError(f"Raw landing directory does not exist: {RAW_DIR}")
    BRONZE_DIR.mkdir(parents=True, exist_ok=True)
    BRONZE_FILES.mkdir(parents=True, exist_ok=True)
    ingestion_time = datetime.now(timezone.utc).isoformat()
    raw_json_files = sorted(RAW_DIR.glob("*.json")) + sorted(RAW_DIR.glob("*.jsonl"))
    if not raw_json_files and not list(RAW_DIR.glob("*.pdf")):
        raise FileNotFoundError(f"No JSON or PDF inputs found in {RAW_DIR}; run generate_data.py first")

    landed_records: list[dict[str, Any]] = []
    manifest_rows: list[dict[str, Any]] = []
    for path in raw_json_files:
        source_hash = sha256_file(path)
        records = load_json_records(path)
        for record_index, record in enumerate(records, start=1):
            landed_records.append({
                "_bronze_record_id": f"{source_hash[:12]}-{record_index:05d}",
                "_source_file": path.name,
                "_source_hash": source_hash,
                "_ingested_at": ingestion_time,
                "_raw": record,
            })
        manifest_rows.append({
            "source_file": path.name,
            "source_type": "json",
            "source_hash": source_hash,
            "record_count": len(records),
            "ingested_at": ingestion_time,
        })

    for path in sorted(RAW_DIR.glob("*.pdf")):
        source_hash = sha256_file(path)
        destination = BRONZE_FILES / f"{source_hash[:16]}_{path.name}"
        shutil.copy2(path, destination)
        manifest_rows.append({
            "source_file": path.name,
            "bronze_file": str(destination.relative_to(ROOT)),
            "source_type": "pdf",
            "source_hash": source_hash,
            "record_count": 1,
            "ingested_at": ingestion_time,
        })

    # A full refresh avoids accumulating duplicate rows when the same raw file is re-ingested.
    JSON_LANDING.write_text("", encoding="utf-8")
    MANIFEST.write_text("", encoding="utf-8")
    append_jsonl(JSON_LANDING, landed_records)
    append_jsonl(MANIFEST, manifest_rows)
    print(f"Bronze ingestion complete: {len(landed_records)} JSON records, {len(manifest_rows)} source files")
    print(f"Manifest: {MANIFEST}")


if __name__ == "__main__":
    main()
