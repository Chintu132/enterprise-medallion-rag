"""Tests for Task 3: one JSON log line and one query_log row per question."""

import json
from datetime import datetime
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

import api.main as main


class FakeCollections:
    collections = []


class FakeQdrant:
    def get_collections(self):
        return FakeCollections()

    def count(self, collection_name):
        class Count:
            count = 48

        return Count()

    def close(self):
        pass


def seed_refresh_run(db_path: Path) -> str:
    # Save one good refresh run, so /health has a last refresh time to show.
    finished_at = "2026-12-01T19:32:00+00:00"
    with duckdb.connect(str(db_path)) as connection:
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
            "INSERT INTO refresh_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("run-1", "2026-12-01T19:31:00+00:00", finished_at,
             "succeeded", 9, 9, 40, 10, 48, None),
        )
    return finished_at


@pytest.fixture()
def client(monkeypatch, tmp_path):
    # Point the log at a throwaway database, and fake Qdrant and the model.
    db_path = tmp_path / "refresh_runs.duckdb"
    finished_at = seed_refresh_run(db_path)
    monkeypatch.setattr(main, "RUNS_DB", db_path)
    monkeypatch.setattr(main, "connect_qdrant", lambda: FakeQdrant())
    monkeypatch.setattr(main, "search_gold", lambda query, top_k=5: (
        [{"source_file": "contract.pdf", "page_number": 1, "chunk_number": 1,
          "score": 0.9, "text": "Vendor invoice for Acme Corp, amount 1200."}], 0))
    monkeypatch.setattr(main, "generate_answer",
                        lambda query, hits: ("Acme Corp, amount 1200.", 10, 5, 0.0))
    with TestClient(main.app) as test_client:
        yield test_client, finished_at, db_path


def query_log_rows(db_path: Path) -> list:
    with duckdb.connect(str(db_path), read_only=True) as connection:
        return connection.execute(
            "SELECT request_id, status, prompt_tokens, answer_tokens, "
            "sources_count, error_message, question_length, question_redacted "
            "FROM query_log ORDER BY time"
        ).fetchall()


def test_three_questions_make_three_log_lines_and_rows(client, capsys):
    test_client, _, db_path = client
    questions = [
        "What vendor invoices are in the documents?",
        "Which vendor has the largest invoice amount?",
        "What did john@example.com order?",
    ]
    for question in questions:
        response = test_client.post("/query", json={"query": question, "top_k": 5})
        assert response.status_code == 200

    rows = query_log_rows(db_path)
    assert len(rows) == 3
    for row in rows:
        assert row[1] == 200
        assert row[2] == 10
        assert row[3] == 5
        assert row[4] == 1
        assert row[5] is None
    # The third question had an email in it, it must not show up in the log.
    assert "john@example.com" not in rows[2][7]
    assert "[REDACTED_EMAIL]" in rows[2][7]
    assert rows[2][6] == len(questions[2])

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    query_lines = [line for line in lines if line.get("path") == "/query"]
    assert len(query_lines) == 3
    for line in query_lines:
        assert line["status"] == 200
        assert line["search_ms"] >= 0
        assert line["llm_ms"] >= 0
        assert line["prompt_tokens"] == 10
        assert line["answer_tokens"] == 5
        assert line["sources_count"] == 1
        assert line["error"] is None


def test_health_shows_qdrant_and_last_refresh(client):
    test_client, finished_at, _ = client
    response = test_client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["qdrant_ok"] is True
    assert body["qdrant_points"] == 48
    # Same instant, the database may return it in local time, so compare times, not text.
    assert datetime.fromisoformat(body["last_refresh_at"]) == datetime.fromisoformat(finished_at)


def test_failed_query_is_logged_with_error(client):
    test_client, _, db_path = client
    import api.main as main_module

    def broken_search(query, top_k=5):
        raise RuntimeError("Qdrant is down")

    main_module.search_gold = broken_search
    response = test_client.post("/query", json={"query": "What invoices exist?", "top_k": 5})
    assert response.status_code == 503
    rows = query_log_rows(db_path)
    assert len(rows) == 1
    assert rows[0][1] == 503
    assert rows[0][5] == "Qdrant is down"
