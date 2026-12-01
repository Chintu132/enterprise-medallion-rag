"""Refresh must be safe to run twice: same file, same chunk ID, files_new = 0."""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))

import gold_index
import refresh


def test_new_file_hashes_only_counts_unseen_files():
    # A hash we already saw is not new, even if we see the file again.
    seen = {"aaa", "bbb"}
    all_hashes = {"aaa", "bbb", "ccc"}
    assert refresh.new_file_hashes(all_hashes, seen) == {"ccc"}
    # Run it again with everything seen, and nothing is new.
    assert refresh.new_file_hashes(all_hashes, {"aaa", "bbb", "ccc"}) == set()


def test_chunk_point_id_is_fixed():
    # Same file, page and piece always get the same ID.
    doc = {"source_hash": "abc123", "page_number": 2, "chunk_number": 3}
    assert gold_index.chunk_point_id(doc) == gold_index.chunk_point_id(doc)
    # A different page is a different piece, so it gets a different ID.
    other_page = {"source_hash": "abc123", "page_number": 3, "chunk_number": 3}
    assert gold_index.chunk_point_id(doc) != gold_index.chunk_point_id(other_page)


def test_refresh_runs_table_saves_one_row(tmp_path):
    # One row per run, with the fields Task 2 asks for.
    db_path = tmp_path / "refresh_runs.duckdb"
    row = {
        "run_id": "test-run-1",
        "started_at": "2026-12-01T00:00:00+00:00",
        "finished_at": "2026-12-01T00:01:00+00:00",
        "status": "succeeded",
        "files_seen": 9,
        "files_new": 9,
        "records_good": 40,
        "records_bad": 10,
        "chunks_saved": 12,
        "error_message": None,
    }
    with duckdb.connect(str(db_path)) as connection:
        refresh.make_tables(connection)
        refresh.save_run(connection, row)
        saved = connection.execute(
            "SELECT run_id, status, files_seen, files_new, records_good, records_bad, chunks_saved "
            "FROM refresh_runs"
        ).fetchall()
    assert saved == [("test-run-1", "succeeded", 9, 9, 40, 10, 12)]


def test_seen_files_remember_hashes(tmp_path):
    # A hash saved once is seen the next time we load it.
    db_path = tmp_path / "refresh_runs.duckdb"
    with duckdb.connect(str(db_path)) as connection:
        refresh.make_tables(connection)
        connection.execute(
            "INSERT INTO seen_files VALUES (?, ?, ?)",
            ("hash1", "vendor_01_invoice.pdf", "2026-12-01T00:00:00+00:00"),
        )
        assert refresh.load_seen_hashes(connection) == {"hash1"}
