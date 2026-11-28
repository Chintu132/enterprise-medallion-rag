#!/usr/bin/env python3
"""Run a fixed 15-question RAGAS evaluation against the Gold Qdrant index."""

from __future__ import annotations

import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from datasets import Dataset
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from ragas import evaluate
from ragas.cost import get_token_usage_for_openai
from ragas.metrics import Faithfulness, LLMContextPrecisionWithReference

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.main import (
    CHAT_MODEL,
    EMBEDDING_COST_PER_1M,
    INPUT_COST_PER_1M,
    OUTPUT_COST_PER_1M,
    generate_answer,
    search_gold,
)


REPORT_PATH = ROOT / "EVAL_REPORT.md"
load_dotenv(ROOT / ".env")

EVALUATION_CASES: list[dict[str, str]] = [
    {
        "question": "What payment terms are shown on the vendor agreements?",
        "reference": "The vendor agreements state that payment is due within 30 calendar days after receipt of a correct invoice, with Net 30 terms.",
    },
    {
        "question": "Which purchase order identifier should appear on invoice correspondence?",
        "reference": "The agreement says invoice correspondence should reference the invoice number and the purchase order.",
    },
    {
        "question": "What is required before an invoice is approved for payment?",
        "reference": "Operations should validate received quantities and Accounts Payable should reconcile the invoice against the approved purchase order and receiving record.",
    },
    {
        "question": "How are disputed invoice line items handled?",
        "reference": "Disputed line items may be held while the parties reconcile quantity, receipt, and pricing records.",
    },
    {
        "question": "What evidence is retained for purchase order matching?",
        "reference": "The purchase order number is retained as evidence for the order match, and invoice lines must match the approved order.",
    },
    {
        "question": "What is the agreement's policy for delivery delays?",
        "reference": "The vendor must notify the customer of material delivery delays within two business days.",
    },
    {
        "question": "Who confirms delivered quantities before payment release?",
        "reference": "Operations confirms the quantities against the receiving record before payment release.",
    },
    {
        "question": "What approval is required to change contract rates or scope?",
        "reference": "A change to scope, rates, delivery windows, or renewal dates requires written approval from an authorized customer representative.",
    },
    {
        "question": "What must the vendor include on invoice correspondence?",
        "reference": "The vendor must include the invoice number and purchase order on invoice correspondence.",
    },
    {
        "question": "How long does the agreement allow for payment after a correct invoice arrives?",
        "reference": "Payment is due within 30 calendar days after receipt of a correct invoice.",
    },
    {
        "question": "What is the stated data access safeguard?",
        "reference": "Business data should be shared only with authorized staff, and an access review log is retained.",
    },
    {
        "question": "What should happen before a tax amount is accepted?",
        "reference": "Tax is reviewed using the applicable jurisdiction and recorded as estimated tax on the invoice.",
    },
    {
        "question": "What records should the organization retain?",
        "reference": "The agreement and invoice should be retained in the records repository according to policy.",
    },
    {
        "question": "What are the main delivery and acceptance milestones?",
        "reference": "The schedule includes order confirmation, shipment or service start, receipt validation, and invoice reconciliation.",
    },
    {
        "question": "What must be checked when reconciling a vendor invoice?",
        "reference": "The customer checks invoice quantities, service hours, and contract rates against the purchase order and receiving records.",
    },
]


def value_from_row(row: Any, key: str) -> float | None:
    try:
        value = row[key]
    except (KeyError, TypeError, IndexError):
        return None
    if value is None:
        return None
    try:
        numeric = float(value)
        return numeric if numeric == numeric else None
    except (TypeError, ValueError):
        return None


