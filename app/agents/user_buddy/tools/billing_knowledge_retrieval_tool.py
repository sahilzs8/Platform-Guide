"""Billing knowledge retrieval tool exposed to Creo/UserBuddy."""

from __future__ import annotations

import os
import re
from typing import Any, TYPE_CHECKING

from app.services.logging_service import get_logger

if TYPE_CHECKING:
    from app.domain_knowledge.billing_knowledge.ask_billing_kb import BillingSearchHit


logger = get_logger(__name__)

FIXED_TOP_K = 5
MAX_CONTENT_CHARS = 1400

INTERNAL_TERM_REPLACEMENTS = {
    "backend": "platform",
    "Backend": "Platform",
    "API": "platform interface",
    "repository": "internal component",
    "controller": "internal component",
    "database": "platform records",
    "RFC3339": "standard timestamp format",
}


def _clean_user_facing_text(text: str) -> str:
    cleaned = text or ""
    for raw, replacement in INTERNAL_TERM_REPLACEMENTS.items():
        cleaned = re.sub(rf"\b{re.escape(raw)}\b", replacement, cleaned)
    return cleaned


def _format_excerpt(text: str, max_chars: int) -> str:
    normalized = " ".join((text or "").split())
    if len(normalized) <= max_chars:
        return normalized
    return normalized[: max_chars - 3].rstrip() + "..."


def _source_from_hit(hit: "BillingSearchHit") -> str:
    if hit.source_hint:
        return hit.source_hint.rsplit("/", 1)[-1]
    return f"retrieved_result_{hit.rank}"


def _normalize_billing_hit(hit: "BillingSearchHit") -> dict[str, Any]:
    content = _format_excerpt(
        _clean_user_facing_text(hit.text),
        max_chars=MAX_CONTENT_CHARS,
    )
    return {
        "rank": hit.rank,
        "source": _source_from_hit(hit),
        "score": hit.score,
        "content": content,
        "knowledge_base": "billing",
    }


def _is_missing_dataset_error(exc: Exception) -> bool:
    error_text = f"{type(exc).__name__}: {exc}"
    return "DatasetNotFoundError" in error_text or "No datasets found" in error_text


async def _retrieve_billing_knowledge(
    *,
    query: str,
    top_k: int,
    query_type: str,
) -> list[dict[str, Any]]:
    from app.domain_knowledge.billing_knowledge.ask_billing_kb import (
        BILLING_COLLECTION,
        BILLING_DATASET,
        search_billing_kb,
    )

    hits = await search_billing_kb(
        query,
        top_k=top_k,
        query_type=query_type,
        dataset_name=os.getenv("BILLING_KB_DATASET", BILLING_DATASET),
        collection_namespace=os.getenv("BILLING_KB_COLLECTION", BILLING_COLLECTION),
    )
    return [_normalize_billing_hit(hit) for hit in hits]


async def billing_knowledge_retrieval(
    query: str,
    query_type: str = "CHUNKS",
) -> dict[str, Any]:
    """Retrieve grounded Zenstatement Billing platform knowledge for Creo.

    Args:
        query: User question or focused Billing platform search phrase.
        query_type: Cognee search type. Defaults to CHUNKS for grounded context.

    Returns:
        Dict with status, query, Billing knowledge base metadata, and normalized results.
    """
    try:
        results = await _retrieve_billing_knowledge(
            query=query,
            top_k=FIXED_TOP_K,
            query_type=query_type,
        )
    except Exception as exc:
        if _is_missing_dataset_error(exc):
            logger.warning("[Billing Knowledge] Billing KB dataset is not ingested yet: %s", exc)
            return {
                "status": "not_ready",
                "query": query,
                "knowledge_base": "billing",
                "results": [],
                "message": (
                    "The Billing platform knowledge base is configured, but it has not "
                    "been ingested into the local retrieval store yet."
                ),
            }

        logger.error("[Billing Knowledge] Billing KB retrieval failed: %s", exc, exc_info=True)
        return {
            "status": "error",
            "query": query,
            "knowledge_base": "billing",
            "results": [],
            "message": "Knowledge retrieval failed for the Billing platform KB.",
        }

    return {
        "status": "success",
        "query": query,
        "knowledge_base": "billing",
        "top_k": FIXED_TOP_K,
        "result_count": len(results),
        "results": results,
    }
