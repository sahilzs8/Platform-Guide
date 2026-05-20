"""Minimal Billing KB retrieval script.

The default mode prints retrieved Cognee chunks.  Optional answer generation is
kept behind ``--answer`` so v1 can evaluate retrieval before answer quality.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from dotenv import load_dotenv

from app.domain_knowledge.billing_knowledge.ingest_billing_knowledge import (
    BILLING_COLLECTION,
    BILLING_DATASET,
)
from app.domain_knowledge.billing_knowledge.runtime_config import (
    configure_billing_cognee_runtime,
    ensure_billing_cognee_setup,
)
from app.domain_knowledge.vector_adapters import (
    ensure_qdrant_adapter_registered,
    reset_collection_namespace,
    set_collection_namespace,
)


load_dotenv(override=True)
configure_billing_cognee_runtime()
ensure_qdrant_adapter_registered()


FORBIDDEN_TERMS = ("backend", "endpoint", "API", "repository", "controller", "database", "RFC3339")


@dataclass
class BillingSearchHit:
    rank: int
    text: str
    raw: Any
    score: Optional[float] = None
    source_hint: Optional[str] = None


def extract_text(result: Any) -> str:
    """Best-effort extraction across Cognee result shapes."""
    if isinstance(result, str):
        return result
    if isinstance(result, dict):
        for key in ("context", "text", "content", "chunk_text", "page_content"):
            value = result.get(key)
            if isinstance(value, str) and value.strip():
                return value
        payload = result.get("payload")
        if isinstance(payload, dict):
            return extract_text(payload)
        return json.dumps(result, default=str)
    for attr in ("context", "text", "content", "page_content"):
        value = getattr(result, attr, None)
        if isinstance(value, str) and value.strip():
            return value
    payload = getattr(result, "payload", None)
    if payload is not None:
        return extract_text(payload)
    return str(result)


def extract_score(result: Any) -> Optional[float]:
    if isinstance(result, dict):
        value = result.get("score")
    else:
        value = getattr(result, "score", None)
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def extract_source_hint(result: Any) -> Optional[str]:
    """Return the best available source-ish payload value for display/scoring."""
    candidates: list[Any] = []
    if isinstance(result, dict):
        candidates.append(result)
        payload = result.get("payload")
        if isinstance(payload, dict):
            candidates.append(payload)
    else:
        payload = getattr(result, "payload", None)
        if isinstance(payload, dict):
            candidates.append(payload)

    source_keys = (
        "source_file",
        "file_path",
        "filepath",
        "file_name",
        "filename",
        "source",
        "name",
        "title",
    )
    for mapping in candidates:
        for key in source_keys:
            value = mapping.get(key)
            if isinstance(value, str) and value.strip():
                return value
    return None


def format_excerpt(text: str, max_chars: int = 900) -> str:
    normalized = " ".join(text.split())
    if len(normalized) <= max_chars:
        return normalized
    return normalized[: max_chars - 3].rstrip() + "..."


async def search_billing_kb(
    question: str,
    *,
    top_k: int = 10,
    query_type: str = "CHUNKS",
    dataset_name: str = BILLING_DATASET,
    collection_namespace: Optional[str] = BILLING_COLLECTION,
    vector_db_url: Optional[str] = None,
    vector_db_path: Optional[str] = None,
) -> list[BillingSearchHit]:
    configure_billing_cognee_runtime()

    if vector_db_url:
        os.environ["VECTOR_DB_URL"] = vector_db_url
    if vector_db_path:
        os.environ["VECTOR_DB_URL"] = vector_db_path
        os.environ.pop("QDRANT_URL", None)
        os.environ.pop("VECTOR_DB_PORT", None)
        os.environ["VECTOR_DB_PATH"] = vector_db_path

    await ensure_billing_cognee_setup()

    try:
        import cognee
        from cognee import SearchType
    except ImportError as exc:  # pragma: no cover - import guard
        raise RuntimeError("Cognee is required for Billing KB search.") from exc

    type_name = query_type.upper()
    if not hasattr(SearchType, type_name):
        raise ValueError(f"Invalid Cognee SearchType: {type_name}")

    token = set_collection_namespace(collection_namespace)
    try:
        results = await cognee.search(
            query_text=question,
            query_type=getattr(SearchType, type_name),
            datasets=dataset_name,
            top_k=top_k,
        )
    finally:
        reset_collection_namespace(token)

    if not isinstance(results, Sequence) or isinstance(results, (str, bytes)):
        results = [results]

    hits: list[BillingSearchHit] = []
    for idx, result in enumerate(results, start=1):
        hits.append(
            BillingSearchHit(
                rank=idx,
                text=extract_text(result),
                raw=result,
                score=extract_score(result),
                source_hint=extract_source_hint(result),
            )
        )
    return hits


def print_hits(hits: Sequence[BillingSearchHit], *, show_raw: bool = False) -> None:
    if not hits:
        print("No results.")
        return

    for hit in hits:
        score_text = f" score={hit.score:.4f}" if hit.score is not None else ""
        source_text = f" source={hit.source_hint}" if hit.source_hint else ""
        print(f"\n[{hit.rank}]{score_text}{source_text}")
        print(format_excerpt(hit.text))
        if show_raw:
            print("RAW:")
            print(json.dumps(hit.raw, indent=2, default=str))


async def build_answer(question: str, hits: Sequence[BillingSearchHit]) -> str:
    model = os.getenv("BILLING_KB_ANSWER_MODEL") or os.getenv("LLM_MODEL")
    if not model:
        raise EnvironmentError(
            "Set BILLING_KB_ANSWER_MODEL or LLM_MODEL before using --answer."
        )

    try:
        from litellm import acompletion
    except ImportError as exc:  # pragma: no cover - import guard
        raise RuntimeError("litellm is required for --answer.") from exc

    context_blocks = []
    for hit in hits[:8]:
        source = hit.source_hint or f"retrieved_result_{hit.rank}"
        context_blocks.append(f"Source: {source}\n{hit.text}")

    prompt = "\n\n".join(
        [
            "Answer only from the retrieved Billing KB context.",
            "Use user-facing business language.",
            "Do not mention backend, APIs, code, database tables, controllers, repositories, or implementation details.",
            "If exact customer, invoice, charge, upload, or status state is required, say live platform data is required.",
            "Include source citations from the retrieved context where available.",
            f"Question: {question}",
            "Retrieved context:",
            "\n\n---\n\n".join(context_blocks),
        ]
    )

    response = await acompletion(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    return response.choices[0].message.content or ""


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Query the compact Billing KB.")
    parser.add_argument(
        "question",
        nargs="?",
        help="Billing platform question to retrieve against.",
    )
    parser.add_argument("--top-k", type=int, default=10, help="Number of results to retrieve.")
    parser.add_argument("--query-type", default="CHUNKS", help="Cognee SearchType. Default: CHUNKS.")
    parser.add_argument("--dataset-name", default=BILLING_DATASET, help="Cognee dataset name.")
    parser.add_argument(
        "--collection-namespace",
        default=BILLING_COLLECTION,
        help="Qdrant collection namespace.",
    )
    parser.add_argument("--show-raw", action="store_true", help="Print raw Cognee result objects.")
    parser.add_argument("--answer", action="store_true", help="Generate an answer from retrieved context.")
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Start an interactive Q&A loop. Type exit or quit to stop.",
    )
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


async def _run_question(args: argparse.Namespace, question: str) -> None:
    hits = await search_billing_kb(
        question,
        top_k=args.top_k,
        query_type=args.query_type,
        dataset_name=args.dataset_name,
        collection_namespace=args.collection_namespace,
        vector_db_url=args.vector_db_url,
        vector_db_path=args.vector_db_path,
    )
    print_hits(hits, show_raw=args.show_raw)

    if args.answer:
        answer = await build_answer(question, hits)
        print("\nAnswer")
        print(answer)


async def _interactive_loop(args: argparse.Namespace) -> None:
    print("Billing KB Q&A. Type exit or quit to stop.")
    while True:
        try:
            question = input("\nQuestion> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return

        if not question:
            continue
        if question.lower() in {"exit", "quit", "q"}:
            return

        try:
            await _run_question(args, question)
        except Exception as exc:
            print(f"Error: {exc}")


async def _main() -> None:
    args = _build_arg_parser().parse_args()
    if args.interactive:
        await _interactive_loop(args)
        return

    if not args.question:
        raise SystemExit("Provide a question or pass --interactive.")

    await _run_question(args, args.question)


if __name__ == "__main__":
    asyncio.run(_main())
