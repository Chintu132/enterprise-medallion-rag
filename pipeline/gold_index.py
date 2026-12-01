#!/usr/bin/env python3
"""Build Gold analytics views and hybrid dense/sparse Qdrant PDF indexes."""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import duckdb
import fitz
from dotenv import load_dotenv
from openai import OpenAI
from qdrant_client import QdrantClient, models


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
SILVER_DB = ROOT / "data" / "silver" / "silver.duckdb"
GOLD_DB = ROOT / "data" / "gold" / "gold.duckdb"
BRONZE_MANIFEST = ROOT / "data" / "bronze" / "bronze_manifest.jsonl"
COLLECTION = os.getenv("QDRANT_COLLECTION", "enterprise_documents")
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_LOCAL_PATH = ROOT / os.getenv("QDRANT_LOCAL_PATH", "data/qdrant_local")
EMBEDDING_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
DENSE_DIMENSION = int(os.getenv("QDRANT_DENSE_DIMENSION", "1536"))
TOKEN_PATTERN = re.compile(r"[a-z0-9][a-z0-9_./-]*", re.IGNORECASE)
SSN_PATTERN = re.compile(r"(?<!\d)(?:\d{3}-\d{2}-\d{4}|\d{9})(?!\d)")
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\d)")


def redact_text(text: str) -> str:
    text = SSN_PATTERN.sub("[REDACTED_SSN]", text)
    text = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", text)
    return PHONE_PATTERN.sub("[REDACTED_PHONE]", text)


def chunk_text(text: str, size: int = 1_100, overlap: int = 160) -> list[str]:
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(start + size, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind(" ", start + size // 2, end)
            if boundary > start:
                end = boundary
        piece = normalized[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(normalized):
            break
        start = max(end - overlap, start + 1)
    return chunks


def document_chunks(pdf_path: Path) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    document = fitz.open(pdf_path)
    try:
        for page_index, page in enumerate(document, start=1):
            text_parts = [page.get_text("text", sort=True)]
            table_count = 0
            try:
                tables = page.find_tables()
                for table in tables.tables:
                    extracted = table.extract()
                    if extracted:
                        rows = [" | ".join(str(cell or "").strip() for cell in row) for row in extracted]
                        text_parts.append("Extracted table:\n" + "\n".join(rows))
                        table_count += 1
            except (AttributeError, RuntimeError, ValueError):
                # The page text extraction remains useful if a PDF has no detectable vector tables.
                pass
            page_text = redact_text("\n".join(text_parts))
            for chunk_index, chunk in enumerate(chunk_text(page_text), start=1):
                output.append({
                    "text": chunk,
                    "source_file": pdf_path.name,
                    "page_number": page_index,
                    "chunk_number": chunk_index,
                    "table_count_on_page": table_count,
                })
    finally:
        document.close()
    return output


def sparse_vector(text: str) -> models.SparseVector:
    counts = Counter(token.lower() for token in TOKEN_PATTERN.findall(text))
    hashed_counts: Counter[int] = Counter()
    for token, count in counts.items():
        token_index = int.from_bytes(hashlib.sha256(token.encode("utf-8")).digest()[:4], "big") % 2_000_000_000
        hashed_counts[token_index] += count
    ordered = sorted(hashed_counts.items())
    return models.SparseVector(
        indices=[index for index, _ in ordered],
        values=[float(count) for _, count in ordered],
    )


def fallback_dense_vector(text: str) -> list[float]:
    """Create a stable feature-hashing vector when no OpenAI API key is configured."""
    vector = [0.0] * DENSE_DIMENSION
    tokens = TOKEN_PATTERN.findall(text.lower())
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:8], "big") % DENSE_DIMENSION
        sign = 1.0 if digest[8] % 2 == 0 else -1.0
        vector[index] += sign
    magnitude = sum(value * value for value in vector) ** 0.5
    if magnitude:
        vector = [value / magnitude for value in vector]
    return vector


def embed_chunks(texts: list[str]) -> list[list[float]]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        print("OPENAI_API_KEY is unset; using deterministic local feature-hashing vectors for dense index.")
        return [fallback_dense_vector(text) for text in texts]

    client = OpenAI(api_key=api_key)
    vectors: list[list[float]] = []
    for start in range(0, len(texts), 64):
        batch = texts[start:start + 64]
        response = client.embeddings.create(model=EMBEDDING_MODEL, input=batch, dimensions=DENSE_DIMENSION)
        vectors.extend(item.embedding for item in sorted(response.data, key=lambda item: item.index))
    return vectors


def make_gold_views() -> None:
    if not SILVER_DB.exists():
        raise FileNotFoundError(f"Silver database not found: {SILVER_DB}; run pipeline/silver_govern.py first")
    GOLD_DB.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(SILVER_DB), read_only=True) as silver, duckdb.connect(str(GOLD_DB)) as gold:
        silver_rows = silver.execute("SELECT COUNT(*) FROM silver_erp_crm").fetchone()[0]
        silver_path_sql = str(SILVER_DB).replace("'", "''")
        gold.execute(f"ATTACH '{silver_path_sql}' AS silver_source (READ_ONLY)")
        gold.execute("DROP VIEW IF EXISTS gold_vendor_spend")
        gold.execute("DROP VIEW IF EXISTS gold_daily_activity")
        gold.execute("DROP VIEW IF EXISTS gold_data_quality_summary")
        gold.execute("""
            CREATE OR REPLACE TABLE gold_silver_erp_crm AS
            SELECT * FROM silver_source.main.silver_erp_crm
        """)
        gold.execute("""
            CREATE VIEW gold_vendor_spend AS
            SELECT vendor_code, vendor, entity_type, status,
                   COUNT(*) AS record_count,
                   ROUND(SUM(amount), 2) AS total_amount,
                   ROUND(AVG(amount), 2) AS average_amount,
                   MIN(CAST(created_at AS DATE)) AS first_record_date,
                   MAX(CAST(created_at AS DATE)) AS last_record_date
            FROM gold_silver_erp_crm
            GROUP BY vendor_code, vendor, entity_type, status
        """)
        gold.execute("""
            CREATE VIEW gold_daily_activity AS
            SELECT CAST(created_at AS DATE) AS activity_date,
                   source_system, entity_type, COUNT(*) AS record_count,
                   ROUND(SUM(amount), 2) AS total_amount
            FROM gold_silver_erp_crm
            GROUP BY CAST(created_at AS DATE), source_system, entity_type
        """)
        gold.execute("""
            CREATE VIEW gold_data_quality_summary AS
            SELECT 'silver_valid_records' AS metric, COUNT(*)::BIGINT AS metric_value
            FROM gold_silver_erp_crm
            UNION ALL
            SELECT 'records_with_redacted_email', COUNT(*)::BIGINT
            FROM gold_silver_erp_crm WHERE email = '[REDACTED_EMAIL]'
            UNION ALL
            SELECT 'records_with_redacted_ssn', COUNT(*)::BIGINT
            FROM gold_silver_erp_crm WHERE ssn = '[REDACTED_SSN]'
        """)
        gold.execute("DETACH silver_source")
    print(f"Gold views created in {GOLD_DB}; Silver contains {silver_rows} valid rows.")


