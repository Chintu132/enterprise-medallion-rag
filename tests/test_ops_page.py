"""Tests for Task 4: the Ops page numbers come from query_log and refresh_runs."""

from pathlib import Path

import duckdb
import pytest

import ui.ops as ops


def seed_ops_db(db_path: Path) -> None:
    # Four questions over two days, one failed, plus two refresh runs.
    with duckdb.connect(str(db_path)) as connection:
        connection.execute("""
            CREATE TABLE query_log (
                request_id VARCHAR PRIMARY KEY,
                time TIMESTAMPTZ NOT NULL,
                path VARCHAR NOT NULL,
                status INTEGER NOT NULL,
                latency_ms DOUBLE NOT NULL,
                search_ms DOUBLE NOT NULL,
                llm_ms DOUBLE NOT NULL,
                prompt_tokens INTEGER NOT NULL,
                answer_tokens INTEGER NOT NULL,
                cost_usd DOUBLE NOT NULL,
                sources_count INTEGER NOT NULL,
                error_message VARCHAR,
                question_length INTEGER NOT NULL,
                question_redacted VARCHAR
            )
        """)
        for request_id, day, latency, status, cost, prompt, answer in [
            ("q1", "2026-12-01T10:00:00+00:00", 100.0, 200, 0.0001, 100, 10),
            ("q2", "2026-12-01T11:00:00+00:00", 200.0, 200, 0.0002, 100, 10),
            ("q3", "2026-12-02T10:00:00+00:00", 300.0, 503, 0.0, 0, 0),
            ("q4", "2026-12-02T11:00:00+00:00", 400.0, 200, 0.0003, 100, 10),
        ]:
            connection.execute(
                "INSERT INTO query_log VALUES (?, ?, '/query', ?, ?, 0, 0, ?, ?, ?, 5, NULL, 10, 'test')",
                (request_id, day, status, latency, prompt, answer, cost),
            )
        connection.execute("""
            CREATE TABLE refresh_runs (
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
        connection.execute(
            "INSERT INTO refresh_runs VALUES "
            "('r1', '2026-12-01T10:00:00+00:00', '2026-12-01T10:01:00+00:00', "
            "'succeeded', 9, 9, 40, 10, 48, NULL), "
            "('r2', '2026-12-02T10:00:00+00:00', '2026-12-02T10:01:00+00:00', "
            "'failed', 9, 9, 0, 0, 0, 'test error')"
        )


@pytest.fixture()
def ops_db(tmp_path):
    db_path = tmp_path / "refresh_runs.duckdb"
    seed_ops_db(db_path)
    return db_path


def test_ops_stats_from_seeded_rows(ops_db):
    data = ops.load_ops_data(ops_db)
    assert len(data["queries"]) == 4
    stats = ops.ops_stats(data["queries"])
    assert stats["total_questions"] == 4
    assert stats["questions_per_day"] == {"2026-12-01": 2, "2026-12-02": 2}
    # Latencies 100, 200, 300, 400: p50 is halfway between 200 and 300.
    assert stats["p50_ms"] == 250.0
    # p95 is near the top end, between 300 and 400.
    assert 300.0 < stats["p95_ms"] <= 400.0
    assert stats["error_count"] == 1
    assert stats["total_cost_usd"] == pytest.approx(0.0006)
    # Tokens: (110 + 110 + 0 + 110) / 4 questions.
    assert stats["tokens_per_question"] == pytest.approx(82.5)
    assert stats["total_tokens"] == 330


def test_last_10_refresh_runs_show_pass_or_fail(ops_db):
    data = ops.load_ops_data(ops_db)
    runs = data["refresh_runs"]
    assert len(runs) == 2
    # Newest run first.
    assert runs[0]["status"] == "failed"
    assert runs[0]["error_message"] == "test error"
    assert runs[1]["status"] == "succeeded"
    assert runs[1]["chunks_saved"] == 48


def test_empty_database_shows_zeroes(tmp_path):
    db_path = tmp_path / "empty.duckdb"
    with duckdb.connect(str(db_path)) as connection:
        connection.execute("CREATE TABLE query_log (request_id VARCHAR)")
        connection.execute("CREATE TABLE refresh_runs (run_id VARCHAR)")
    data = ops.load_ops_data(db_path)
    stats = ops.ops_stats(data["queries"])
    assert stats["total_questions"] == 0
    assert stats["p50_ms"] == 0.0
    assert stats["total_cost_usd"] == 0.0


def test_real_database_numbers():
    # The real logs: 9 questions, 2 Cloud refresh runs, both passed.
    data = ops.load_ops_data()
    stats = ops.ops_stats(data["queries"])
    assert stats["total_questions"] == 9
    # All 9 questions fall on one day, but the date depends on timezone:
    # DuckDB returns the UTC time in local time, so it is 2026-12-01 here.
    assert sum(stats["questions_per_day"].values()) == 9
    assert len(stats["questions_per_day"]) == 1
    assert list(stats["questions_per_day"].values()) == [9]
    assert stats["error_count"] == 0
    assert stats["total_cost_usd"] == pytest.approx(0.00094439)
    assert stats["tokens_per_question"] == pytest.approx(1239.78, abs=0.01)
    assert stats["p50_ms"] == pytest.approx(752.98)
    assert stats["p95_ms"] == pytest.approx(6858.4, abs=0.1)
    assert len(data["refresh_runs"]) == 2
    assert all(run["status"] == "succeeded" for run in data["refresh_runs"])
    assert data["refresh_runs"][1]["chunks_saved"] == 48
