# Enterprise Medallion-to-RAG Pipeline

A runnable portfolio project that ingests intentionally messy ERP/CRM records and synthetic multi-page vendor PDFs, validates contracts, redacts PII, publishes DuckDB Gold views, and indexes governed PDF chunks into Qdrant for hybrid retrieval. It includes a FastAPI query service, Streamlit dashboard, and a 15-question RAGAS evaluation.

## Evaluation Results (RAGAS)
- **Questions evaluated:** 15, model gpt-4o-mini
- **Mean faithfulness:** 0.8398
- **Mean context precision:** 0.9596
- **Mean query latency:** 7,102.51 ms; median 6,702.28 ms
- **Total estimated API cost:** $0.0268
Source: `EVAL_REPORT.md`.

## Architecture

```mermaid
flowchart LR
    A["Synthetic ERP CRM JSON and vendor PDFs"] --> B["Bronze files, timestamps, hashes"]
    B --> C["Pydantic contracts, PII redaction, DLQ"]
    C --> D["Silver DuckDB: silver_erp_crm"]
    D --> E["Gold DuckDB: gold views"]
    B --> F["PDF extraction and chunking"]
    F --> G["Qdrant: enterprise_documents"]
    E --> H["FastAPI metrics"]
    G --> I["Hybrid RAG query API"]
    I --> J["Streamlit dashboard"]
    I --> K["RAGAS Faithfulness and Context Precision"]
```

Dense semantic vectors and sparse keyword vectors are fused with reciprocal rank fusion (RRF). OpenAI embeddings and answer generation are used when `OPENAI_API_KEY` is configured. Without a key, indexing and the API use deterministic local feature-hashing vectors, and the API returns a source extractive fallback. If the Qdrant server is unavailable, indexing and the API use the same persistent embedded Qdrant path configured by `QDRANT_LOCAL_PATH`. The RAGAS evaluation requires an OpenAI key.

## Requirements

- Python 3.11 or newer
- Docker Engine with the Docker Compose plugin
- An OpenAI API key for generated answers and RAGAS scores; local vector fallback works without it

## Exact end-to-end commands

Run from the repository root:

```bash
chmod +x setup.sh generate_data.py pipeline/bronze_ingest.py pipeline/silver_govern.py pipeline/gold_index.py eval/run_ragas.py
./setup.sh
cp .env.example .env
```

Edit `.env` and set `OPENAI_API_KEY` to enable OpenAI generation and evaluation. Model names and per-million-token prices are configurable there. The rates in `.env.example` are default estimates and should be updated if the provider changes them.

Generate the raw sample data and start local Qdrant when Docker is available:

```bash
.venv/bin/python generate_data.py
docker compose up -d qdrant
```

Build the layers in order:

```bash
.venv/bin/python pipeline/bronze_ingest.py
.venv/bin/python pipeline/silver_govern.py
.venv/bin/python pipeline/gold_index.py
```

Start the API in one terminal:

```bash
.venv/bin/uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
```

Start the Streamlit dashboard in another terminal:

```bash
.venv/bin/streamlit run ui/app.py
```

Run the evaluation after indexing, with `OPENAI_API_KEY` set in `.env`:

```bash
.venv/bin/python eval/run_ragas.py
```

The script writes `EVAL_REPORT.md` at the project root. For direct checks, open `http://localhost:8000/docs`, call `GET http://localhost:8000/metrics`, and submit a JSON body such as `{"query":"What are the vendor payment terms?","top_k":5}` to `POST http://localhost:8000/query`.

## Windows PowerShell setup

On Windows, extract the project folder, open PowerShell in that folder, and run:

```powershell
.\setup.ps1
Copy-Item .env.example .env
notepad .env
.\.venv\Scripts\python.exe pipeline\gold_index.py
.\.venv\Scripts\python.exe eval\run_ragas.py
```

