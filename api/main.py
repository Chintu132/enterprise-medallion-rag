#!/usr/bin/env python3
"""FastAPI service for hybrid Gold Qdrant search and pipeline metrics."""

from __future__ import annotations

import hashlib
import os
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

import duckdb
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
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


def connect_qdrant() -> QdrantClient:
    remote = None
    try:
        remote = QdrantClient(url=QDRANT_URL, timeout=5)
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
def health() -> dict[str, str]:
    return {"status": "ok", "service": "enterprise-medallion-rag"}


@app.post("/query", response_model=QueryResponse)
def query_endpoint(request: QueryRequest) -> QueryResponse:
    started = time.perf_counter()
    try:
        hits, embedding_tokens = search_gold(request.query, request.top_k)
        answer, input_tokens, output_tokens, chat_cost = generate_answer(request.query, hits)
    except Exception as error:
        raise HTTPException(status_code=503, detail=f"Gold RAG query failed: {error}") from error
    embedding_cost = embedding_tokens * EMBEDDING_COST_PER_1M / 1_000_000
    elapsed_ms = (time.perf_counter() - started) * 1_000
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
