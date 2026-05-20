"""Golden-question retrieval evaluation for the Billing KB."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

import yaml

from app.domain_knowledge.billing_knowledge.ask_billing_kb import (
    FORBIDDEN_TERMS,
    BillingSearchHit,
    format_excerpt,
    search_billing_kb,
)
from app.domain_knowledge.billing_knowledge.ingest_billing_knowledge import (
    BILLING_COLLECTION,
    BILLING_DATASET,
)


DEFAULT_GOLDEN_PATH = Path(__file__).parent / "evals" / "golden_questions.yaml"


def _source_blob(hit: BillingSearchHit) -> str:
    values = [hit.text, hit.source_hint or "", json.dumps(hit.raw, default=str)]
    return "\n".join(values)


def _has_expected_source(hit: BillingSearchHit, expected_sources: list[str]) -> bool:
    blob = _source_blob(hit)
    return any(source in blob for source in expected_sources)


def _forbidden_hits(text: str) -> list[str]:
    lowered = text.lower()
    hits = []
    for term in FORBIDDEN_TERMS:
        if term.lower() in lowered:
            hits.append(term)
    return hits


async def evaluate(
    *,
    golden_path: Path,
    top_k: int,
    dataset_name: str,
    collection_namespace: str,
    vector_db_url: str | None = None,
    vector_db_path: str | None = None,
) -> dict[str, Any]:
    questions = yaml.safe_load(golden_path.read_text(encoding="utf-8"))
    if not isinstance(questions, list):
        raise ValueError(f"Expected a list of questions in {golden_path}")

    rows: list[dict[str, Any]] = []
    for item in questions:
        question_id = item["id"]
        question = item["question"]
        expected_sources = list(item.get("expected_sources") or [])

        hits = await search_billing_kb(
            question,
            top_k=top_k,
            dataset_name=dataset_name,
            collection_namespace=collection_namespace,
            vector_db_url=vector_db_url,
            vector_db_path=vector_db_path,
        )

        top5_hit = any(_has_expected_source(hit, expected_sources) for hit in hits[:5])
        top10_hit = any(_has_expected_source(hit, expected_sources) for hit in hits[:10])
        forbidden = sorted({term for hit in hits for term in _forbidden_hits(hit.text)})

        rows.append(
            {
                "id": question_id,
                "question": question,
                "expected_sources": expected_sources,
                "result_count": len(hits),
                "top_5_expected_source_hit": top5_hit,
                "top_10_expected_source_hit": top10_hit,
                "forbidden_term_hits": forbidden,
                "retrieved": [
                    {
                        "rank": hit.rank,
                        "score": hit.score,
                        "source_hint": hit.source_hint,
                        "excerpt": format_excerpt(hit.text, max_chars=500),
                    }
                    for hit in hits
                ],
            }
        )

    total = len(rows)
    empty_count = sum(1 for row in rows if row["result_count"] == 0)
    top5_count = sum(1 for row in rows if row["top_5_expected_source_hit"])
    top10_count = sum(1 for row in rows if row["top_10_expected_source_hit"])
    forbidden_count = sum(1 for row in rows if row["forbidden_term_hits"])
    average_result_count = (
        sum(row["result_count"] for row in rows) / total if total else 0
    )

    return {
        "dataset_name": dataset_name,
        "collection_namespace": collection_namespace,
        "top_k": top_k,
        "question_count": total,
        "top_5_expected_source_hit_rate": top5_count / total if total else 0,
        "top_10_expected_source_hit_rate": top10_count / total if total else 0,
        "empty_result_count": empty_count,
        "forbidden_question_count": forbidden_count,
        "average_result_count": average_result_count,
        "rows": rows,
    }


def print_summary(report: dict[str, Any]) -> None:
    print(
        "id                                  results  top5  top10  forbidden"
    )
    print("-" * 72)
    for row in report["rows"]:
        forbidden = ",".join(row["forbidden_term_hits"]) or "-"
        print(
            f"{row['id']:<35} "
            f"{row['result_count']:>7}  "
            f"{'Y' if row['top_5_expected_source_hit'] else 'N':>4}  "
            f"{'Y' if row['top_10_expected_source_hit'] else 'N':>5}  "
            f"{forbidden}"
        )

    print("\nSummary")
    print(f"  question_count={report['question_count']}")
    print(f"  top_5_expected_source_hit_rate={report['top_5_expected_source_hit_rate']:.2%}")
    print(f"  top_10_expected_source_hit_rate={report['top_10_expected_source_hit_rate']:.2%}")
    print(f"  empty_result_count={report['empty_result_count']}")
    print(f"  forbidden_question_count={report['forbidden_question_count']}")
    print(f"  average_result_count={report['average_result_count']:.2f}")


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate Billing KB retrieval.")
    parser.add_argument("--golden-path", default=str(DEFAULT_GOLDEN_PATH))
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--dataset-name", default=BILLING_DATASET)
    parser.add_argument("--collection-namespace", default=BILLING_COLLECTION)
    parser.add_argument("--out", default="tmp/billing_kb_eval_v1.json")
    parser.add_argument(
        "--vector-db-url",
        default=None,
        help="Override VECTOR_DB_URL for this run without editing .env.",
    )
    parser.add_argument(
        "--vector-db-path",
        default=None,
        help="Override VECTOR_DB_PATH for this run without editing .env.",
    )
    return parser


async def _main() -> None:
    args = _build_arg_parser().parse_args()
    report = await evaluate(
        golden_path=Path(args.golden_path),
        top_k=args.top_k,
        dataset_name=args.dataset_name,
        collection_namespace=args.collection_namespace,
        vector_db_url=args.vector_db_url,
        vector_db_path=args.vector_db_path,
    )
    print_summary(report)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    asyncio.run(_main())
