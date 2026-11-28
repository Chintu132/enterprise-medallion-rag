#!/usr/bin/env python3
"""Streamlit dashboard for pipeline health and the governed hybrid RAG endpoint."""

from __future__ import annotations

import os
from pathlib import Path

import requests
import streamlit as st
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")

st.set_page_config(page_title="Enterprise Medallion RAG", page_icon="📚", layout="wide")
st.title("Enterprise Medallion-to-RAG Pipeline")
st.caption("Pipeline health, PII governance, hybrid document retrieval, and per-query usage.")


def get_metrics() -> dict:
    response = requests.get(f"{API_BASE_URL}/metrics", timeout=5)
    response.raise_for_status()
    return response.json()


left, right = st.columns([4, 1])
with right:
    refresh = st.button("Refresh metrics", use_container_width=True)

try:
    metrics = get_metrics()
    st.session_state["pipeline_metrics"] = metrics
    st.success(f"API connected · Qdrant collection: {metrics['qdrant_collection']}")
except requests.RequestException as error:
    metrics = st.session_state.get("pipeline_metrics", {})
    st.error(f"Could not reach the API at {API_BASE_URL}. Start it with `uvicorn api.main:app --reload`. Details: {error}")

st.subheader("Pipeline health")
health_columns = st.columns(5)
health_values = [
    ("Bronze JSON rows", metrics.get("bronze_json_rows", 0)),
    ("Bronze PDF files", metrics.get("bronze_pdf_documents", 0)),
    ("Silver governed rows", metrics.get("silver_erp_crm_rows", 0)),
    ("Gold rows", metrics.get("gold_silver_erp_crm_rows", 0)),
    ("DLQ records", metrics.get("dlq_rows", 0)),
]
for column, (label, value) in zip(health_columns, health_values):
    column.metric(label, f"{value:,}")

gold_left, gold_right = st.columns(2)
gold_left.metric("Gold vendor-spend groups", f"{metrics.get('gold_vendor_spend_rows', 0):,}")
gold_right.metric("Gold daily-activity groups", f"{metrics.get('gold_daily_activity_rows', 0):,}")

if metrics.get("dlq_rows", 0):
    st.warning("Some Bronze records failed the Silver Pydantic contract and were routed to the redacted DLQ.")
elif "dlq_rows" in metrics:
    st.info("No invalid Silver records are currently in the DLQ.")

st.divider()
st.subheader("Ask the vendor documents")
st.write("Search combines dense semantic vectors and sparse keyword vectors from the Gold Qdrant collection.")
with st.form("rag_query_form"):
    user_query = st.text_input("Question", placeholder="What are the payment terms and invoice matching requirements?")
    top_k = st.slider("Source chunks", min_value=1, max_value=10, value=5)
    submitted = st.form_submit_button("Search and answer", type="primary")

if submitted:
    if len(user_query.strip()) < 3:
        st.warning("Enter a question with at least three characters.")
    else:
        try:
            with st.spinner("Searching Gold and preparing an evidence-grounded answer…"):
                response = requests.post(
                    f"{API_BASE_URL}/query",
                    json={"query": user_query, "top_k": top_k},
                    timeout=120,
                )
            response.raise_for_status()
            result = response.json()
            st.session_state["last_rag_result"] = result
        except requests.RequestException as error:
            details = error.response.text if error.response is not None else str(error)
            st.error(f"Query failed: {details}")

result = st.session_state.get("last_rag_result")
if result:
    st.markdown("### Answer")
    st.markdown(result["answer"])
    detail_columns = st.columns(4)
    detail_columns[0].metric("Latency", f"{result['latency_ms']:.2f} ms")
    detail_columns[1].metric("Estimated API cost", f"${result['estimated_cost_usd']:.8f}")
    detail_columns[2].metric("Prompt tokens", f"{result['input_tokens']:,}")
    detail_columns[3].metric("Output tokens", f"{result['output_tokens']:,}")
    st.caption(
        f"Embedding tokens: {result['embedding_tokens']:,} · Model: {result['model']} · "
        "Cost is based on API token usage and configured model rates; the local fallback has zero API cost."
    )
    st.markdown("### Retrieved Gold source chunks")
    if not result["sources"]:
        st.info("No source chunks were retrieved. The answer should be treated as unsupported.")
    for source_index, source in enumerate(result["sources"], start=1):
        title = f"{source_index}. {source['source_file']} · page {source['page_number']} · chunk {source['chunk_number']} · RRF score {source['score']:.4f}"
        with st.expander(title, expanded=source_index == 1):
            st.write(source["text"])