def chunk_point_id(doc: dict[str, Any]) -> str:
    # One fixed ID per PDF piece, made from the file hash, page and piece number.
    # The same piece always gets the same ID, so uploading it again updates it.
    point_hash = hashlib.sha256(
        f"{doc['source_hash']}:{doc['page_number']}:{doc['chunk_number']}".encode("utf-8")
    ).hexdigest()[:32]
    return str(uuid.UUID(hex=point_hash))


def ensure_collection(client: QdrantClient) -> None:
    existing = {item.name for item in client.get_collections().collections}
    if COLLECTION in existing:
        client.delete_collection(COLLECTION)
    client.create_collection(
        collection_name=COLLECTION,
        vectors_config={"dense": models.VectorParams(size=DENSE_DIMENSION, distance=models.Distance.COSINE)},
        sparse_vectors_config={"sparse": models.SparseVectorParams(index=models.SparseIndexParams(on_disk=False))},
    )


def ensure_collection_keep(client: QdrantClient) -> None:
    # Make the collection only if it is missing. Do not delete it.
    # This is what makes a second run safe: old points stay put.
    existing = {item.name for item in client.get_collections().collections}
    if COLLECTION in existing:
        return
    client.create_collection(
        collection_name=COLLECTION,
        vectors_config={"dense": models.VectorParams(size=DENSE_DIMENSION, distance=models.Distance.COSINE)},
        sparse_vectors_config={"sparse": models.SparseVectorParams(index=models.SparseIndexParams(on_disk=False))},
    )


