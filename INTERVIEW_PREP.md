# Interview Prep: Enterprise Medallion-to-RAG Pipeline

## Plain-English data flow

1. **Create sample source data.** `generate_data.py` writes 50 fictional ERP/CRM records with deliberate schema problems and fake PII. It also creates eight multi-page vendor invoice and agreement PDFs containing line-item and control tables.
2. **Land a faithful Bronze copy.** `pipeline/bronze_ingest.py` reads each JSON object, hashes each source file with SHA-256, stamps the ingestion time, and writes normalized JSONL. It copies PDFs into a content-addressed Bronze file area and records them in a manifest. Bronze preserves the source representation so a later stage can be replayed.
3. **Enforce contracts and governance in Silver.** `pipeline/silver_govern.py` validates structured records with a Pydantic contract. Invalid records and validation details go to the DLQ after redaction. Valid records are written to DuckDB table `silver_erp_crm`; customer name, email, SSN, and detected email/SSN strings in notes are redacted before storage.
4. **Publish Gold analytics.** `pipeline/gold_index.py` copies Silver into `gold_silver_erp_crm` and creates vendor-spend, daily-activity, and data-quality views in `data/gold/gold.duckdb`.
5. **Prepare documents for RAG.** The same Gold build extracts page text and detectable PDF tables, redacts email/SSN/phone patterns, chunks the text with overlap, and indexes it into Qdrant collection `enterprise_documents`. Each point has a dense vector, a sparse keyword vector, and source hash/file/page metadata.
6. **Serve and measure.** FastAPI fuses dense and sparse Qdrant retrieval with reciprocal rank fusion, answers from retrieved chunks, and reports latency and token-based estimated cost. `/metrics` reads the Bronze, Silver, Gold, and DLQ counts. Streamlit displays health, answers, sources, latency, and cost. The RAGAS script evaluates 15 fixed questions with Faithfulness and Context Precision, and writes `EVAL_REPORT.md`.

## Five production failure modes and fixes

| Failure mode | Why it matters | Production response |
|---|---|---|
| Source schema drifts or records are malformed | Silent type coercion can corrupt amounts, dates, or entity meaning | Version data contracts, validate before transformation, attach source file/hash and field-level errors to quarantined records, alert on error-rate thresholds, and replay after a contract fix |
| PII survives in a downstream field or document chunk | A redacted top-level field does not guarantee that notes, PDF text, logs, or vector metadata are safe | Use centralized classification and DLP rules, redact before indexing, deny sensitive attributes by default, scan payloads, restrict raw-zone access, and audit access to raw data |
| Bronze or Silver reruns duplicate or partially replace data | Retries can produce inflated counts or inconsistent tables | Use content hashes and stable IDs for idempotency, write to a run-specific staging area, validate counts, then atomically publish or swap the completed output |
| Qdrant is unavailable, its collection schema changes, or embeddings change dimension | Queries may fail or mix incompatible vector spaces | Health-check the collection, pin embedding model and vector dimensions in index metadata, rebuild into a versioned collection, compare retrieval quality, and switch an alias only after validation |
| Retrieval returns plausible but irrelevant chunks or the model invents details | A fluent answer can be wrong even when the API is healthy | Use hybrid retrieval, ground answers only in returned evidence, cite source/page, abstain when evidence is insufficient, track RAGAS and business-specific metrics, and review failures before changing chunking or ranking |

## Five tough interview questions and senior-level answers

### 1. Why do you keep an immutable Bronze copy if Silver is already validated?

Bronze is the replay and audit boundary. It preserves what the source actually sent, along with its hash and ingestion time. If a contract changes or a transformation bug is discovered, I can reprocess the same source deterministically instead of requesting a new export. Silver is a governed interpretation of that source, so it should be replaceable without losing lineage. In production I would use append-only object storage, run IDs, retention controls, and a manifest that records source version, schema version, and processing status.

### 2. How do you make PII protection reliable across structured records and PDFs?

I treat PII control as a data-flow policy, not a single regex. The demo shows explicit field redaction plus pattern scanning for email, SSN, and phone strings before Silver, DLQ, and vector indexing. A production design would add data classification, deterministic tokenization or approved masking for joinable identifiers, document OCR coverage, DLP scanning, metadata allowlists, restricted raw-zone permissions, encryption, audit trails, and tests that assert sensitive patterns are absent from every downstream sink. Regex is useful as a defense layer, but not as a complete detector.

### 3. Why combine dense and sparse retrieval? How would you prove the combination helps?

Dense vectors find semantic matches when wording differs; sparse term vectors preserve exact matches for invoice IDs, vendor codes, and phrases such as “Net 30.” Reciprocal rank fusion combines rankings without assuming the two score scales are comparable. I would compare dense-only, sparse-only, and fused results on a held-out query set with known relevant chunks. I would track Context Precision, recall at k, latency, and cost, segment by query type, and tune chunk length, overlap, prefetch depth, and fusion strategy against the held-out set rather than optimizing on examples used to build it.

### 4. How would you make this pipeline safe to retry and operate at larger volume?

I would make each stage idempotent using source hashes and stable record/document IDs. A run would write to a staging location, track per-file status, counts, schema version, and errors, and publish only after all required checks pass. Retry policy would distinguish transient errors from poison records; poison records go to the DLQ with a replay path. I would add orchestration dependencies, bounded concurrency, back-pressure, freshness and volume SLAs, structured logs, traces, alerts, and a reconciliation step comparing source counts to accepted plus quarantined counts. For vector rebuilds I would create a new versioned collection and atomically move traffic after validation.

### 5. RAGAS reports high Faithfulness but users say answers are incomplete. What do you investigate?

Faithfulness only indicates whether generated claims are supported by retrieved context; it does not prove that retrieval found every needed fact or that the answer fully addressed the question. I would inspect Context Precision and add retrieval recall and answer completeness/quality measures. Then I would review misses by query type, source page, and rank; verify PDF table extraction; inspect chunk boundaries and overlap; check exact identifier handling; and compare dense, sparse, and fused candidates. I would add reference answers and relevant document IDs, separate development and held-out evaluation sets, and test any retrieval changes against both quality and latency/cost before deployment.
