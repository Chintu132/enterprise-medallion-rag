#!/usr/bin/env python3
"""Read the logs for the Ops page. No Streamlit calls here, so tests can use it.

It reads query_log and refresh_runs from the same DuckDB file the refresh
job and the API write to, data/gold/refresh_runs.duckdb.
"""

from __future__ import annotations

import math
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA_DIR = Path(os.getenv("DATA_DIR", str(ROOT / "data")))
if not DATA_DIR.is_absolute():
    DATA_DIR = ROOT / DATA_DIR
RUNS_DB = DATA_DIR / "gold" / "refresh_runs.duckdb"


def load_ops_data(db_path: Path = RUNS_DB) -> dict[str, list[dict[str, Any]]]:
    # Read both log tables. Missing tables mean no runs yet, so return empty lists.
    data: dict[str, list[dict[str, Any]]] = {"queries": [], "refresh_runs": []}
    if not db_path.exists():
        return data
    with duckdb.connect(str(db_path), read_only=True) as connection:
        try:
            rows = connection.execute(
                "SELECT time, status, latency_ms, prompt_tokens, answer_tokens, "
                "cost_usd FROM query_log ORDER BY time"
            ).fetchall()
            data["queries"] = [
                {
                    "time": row[0],
                    "status": int(row[1]),
                    "latency_ms": float(row[2]),
                    "prompt_tokens": int(row[3]),
                    "answer_tokens": int(row[4]),
                    "cost_usd": float(row[5]),
                }
                for row in rows
            ]
        except duckdb.Error:
            pass
        try:
            rows = connection.execute(
                "SELECT started_at, finished_at, status, files_seen, files_new, "
                "records_good, records_bad, chunks_saved, error_message "
                "FROM refresh_runs ORDER BY started_at DESC LIMIT 10"
            ).fetchall()
            data["refresh_runs"] = [
                {
                    "started_at": row[0],
                    "finished_at": row[1],
                    "status": str(row[2]),
                    "files_seen": int(row[3]),
                    "files_new": int(row[4]),
                    "records_good": int(row[5]),
                    "records_bad": int(row[6]),
                    "chunks_saved": int(row[7]),
                    "error_message": row[8],
                }
                for row in rows
            ]
        except duckdb.Error:
            pass
    return data


def percentile(values: list[float], percent: float) -> float:
    # Middle value for p50, slowest 5 percent line for p95.
    # Uses the same linear step as numpy, so the number is easy to check.
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = (len(ordered) - 1) * percent / 100
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    return ordered[low] * (high - rank) + ordered[high] * (rank - low)


def day_of(value: datetime | date | str) -> str:
    # Turn a log time into a plain date, so questions group by day.
    if isinstance(value, str):
        return value[:10]
    return value.isoformat()[:10]


def ops_stats(queries: list[dict[str, Any]]) -> dict[str, Any]:
    # Turn the raw query rows into the numbers the Ops page shows.
    latencies = [row["latency_ms"] for row in queries]
    per_day: dict[str, int] = {}
    for row in queries:
        day = day_of(row["time"])
        per_day[day] = per_day.get(day, 0) + 1
    total_tokens = sum(row["prompt_tokens"] + row["answer_tokens"] for row in queries)
    count = len(queries)
    return {
        "total_questions": count,
        "questions_per_day": dict(sorted(per_day.items())),
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "error_count": sum(1 for row in queries if row["status"] >= 400),
        "total_cost_usd": sum(row["cost_usd"] for row in queries),
        "tokens_per_question": total_tokens / count if count else 0.0,
        "total_tokens": total_tokens,
    }