def index_new_pdfs(skip_hashes: set[str] | None = None) -> int:
    # Index only PDFs we have not loaded before. Return how many chunks we saved.
    # If the collection is gone, index everything again, because the old points are gone too.
    if not BRONZE_MANIFEST.exists():
        raise FileNotFoundError(f"Bronze manifest not found: {BRONZE_MANIFEST}; run pipeline/bronze_ingest.py first")
    import json

    skip = set(skip_hashes) if skip_hashes else set()
    manifest_rows = [json.loads(line) for line in BRONZE_MANIFEST.read_text(encoding="utf-8").splitlines() if line.strip()]
    pdf_rows = [row for row in manifest_rows if row.get("source_type") == "pdf"]
    if not pdf_rows:
        raise FileNotFoundError("Bronze manifest contains no PDF documents; run generate_data.py and pipeline/bronze_ingest.py first")
    client = connect_qdrant()
    try:
        existing = {item.name for item in client.get_collections().collections}
        if COLLECTION not in existing:
            new_rows = pdf_rows
        else:
            new_rows = [row for row in pdf_rows if row.get("source_hash") not in skip]
        if not new_rows:
            print("No new PDF files to index, Qdrant count stays the same.")
            return 0
        docs: list[dict[str, Any]] = []
        for row in new_rows:
            pdf_path = ROOT / row["bronze_file"]
            if pdf_path.exists():
                for chunk in document_chunks(pdf_path):
                    chunk["source_hash"] = row["source_hash"]
                    docs.append(chunk)
        if not docs:
            raise ValueError("New PDF files were present but produced no text chunks")
        dense_vectors = embed_chunks([doc["text"] for doc in docs])
        ensure_collection_keep(client)
        points = []
        for doc, dense in zip(docs, dense_vectors, strict=True):
            points.append(models.PointStruct(
                id=chunk_point_id(doc),
                vector={"dense": dense, "sparse": sparse_vector(doc["text"])},
                payload={
                    "text": doc["text"],
                    "source_file": doc["source_file"],
                    "source_hash": doc["source_hash"],
                    "page_number": doc["page_number"],
                    "chunk_number": doc["chunk_number"],
                    "table_count_on_page": doc["table_count_on_page"],
                    "document_type": "vendor_invoice_contract",
                    "embedding_model": EMBEDDING_MODEL if os.getenv("OPENAI_API_KEY", "").strip() else "local_feature_hashing",
                },
            ))
        client.upload_points(collection_name=COLLECTION, points=points, batch_size=64, wait=True)
        print(f"Indexed {len(points)} new hybrid PDF chunks into Qdrant collection '{COLLECTION}'.")
        return len(points)
    finally:
        client.close()


def connect_qdrant() -> QdrantClient:
    # Send the Cloud API key when it is set, or Cloud says no and we fall back to local.
    remote = None
    try:
        api_key = os.getenv("QDRANT_API_KEY", "").strip() or None
        remote = QdrantClient(url=QDRANT_URL, api_key=api_key, timeout=5)
        remote.get_collections()
        print(f"Using Qdrant server at {QDRANT_URL}.")
        return remote
    except Exception:
        if remote is not None:
            remote.close()
        QDRANT_LOCAL_PATH.parent.mkdir(parents=True, exist_ok=True)
        print(f"Qdrant server is unavailable; using persistent embedded storage at {QDRANT_LOCAL_PATH}.")
        return QdrantClient(path=str(QDRANT_LOCAL_PATH))


def index_pdfs() -> None:
    if not BRONZE_MANIFEST.exists():
        raise FileNotFoundError(f"Bronze manifest not found: {BRONZE_MANIFEST}; run pipeline/bronze_ingest.py first")
    import json

    manifest_rows = [json.loads(line) for line in BRONZE_MANIFEST.read_text(encoding="utf-8").splitlines() if line.strip()]
    pdf_rows = [row for row in manifest_rows if row.get("source_type") == "pdf"]
    if not pdf_rows:
        raise FileNotFoundError("Bronze manifest contains no PDF documents; run generate_data.py and pipeline/bronze_ingest.py first")
    docs: list[dict[str, Any]] = []
    for row in pdf_rows:
        pdf_path = ROOT / row["bronze_file"]
        if pdf_path.exists():
            for chunk in document_chunks(pdf_path):
                chunk["source_hash"] = row["source_hash"]
                docs.append(chunk)
    if not docs:
        raise ValueError("PDF files were present in the manifest but produced no text chunks")

    dense_vectors = embed_chunks([doc["text"] for doc in docs])
    client = connect_qdrant()
    try:
        ensure_collection(client)
        points = []
        for doc, dense in zip(docs, dense_vectors, strict=True):
            points.append(models.PointStruct(
                id=chunk_point_id(doc),
                vector={"dense": dense, "sparse": sparse_vector(doc["text"])},
                payload={
                    "text": doc["text"],
                    "source_file": doc["source_file"],
                    "source_hash": doc["source_hash"],
                    "page_number": doc["page_number"],
                    "chunk_number": doc["chunk_number"],
                    "table_count_on_page": doc["table_count_on_page"],
                    "document_type": "vendor_invoice_contract",
                    "embedding_model": EMBEDDING_MODEL if os.getenv("OPENAI_API_KEY", "").strip() else "local_feature_hashing",
                },
            ))
        client.upload_points(collection_name=COLLECTION, points=points, batch_size=64, wait=True)
        print(f"Indexed {len(points)} hybrid PDF chunks into Qdrant collection '{COLLECTION}' at {QDRANT_URL}.")
    finally:
        client.close()


def main() -> None:
    make_gold_views()
    index_pdfs()


if __name__ == "__main__":
    main()