def main() -> None:
    if not os.getenv("OPENAI_API_KEY", "").strip():
        raise RuntimeError("RAGAS evaluation requires OPENAI_API_KEY. Copy .env.example to .env and set the key.")

    answers: list[str] = []
    contexts: list[list[str]] = []
    timings: list[float] = []
    query_costs: list[float] = []
    query_tokens: list[dict[str, int]] = []
    source_labels: list[str] = []

    for case in EVALUATION_CASES:
        started = time.perf_counter()
        hits, embedding_tokens = search_gold(case["question"], top_k=5)
        answer, input_tokens, output_tokens, chat_cost = generate_answer(case["question"], hits)
        elapsed = (time.perf_counter() - started) * 1_000
        embedding_cost = embedding_tokens * EMBEDDING_COST_PER_1M / 1_000_000
        answers.append(answer)
        contexts.append([hit["text"] for hit in hits])
        timings.append(elapsed)
        query_costs.append(chat_cost + embedding_cost)
        query_tokens.append({
            "embedding": embedding_tokens,
            "input": input_tokens,
            "output": output_tokens,
        })
        source_labels.append(", ".join(f"{hit['source_file']} p.{hit['page_number']}" for hit in hits) or "No source retrieved")

    dataset = Dataset.from_dict({
        "user_input": [case["question"] for case in EVALUATION_CASES],
        "response": answers,
        "retrieved_contexts": contexts,
        "reference": [case["reference"] for case in EVALUATION_CASES],
    })
    evaluator = ChatOpenAI(model=os.getenv("RAGAS_MODEL", CHAT_MODEL), temperature=0)
    ragas_started = time.perf_counter()
    result = evaluate(
        dataset,
        metrics=[Faithfulness(), LLMContextPrecisionWithReference()],
        llm=evaluator,
        token_usage_parser=get_token_usage_for_openai,
        raise_exceptions=True,
        show_progress=True,
    )
    ragas_latency = time.perf_counter() - ragas_started
    table = result.to_pandas()

    faithfulness_scores = [value_from_row(row, "faithfulness") for _, row in table.iterrows()]
    precision_scores = [value_from_row(row, "llm_context_precision_with_reference") for _, row in table.iterrows()]
    if all(score is None for score in precision_scores):
        precision_scores = [value_from_row(row, "context_precision") for _, row in table.iterrows()]

    try:
        ragas_usage = result.total_tokens()
        eval_input_tokens = int(ragas_usage.input_tokens)
        eval_output_tokens = int(ragas_usage.output_tokens)
    except (AttributeError, TypeError, ValueError):
        eval_input_tokens = 0
        eval_output_tokens = 0
    eval_cost = (eval_input_tokens * INPUT_COST_PER_1M + eval_output_tokens * OUTPUT_COST_PER_1M) / 1_000_000

    report_lines = [
        "# RAGAS Evaluation Report",
        "",
        f"- **Run time (UTC):** {datetime.now(timezone.utc).isoformat()}",
        f"- **Questions evaluated:** {len(EVALUATION_CASES)}",
        f"- **Qdrant collection:** `{os.getenv('QDRANT_COLLECTION', 'enterprise_documents')}`",
        f"- **Answer model:** `{CHAT_MODEL}`",
        f"- **RAGAS evaluator:** `{os.getenv('RAGAS_MODEL', CHAT_MODEL)}`",
        f"- **Mean query latency:** {statistics.mean(timings):.2f} ms",
        f"- **Median query latency:** {statistics.median(timings):.2f} ms",
        f"- **RAGAS scoring latency:** {ragas_latency:.2f} seconds",
        f"- **Mean faithfulness:** {statistics.mean([x for x in faithfulness_scores if x is not None]):.4f}" if any(x is not None for x in faithfulness_scores) else "- **Mean faithfulness:** unavailable",
        f"- **Mean context precision:** {statistics.mean([x for x in precision_scores if x is not None]):.4f}" if any(x is not None for x in precision_scores) else "- **Mean context precision:** unavailable",
        f"- **Query generation and embedding cost:** ${sum(query_costs):.8f}",
        f"- **RAGAS evaluation tokens:** {eval_input_tokens:,} input + {eval_output_tokens:,} output",
        f"- **Estimated RAGAS evaluator cost:** ${eval_cost:.8f}",
        f"- **Total estimated API cost:** ${sum(query_costs) + eval_cost:.8f}",
        "",
        "Cost is calculated from API-reported generation and RAGAS evaluator token counts using the rates in `.env`; update those rates when model pricing changes. Local feature-hashing embeddings are not used in evaluation because RAGAS requires an OpenAI key.",
        "",
        "## Per-question results",
        "",
        "| # | Question | Faithfulness | Context precision | Query latency (ms) | Embedding/input/output tokens | Query cost (USD) | Retrieved sources |",
        "|---:|---|---:|---:|---:|---|---:|---|",
    ]
    for index, case in enumerate(EVALUATION_CASES):
        faith = faithfulness_scores[index] if index < len(faithfulness_scores) else None
        precision = precision_scores[index] if index < len(precision_scores) else None
        token_counts = query_tokens[index]
        escaped_question = case["question"].replace("|", "\\|")
        escaped_sources = source_labels[index].replace("|", "\\|")
        faith_text = "N/A" if faith is None else f"{faith:.4f}"
        precision_text = "N/A" if precision is None else f"{precision:.4f}"
        report_lines.append(
            f"| {index + 1} | {escaped_question} | {faith_text} | "
            f"{precision_text} | {timings[index]:.2f} | "
            f"{token_counts['embedding']}/{token_counts['input']}/{token_counts['output']} | "
            f"${query_costs[index]:.8f} | {escaped_sources} |"
        )
    report_lines.extend(["", "## Generated answers", ""])
    for index, case in enumerate(EVALUATION_CASES):
        report_lines.extend([
            f"### {index + 1}. {case['question']}",
            "",
            answers[index].replace("\n", " "),
            "",
            f"**Reference:** {case['reference']}",
            "",
        ])

    REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")
    print(f"Wrote RAGAS results for {len(EVALUATION_CASES)} questions to {REPORT_PATH}")


if __name__ == "__main__":
    main()
