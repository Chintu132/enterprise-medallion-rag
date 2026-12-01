#!/usr/bin/env python3
"""One refresh job that is safe to run twice.

It runs bronze, silver, gold, then index, in that order.
It skips files we already loaded, by their SHA-256 hash.
It saves one row per run in a DuckDB table called refresh_runs.
Exit 0 if it worked, exit 1 if it failed, so Azure can show failed runs.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import duckdb
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_DIR = ROOT / "pipeline"
sys.path.insert(0, str(PIPELINE_DIR))

load_dotenv(ROOT / ".env")

import bronze_ingest
import gold_index
import silver_govern

# Read every setting from the environment. Never put a key in the code.
# No OPENAI_API_KEY means local feature-hashing vectors, see gold_index.
# No Qdrant server means the embedded Qdrant path, see gold_index.
DATA_DIR = Path(os.getenv("DATA_DIR", str(ROOT / "data")))
if not DATA_DIR.is_absolute():
    DATA_DIR = ROOT / DATA_DIR
RAW_DIR = DATA_DIR / "raw"
RUNS_DB = DATA_DIR / "gold" / "refresh_runs.duckdb"
COLLECTION = os.getenv("QDRANT_COLLECTION", "enterprise_documents")


def sha256_file(path: Path) -> str:
    # Use the same hash code as Bronze, so the same file always matches.
    return bronze_ingest.sha256_file(path)


def new_file_hashes(all_hashes: set[str], seen_hashes: set[str]) -> set[str]:
    # A file is new only if its hash is not in the seen set.
    return set(all_hashes) - set(seen_hashes)


def set_data_dir(data_dir: Path) -> None:
    # Point every step at the same data folder, so a custom DATA_DIR works.
    # With the default data folder this changes nothing.
    if data_dir == ROOT / "data":
        return
    bronze_ingest.RAW_DIR = data_dir / "raw"
    bronze_ingest.BRONZE_DIR = data_dir / "bronze"
    bronze_ingest.BRONZE_FILES = data_dir / "bronze" / "files"
    bronze_ingest.MANIFEST = data_dir / "bronze" / "bronze_manifest.jsonl"
    bronze_ingest.JSON_LANDING = data_dir / "bronze" / "erp_crm_records.jsonl"
    silver_govern.BRONZE_JSONL = data_dir / "bronze" / "erp_crm_records.jsonl"
    silver_govern.SILVER_DIR = data_dir / "silver"
    silver_govern.SILVER_DB = data_dir / "silver" / "silver.duckdb"
    silver_govern.DLQ_DIR = ROOT / "dlq"
    silver_govern.DLQ_JSONL = ROOT / "dlq" / "invalid_records.jsonl"
    gold_index.SILVER_DB = data_dir / "silver" / "silver.duckdb"
    gold_index.GOLD_DB = data_dir / "gold" / "gold.duckdb"
    gold_index.BRONZE_MANIFEST = data_dir / "bronze" / "bronze_manifest.jsonl"


def make_tables(connection) -> None:
    # Save one row per run, and remember which file hashes we already loaded.
    connection.execute("""
        CREATE TABLE IF NOT EXISTS refresh_runs (
            run_id VARCHAR PRIMARY KEY,
            started_at TIMESTAMPTZ NOT NULL,
            finished_at TIMESTAMPTZ,
            status VARCHAR NOT NULL,
            files_seen INTEGER NOT NULL,
            files_new INTEGER NOT NULL,
            records_good INTEGER NOT NULL,
            records_bad INTEGER NOT NULL,
            chunks_saved INTEGER NOT NULL,
            error_message VARCHAR
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS seen_files (
            source_hash VARCHAR PRIMARY KEY,
            source_file VARCHAR NOT NULL,
            first_seen_at TIMESTAMPTZ NOT NULL
        )
    """)


def load_seen_hashes(connection) -> set[str]:
    rows = connection.execute("SELECT source_hash FROM seen_files").fetchall()
    return {row[0] for row in rows}


def save_run(connection, row: dict) -> None:
    connection.execute(
        """INSERT INTO refresh_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            row["run_id"], row["started_at"], row["finished_at"], row["status"],
            row["files_seen"], row["files_new"], row["records_good"],
            row["records_bad"], row["chunks_saved"], row["error_message"],
        ),
    )


