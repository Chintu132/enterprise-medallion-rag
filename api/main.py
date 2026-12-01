#!/usr/bin/env python3
"""FastAPI service for hybrid Gold Qdrant search and pipeline metrics."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from openai import OpenAI
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient, models


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
SILVER_DB = ROOT / "data" / "silver" / "silver.duckdb"
GOLD_DB = ROOT / "data" / "gold" / "gold.duckdb"
BRONZE_JSONL = ROOT / "data" / "bronze" / "erp_crm_records.jsonl"
BRONZE_MANIFEST = ROOT / "data" / "bronze" / "bronze_manifest.jsonl"
DLQ_JSONL = ROOT / "dlq" / "invalid_records.jsonl"
# The refresh job saves its runs in this same file, so /health and the
# dashboard can read the last good refresh from one place.
DATA_DIR = Path(os.getenv("DATA_DIR", str(ROOT / "data")))
if not DATA_DIR.is_absolute():
    DATA_DIR = ROOT / DATA_DIR
RUNS_DB = DATA_DIR / "gold" / "refresh_runs.duckdb"
# Hide the same personal details Silver hides, before a question is logged.
SSN_PATTERN = re.compile(r"(?<!\d)(?:\d{3}-\d{2}-\d{4}|\d{9})(?!\d)")
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\d)")
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_LOCAL_PATH = ROOT / os.getenv("QDRANT_LOCAL_PATH", "data/qdrant_local")
COLLECTION = os.getenv("QDRANT_COLLECTION", "enterprise_documents")
EMBEDDING_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")
DENSE_DIMENSION = int(os.getenv("QDRANT_DENSE_DIMENSION", "1536"))
INPUT_COST_PER_1M = float(os.getenv("OPENAI_INPUT_COST_PER_1M", "0.15"))
OUTPUT_COST_PER_1M = float(os.getenv("OPENAI_OUTPUT_COST_PER_1M", "0.60"))
EMBEDDING_COST_PER_1M = float(os.getenv("OPENAI_EMBEDDING_COST_PER_1M", "0.02"))
TOKEN_PATTERN = re.compile(r"[a-z0-9][a-z0-9_./-]*", re.IGNORECASE)

app = FastAPI(
    title="Enterprise Medallion-to-RAG API",
    description="Hybrid search over governed vendor invoice and contract chunks in the Gold Qdrant collection.",
    version="1.0.0",
)


def make_log_row(request: Request, status: int, latency_ms: float, error: str | None) -> dict[str, Any]:
    # One row for both the JSON log line and the query_log table.
    # The full question is never saved, only its length and cleaned text.
    state = request.state
    return {
        "time": datetime.now(timezone.utc).isoformat(),
        "request_id": getattr(state, "request_id", ""),
        "path": request.url.path,
        "status": status,
        "latency_ms": round(latency_ms, 2),
        "search_ms": round(getattr(state, "search_ms", 0.0), 2),
        "llm_ms": round(getattr(state, "llm_ms", 0.0), 2),
        "prompt_tokens": int(getattr(state, "prompt_tokens", 0)),
        "answer_tokens": int(getattr(state, "answer_tokens", 0)),
        "cost_usd": round(float(getattr(state, "cost_usd", 0.0)), 8),
        "sources_count": int(getattr(state, "sources_count", 0)),
        "error": error,
        "question_length": int(getattr(state, "question_length", 0)),
        "question_redacted": getattr(state, "question_redacted", None),
    }


def save_query_log(row: dict[str, Any]) -> None:
    # Save the same fields as the JSON log line, so the dashboard can read them.
    # A logging failure must never break the answer, so errors are only printed.
    try:
        RUNS_DB.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(str(RUNS_DB)) as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS query_log (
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
            connection.execute(
                "INSERT OR IGNORE INTO query_log VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row["request_id"], row["time"], row["path"], row["status"],
                    row["latency_ms"], row["search_ms"], row["llm_ms"],
                    row["prompt_tokens"], row["answer_tokens"], row["cost_usd"],
                    row["sources_count"], row["error"], row["question_length"],
                    row["question_redacted"],
                ),
            )
    except Exception as error:
        print(f"Could not save query_log row: {error}", flush=True)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    # Give every request an ID, time it, then print one JSON line for it.
    request.state.request_id = str(uuid.uuid4())
    started = time.perf_counter()
    response = None
    try:
        response = await call_next(request)
        return response
    finally:
        latency_ms = (time.perf_counter() - started) * 1_000
        status = response.status_code if response is not None else 500
        error = getattr(request.state, "error_message", None)
        if error is None and status >= 400:
            error = f"request failed with status {status}"
        row = make_log_row(request, status, latency_ms, error)
        print(json.dumps(row), flush=True)
        if request.url.path == "/query":
            save_query_log(row)
        if response is not None:
            response.headers["X-Request-ID"] = request.state.request_id


def last_good_refresh() -> str | None:
    # The time the last good refresh finished, or None if there is no good run yet.
    if not RUNS_DB.exists():
        return None
    try:
        with duckdb.connect(str(RUNS_DB), read_only=True) as connection:
            row = connection.execute(
                "SELECT finished_at FROM refresh_runs WHERE status = 'succeeded' "
                "ORDER BY finished_at DESC LIMIT 1"
            ).fetchone()
            if not row or row[0] is None:
                return None
            # DuckDB returns a datetime here, keep the same ISO shape as the log.
            return row[0].isoformat() if hasattr(row[0], "isoformat") else str(row[0])
    except Exception:
        return None


class QueryRequest(BaseModel):
    query: str = Field(min_length=3, max_length=2_000)
    top_k: int = Field(default=5, ge=1, le=20)


class SourceChunk(BaseModel):
    source_file: str
    page_number: int
    chunk_number: int
    score: float
    text: str


class QueryResponse(BaseModel):
    query: str
    answer: str
    sources: list[SourceChunk]
    latency_ms: float
    input_tokens: int
    output_tokens: int
    embedding_tokens: int
    estimated_cost_usd: float
    model: str


def fallback_dense_vector(text: str) -> list[float]:
    vector = [0.0] * DENSE_DIMENSION
    for token in TOKEN_PATTERN.findall(text.lower()):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:8], "big") % DENSE_DIMENSION
        vector[index] += 1.0 if digest[8] % 2 == 0 else -1.0
    norm = sum(value * value for value in vector) ** 0.5
    return [value / norm for value in vector] if norm else vector


def sparse_vector(text: str) -> models.SparseVector:
    counts = Counter(token.lower() for token in TOKEN_PATTERN.findall(text))
    hashed: Counter[int] = Counter()
    for token, count in counts.items():
        index = int.from_bytes(hashlib.sha256(token.encode("utf-8")).digest()[:4], "big") % 2_000_000_000
        hashed[index] += count
    ordered = sorted(hashed.items())
    return models.SparseVector(
        indices=[index for index, _ in ordered],
        values=[float(count) for _, count in ordered],
    )


def make_query_vector(query: str) -> tuple[list[float], int]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return fallback_dense_vector(query), 0
    client = OpenAI(api_key=api_key)
    result = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=query,
        dimensions=DENSE_DIMENSION,
    )
    return result.data[0].embedding, int(result.usage.total_tokens if result.usage else 0)


def hide_personal_info(text: str) -> str:
    # Hide emails, SSNs and phone numbers. Names cannot be found safely
    # with a pattern, so we only log the length and this cleaned text.
    text = SSN_PATTERN.sub("[REDACTED_SSN]", text)
    text = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", text)
    return PHONE_PATTERN.sub("[REDACTED_PHONE]", text)


def connect_qdrant() -> QdrantClient:
    # Send the Cloud API key when it is set, or Cloud says no and we fall back to local.
    remote = None
    try:
        api_key = os.getenv("QDRANT_API_KEY", "").strip() or None
        remote = QdrantClient(url=QDRANT_URL, api_key=api_key, timeout=5)
        remote.get_collections()
        return remote
    except Exception:
        if remote is not None:
            remote.close()
        if not QDRANT_LOCAL_PATH.exists():
            raise RuntimeError(
                f"Qdrant server at {QDRANT_URL} is unavailable and embedded index {QDRANT_LOCAL_PATH} does not exist"
            )
        return QdrantClient(path=str(QDRANT_LOCAL_PATH))


def search_gold(query: str, top_k: int = 5) -> tuple[list[dict[str, Any]], int]:
    dense, embedding_tokens = make_query_vector(query)
    client = connect_qdrant()
    try:
        result = client.query_points(
            collection_name=COLLECTION,
            prefetch=[
                models.Prefetch(query=dense, using="dense", limit=max(top_k * 3, 12)),
                models.Prefetch(query=sparse_vector(query), using="sparse", limit=max(top_k * 3, 12)),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            limit=top_k,
            with_payload=True,
        )
        hits = []
        for point in result.points:
            payload = point.payload or {}
            hits.append({
                "source_file": str(payload.get("source_file", "unknown")),
                "source_hash": str(payload.get("source_hash", "")),
                "page_number": int(payload.get("page_number", 0)),
                "chunk_number": int(payload.get("chunk_number", 0)),
                "score": float(point.score or 0.0),
                "text": str(payload.get("text", "")),
            })
        return hits, embedding_tokens
    finally:
        client.close()


def generate_answer(query: str, hits: list[dict[str, Any]]) -> tuple[str, int, int, float]:
    context = "\n\n".join(
        f"[Source {index}: {hit['source_file']} page {hit['page_number']}]\n{hit['text']}"
        for index, hit in enumerate(hits, start=1)
    )
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        if not hits:
            return "I could not find supporting information in the indexed documents.", 0, 0, 0.0
        snippets = [hit["text"][:500] for hit in hits[:3]]
        answer = "I found these relevant details in the indexed documents:\n\n" + "\n\n".join(snippets)
        estimated_input = len((query + context).split())
        estimated_output = len(answer.split())
        return answer, estimated_input, estimated_output, 0.0

    prompt = (
        "Answer only from the supplied source context. If it does not contain enough evidence, "
        "say that clearly. Keep the answer concise and cite supporting sources using [Source N].\n\n"
        f"Question: {query}\n\nSource context:\n{context}"
    )
    response = OpenAI(api_key=api_key).chat.completions.create(
        model=CHAT_MODEL,
        temperature=0,
        messages=[
            {"role": "system", "content": "You are a careful enterprise document assistant. Do not infer missing invoice facts."},
            {"role": "user", "content": prompt},
        ],
    )
    answer = response.choices[0].message.content or "The model returned an empty answer."
    input_tokens = int(response.usage.prompt_tokens if response.usage else 0)
    output_tokens = int(response.usage.completion_tokens if response.usage else 0)
    cost = (input_tokens * INPUT_COST_PER_1M + output_tokens * OUTPUT_COST_PER_1M) / 1_000_000
    return answer, input_tokens, output_tokens, cost


@app.get("/health")
def health() -> JSONResponse:
    # Check that Qdrant answers, and show when the last good refresh finished.
    qdrant_ok = False
    qdrant_error = None
    points_count = None
    try:
        client = connect_qdrant()
        try:
            client.get_collections()
            qdrant_ok = True
            try:
                points_count = int(client.count(COLLECTION).count)
            except Exception:
                points_count = None
        finally:
            client.close()
    except Exception as error:
        qdrant_error = str(error)
    body: dict[str, Any] = {
        "status": "ok" if qdrant_ok else "degraded",
        "service": "enterprise-medallion-rag",
        "qdrant_ok": qdrant_ok,
        "qdrant_collection": COLLECTION,
        "qdrant_points": points_count,
        "last_refresh_at": last_good_refresh(),
    }
    if qdrant_error is not None:
        body["qdrant_error"] = qdrant_error
    return JSONResponse(status_code=200 if qdrant_ok else 503, content=body)


@app.post("/query", response_model=QueryResponse)
def query_endpoint(request: QueryRequest, http_request: Request) -> QueryResponse:
    # Time the search and the answer separately, so the log shows both.
    http_request.state.question_length = len(request.query)
    http_request.state.question_redacted = hide_personal_info(request.query)
    started = time.perf_counter()
    try:
        search_started = time.perf_counter()
        hits, embedding_tokens = search_gold(request.query, request.top_k)
        http_request.state.search_ms = (time.perf_counter() - search_started) * 1_000
        llm_started = time.perf_counter()
        answer, input_tokens, output_tokens, chat_cost = generate_answer(request.query, hits)
        http_request.state.llm_ms = (time.perf_counter() - llm_started) * 1_000
    except Exception as error:
        http_request.state.error_message = str(error)
        raise HTTPException(status_code=503, detail=f"Gold RAG query failed: {error}") from error
    embedding_cost = embedding_tokens * EMBEDDING_COST_PER_1M / 1_000_000
    elapsed_ms = (time.perf_counter() - started) * 1_000
    http_request.state.prompt_tokens = input_tokens
    http_request.state.answer_tokens = output_tokens
    http_request.state.cost_usd = chat_cost + embedding_cost
    http_request.state.sources_count = len(hits)
    sources = [SourceChunk(**hit) for hit in hits]
    return QueryResponse(
        query=request.query,
        answer=answer,
        sources=sources,
        latency_ms=round(elapsed_ms, 2),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        embedding_tokens=embedding_tokens,
        estimated_cost_usd=round(chat_cost + embedding_cost, 8),
        model=CHAT_MODEL if os.getenv("OPENAI_API_KEY", "").strip() else "local-extractive-fallback",
    )


def jsonl_count(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for line in path.open("r", encoding="utf-8") if line.strip())


def duckdb_count(database: Path, table_or_view: str) -> int:
    if not database.exists():
        return 0
    with duckdb.connect(str(database), read_only=True) as connection:
        try:
            row = connection.execute(f"SELECT COUNT(*) FROM {table_or_view}").fetchone()
            return int(row[0]) if row else 0
        except duckdb.Error:
            return 0


@app.get("/metrics")
def metrics() -> dict[str, Any]:
    manifest_pdf_count = 0
    if BRONZE_MANIFEST.exists():
        import json

        manifest_pdf_count = sum(
            1 for line in BRONZE_MANIFEST.read_text(encoding="utf-8").splitlines()
            if line.strip() and json.loads(line).get("source_type") == "pdf"
        )
    silver_count = duckdb_count(SILVER_DB, "silver_erp_crm")
    gold_source_rows = duckdb_count(GOLD_DB, "gold_silver_erp_crm")
    return {
        "bronze_json_rows": jsonl_count(BRONZE_JSONL),
        "bronze_pdf_documents": manifest_pdf_count,
        "silver_erp_crm_rows": silver_count,
        "gold_silver_erp_crm_rows": gold_source_rows,
        "gold_vendor_spend_rows": duckdb_count(GOLD_DB, "gold_vendor_spend"),
        "gold_daily_activity_rows": duckdb_count(GOLD_DB, "gold_daily_activity"),
        "dlq_rows": jsonl_count(DLQ_JSONL),
        "qdrant_collection": COLLECTION,
        "qdrant_url": QDRANT_URL,
    }