Set `OPENAI_API_KEY` in `.env` before indexing if you want OpenAI embeddings and before evaluation because RAGAS uses OpenAI. The archive includes generated sample data and database files, so there is no need to rerun the generator and Bronze/Silver stages unless you want a fresh dataset. For the API and dashboard, use two PowerShell windows in the project folder:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

```powershell
.\.venv\Scripts\python.exe -m streamlit run ui\app.py
```

## Data contracts and governance behavior

- The generator writes 50 ERP/CRM objects to `data/raw/erp_crm_records.json`, including 10 intentional contract failures and synthetic emails/SSNs.
- It writes eight two-page synthetic vendor invoice/agreement PDFs with item, schedule, control, and approval tables.
- Bronze stores source hashes, ingestion timestamps, JSON rows in `data/bronze/erp_crm_records.jsonl`, PDF copies in `data/bronze/files/`, and `data/bronze/bronze_manifest.jsonl`.
- Silver validates each object against `ErpCrmRecord`. Valid rows are stored in `data/silver/silver.duckdb`, table `silver_erp_crm`. Invalid records and their validation errors are redacted and stored in `dlq/invalid_records.jsonl`.
- Gold materializes the governed rows to `gold_silver_erp_crm` in `data/gold/gold.duckdb`, with views `gold_vendor_spend`, `gold_daily_activity`, and `gold_data_quality_summary`.
- PDF chunks are PII-redacted before indexing into Qdrant collection `enterprise_documents`, with dense vector name `dense`, sparse vector name `sparse`, and source/page/table metadata.

The generator uses fictional details. Raw Bronze intentionally retains source PII to demonstrate a restricted landing zone; the Silver table, DLQ, and Qdrant payloads redact customer identifiers and detected contact information.

## Microsoft Fabric and AWS service mapping

| Portfolio component | Microsoft Fabric / OneLake mapping | AWS Glue / Lambda / S3 mapping |
|---|---|---|
| `data/raw` inputs | OneLake landing zone in a Lakehouse Files area; source documents and JSON delivered to the lakehouse | Versioned S3 raw prefix such as `raw/erp-crm/` and `raw/vendor-documents/` |
| Bronze ingestion and manifest | Fabric Data Factory pipeline or notebook; retain immutable source files and a Delta ingestion manifest in OneLake | S3 event notification triggers Lambda for small objects or Glue workflows/jobs for batches; write hashes and ingestion metadata to a Bronze S3 prefix and catalog table |
| Pydantic contract and DLQ | Fabric notebook validation step; invalid rows written to a quarantined OneLake folder or Delta DLQ table | Glue job validates records; invalid payloads go to a dedicated S3 DLQ prefix and can be signaled with SQS |
| Silver `silver_erp_crm` | Delta table in OneLake with schema enforcement, quality rules, and governed/redacted columns | Glue Catalog table backed by Parquet in an S3 Silver prefix, with Glue Data Quality rules |
| Gold DuckDB views | Fabric Warehouse or Lakehouse Gold Delta tables and semantic model | Glue ETL publishes curated Gold tables to S3/Glue Catalog; Athena or Redshift provides queryable views |
| PDF extraction and vector index | Fabric notebook parses PDFs from OneLake; managed Azure AI Search or a hosted vector database replaces local Qdrant | Lambda for light document extraction or Glue for batch PDF processing, writing chunks to S3; Amazon OpenSearch Serverless or a hosted Qdrant replaces local Qdrant |
| FastAPI and Streamlit | Azure Container Apps or App Service; Fabric REST endpoint or model-serving layer for production | ECS/Fargate or Lambda behind API Gateway for FastAPI; Streamlit on ECS/App Runner |
| RAGAS evaluation | Scheduled Fabric notebook or Data Factory pipeline; persist evaluation runs to OneLake | Scheduled Glue job or Step Functions/Lambda workflow; persist reports and metrics in S3/CloudWatch |

The local DuckDB/Qdrant setup demonstrates the data and retrieval contracts without requiring cloud accounts. A production deployment would replace local files and services with managed storage, orchestration, secrets, identity, monitoring, and access controls while preserving the same layer boundaries and payload contracts.