def count_silver_good() -> int:
    # Count the valid rows Silver saved. Zero if Silver has not run yet.
    if not silver_govern.SILVER_DB.exists():
        return 0
    with duckdb.connect(str(silver_govern.SILVER_DB), read_only=True) as connection:
        return int(connection.execute("SELECT COUNT(*) FROM silver_erp_crm").fetchone()[0])


def count_dlq_bad() -> int:
    # Count the bad rows in the error file. Zero if there is no error file yet.
    if not silver_govern.DLQ_JSONL.exists():
        return 0
    return sum(1 for line in silver_govern.DLQ_JSONL.read_text(encoding="utf-8").splitlines() if line.strip())


def qdrant_count() -> int:
    # Count points in Qdrant. Zero if the collection is missing.
    # This uses the same local fallback as Gold, so no key is needed.
    client = None
    try:
        client = gold_index.connect_qdrant()
        return int(client.count(COLLECTION).count)
    except Exception:
        return 0
    finally:
        if client is not None:
            client.close()


def main() -> int:
    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).isoformat()
    set_data_dir(DATA_DIR)
    RUNS_DB.parent.mkdir(parents=True, exist_ok=True)
    # Counts we know so far, so a failed run still saves a row.
    files_seen = 0
    files_new = 0
    records_good = 0
    records_bad = 0
    chunks_saved = 0
    error_message = None
    status = "failed"
    try:
        if not RAW_DIR.exists():
            raise FileNotFoundError(f"Raw folder does not exist: {RAW_DIR}")
        # Scan the raw folder and hash every file we find.
        raw_files = sorted(RAW_DIR.glob("*.json")) + sorted(RAW_DIR.glob("*.jsonl")) + sorted(RAW_DIR.glob("*.pdf"))
        if not raw_files:
            raise FileNotFoundError(f"No JSON or PDF files found in {RAW_DIR}")
        files_seen = len(raw_files)
        hashes = {}
        for path in raw_files:
            hashes[path.name] = sha256_file(path)
        with duckdb.connect(str(RUNS_DB)) as connection:
            make_tables(connection)
            seen = load_seen_hashes(connection)
        new_hashes = new_file_hashes(set(hashes.values()), seen)
        files_new = len(new_hashes)
        print(f"files_seen = {files_seen}")
        print(f"files_new = {files_new}")
        print(f"Qdrant count before: {qdrant_count()}")
        # Bronze rewrites its landing files with the same rows, Silver drops
        # and rebuilds its table, so their counts do not grow on a second run.
        bronze_ingest.main()
        silver_govern.main()
        gold_index.make_gold_views()
        # Index only the new PDFs. Old chunks keep their fixed IDs, so a
        # second run uploads nothing and the Qdrant count stays the same.
        chunks_saved = gold_index.index_new_pdfs(skip_hashes=seen)
        records_good = count_silver_good()
        records_bad = count_dlq_bad()
        print(f"Qdrant count after: {qdrant_count()}")
        status = "succeeded"
        # Mark files as seen only after the whole run worked.
        # A failed run does not mark them, so the next run tries them again.
        with duckdb.connect(str(RUNS_DB)) as connection:
            make_tables(connection)
            now = datetime.now(timezone.utc).isoformat()
            for name, file_hash in hashes.items():
                if file_hash in new_hashes:
                    connection.execute(
                        "INSERT OR IGNORE INTO seen_files VALUES (?, ?, ?)",
                        (file_hash, name, now),
                    )
    except Exception as error:
        # Show the real error, do not make up a result.
        error_message = str(error)[:2000]
        print(f"Refresh failed: {error_message}", file=sys.stderr)
        status = "failed"
    finished_at = datetime.now(timezone.utc).isoformat()
    # Save one row so we can see later if the run passed or failed.
    try:
        with duckdb.connect(str(RUNS_DB)) as connection:
            make_tables(connection)
            save_run(connection, {
                "run_id": run_id,
                "started_at": started_at,
                "finished_at": finished_at,
                "status": status,
                "files_seen": files_seen,
                "files_new": files_new,
                "records_good": records_good,
                "records_bad": records_bad,
                "chunks_saved": chunks_saved,
                "error_message": error_message,
            })
    except Exception as error:
        print(f"Could not save the refresh run row: {error}", file=sys.stderr)
        return 1
    print(f"Refresh {status}: files_seen = {files_seen}, files_new = {files_new}, "
          f"records_good = {records_good}, records_bad = {records_bad}, chunks_saved = {chunks_saved}")
    return 0 if status == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
