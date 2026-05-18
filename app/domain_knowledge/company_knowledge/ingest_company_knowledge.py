"""Cognee ingestion pipeline for company-specific knowledge stored in Qdrant.

All companies share a single Qdrant collection namespace (``company_kb``).
Tenant isolation is enforced via the Cognee dataset name:
    dataset_name = f"company_kb_{group_level_id}"

This mirrors the pattern in ``app/domain_knowledge/ingest_knowledge.py``
(finance + schema pipelines) so the same _run_ingestion_pipeline internals
are reused without duplication.

Usage
-----
Run directly::

    cd omnizen
    uv run python -m app.domain_knowledge.company_knowledge.ingest_company_knowledge \\
        --group-level-id 500 \\
        --docs-dir app/domain_knowledge/company_knowledge/docs/500

Or import and call from code::

    from app.domain_knowledge.company_knowledge import ingest_company_documents_sync
    ingest_company_documents_sync(group_level_id="500", docs_dir="path/to/docs")

Local default for this repo currently points to:
    app/domain_knowledge/company_knowledge/docs/
which includes:
    app/domain_knowledge/company_knowledge/docs/RAPIDO_PAYMENT_RECON_KB.md
"""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
from typing import Any, Optional, Sequence

from dotenv import load_dotenv

from app.domain_knowledge.ingest_knowledge import (
    IngestionTarget,
    _collect_source_files,
    _ensure_env_ready,
    _run_ingestion_pipeline,
)
from app.domain_knowledge.vector_adapters import (
    build_vector_config,
    ensure_qdrant_adapter_registered,
)


load_dotenv(override=True)
ensure_qdrant_adapter_registered()


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

COMPANY_COLLECTION = "company_kb"
COMPANY_DATASET_PREFIX = "company_kb_"

# Default location for company documents:
#   app/domain_knowledge/company_knowledge/docs/
# Local example file:
#   app/domain_knowledge/company_knowledge/docs/RAPIDO_PAYMENT_RECON_KB.md
DEFAULT_COMPANY_DOCS_ROOT = Path(__file__).parent / "docs"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

async def _tag_with_group_level_id(
    group_level_id: str,
    collection_namespace: str,
    dataset_name: str,
) -> None:
    """Stamp group_level_id onto every Qdrant point in this tenant's dataset."""
    from cognee.infrastructure.databases.vector import get_vector_engine
    from qdrant_client.http import models as qmodels

    client = get_vector_engine().get_qdrant_client()
    try:
        response = await client.get_collections()
        prefix = f"{collection_namespace}__"
        target_collections = [c.name for c in response.collections if c.name.startswith(prefix)]

        flt = qmodels.Filter(must=[qmodels.FieldCondition(
            key="dataset_name", match=qmodels.MatchValue(value=dataset_name)
        )])
        for col in target_collections:
            await client.set_payload(
                collection_name=col,
                payload={"tags": {"group_level_id": group_level_id}},
                points=qmodels.FilterSelector(filter=flt),
            )
        print(
            f"[company_kb] Tagged {len(target_collections)} collection(s) "
            f"with group_level_id={group_level_id!r}"
        )
    finally:
        await client.close()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def ingest_company_documents(
    *,
    group_level_id: str,
    docs_dir: Path | str | None = None,
    recursive: bool = True,
    preferred_loaders: Optional[Sequence[str]] = None,
    run_cognify: bool = True,
    run_memify: bool = False,
    chunk_size: Optional[int] = None,
    incremental_loading: bool = True,
) -> None:
    """Ingest company-specific documents into the shared ``company_kb`` Qdrant collection.

    Parameters
    ----------
    group_level_id:
        Tenant identifier.  Must be non-empty.  Matches the value stored in
        ``tool_context.state["group_level_id"]`` at retrieval time.
    docs_dir:
        Directory containing the company's documents (.md, .txt, .pdf, .docx …).
        Defaults to ``<this_file>/docs/<group_level_id>/``.
    recursive:
        Walk sub-directories when collecting files.  Default: True.
    preferred_loaders:
        Optional Cognee loader hints (e.g. ``["UnstructuredLoader"]``).
        Pass ``None`` to let Cognee auto-detect by file extension.
    run_cognify:
        Run Cognee's graph/chunk pipeline after adding files.  Default: True.
    run_memify:
        Run Cognee's memify step.  Default: False.
    chunk_size:
        Batch size for ``cognee.add`` calls.  ``None`` ingests all files in
        one call (fine for small corpora).
    """
    if not group_level_id or not str(group_level_id).strip():
        raise ValueError(
            "group_level_id must be a non-empty string. "
            "Cannot ingest into shared company_kb without a tenant identifier."
        )

    _ensure_env_ready()

    resolved_docs_dir = Path(docs_dir) if docs_dir else DEFAULT_COMPANY_DOCS_ROOT

    file_list = _collect_source_files(resolved_docs_dir, recursive=recursive)

    dataset_name = f"{COMPANY_DATASET_PREFIX}{group_level_id}"
    target = IngestionTarget(
        dataset=dataset_name,
        collection_namespace=COMPANY_COLLECTION,
    )

    print(
        f"[company_kb] Ingesting {len(file_list)} file(s) for "
        f"group_level_id={group_level_id!r} → dataset={dataset_name!r}, "
        f"namespace={COMPANY_COLLECTION!r}"
    )

    await _run_ingestion_pipeline(
        data=file_list,
        target=target,
        preferred_loaders=preferred_loaders,
        run_cognify=run_cognify,
        run_memify=run_memify,
        chunk_size=chunk_size,
        incremental_loading=incremental_loading,
    )

    await _tag_with_group_level_id(group_level_id, COMPANY_COLLECTION, dataset_name)

    print(f"[company_kb] Done — group_level_id={group_level_id!r}")


def ingest_company_documents_sync(
    *,
    group_level_id: str,
    docs_dir: Path | str | None = None,
    recursive: bool = True,
    preferred_loaders: Optional[Sequence[str]] = None,
    run_cognify: bool = True,
    run_memify: bool = False,
    chunk_size: Optional[int] = None,
    incremental_loading: bool = True,
) -> None:
    """Synchronous wrapper around :func:`ingest_company_documents`."""
    asyncio.run(
        ingest_company_documents(
            group_level_id=group_level_id,
            docs_dir=docs_dir,
            recursive=recursive,
            preferred_loaders=preferred_loaders,
            run_cognify=run_cognify,
            run_memify=run_memify,
            chunk_size=chunk_size,
            incremental_loading=incremental_loading,
        )
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Ingest company-specific documents into the shared Qdrant company_kb collection. "
            "Tenant isolation is provided by the Cognee dataset name (company_kb_<group_level_id>)."
        )
    )
    parser.add_argument(
        "--group-level-id",
        required=True,
        metavar="GID",
        help="Tenant identifier, e.g. '500'.  Matches tool_context.state['group_level_id'].",
    )
    parser.add_argument(
        "--docs-dir",
        default=str(DEFAULT_COMPANY_DOCS_ROOT),
        metavar="PATH",
        help=(
            "Directory containing the company's documents. "
            "Defaults to app/domain_knowledge/company_knowledge/docs/."
        ),
    )
    parser.add_argument(
        "--no-cognify",
        action="store_true",
        help="Skip the cognify step (useful for testing raw ingestion speed).",
    )
    parser.add_argument(
        "--memify",
        action="store_true",
        help="Run the memify step after cognify.",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=None,
        metavar="N",
        help="Number of files per cognee.add() batch.  Default: all files in one call.",
    )
    parser.add_argument(
        "--force-reprocess",
        action="store_true",
        help="Disable Cognee incremental loading so existing files are processed again.",
    )
    return parser


if __name__ == "__main__":
    args = _build_arg_parser().parse_args()
    ingest_company_documents_sync(
        group_level_id=args.group_level_id,
        docs_dir=args.docs_dir,
        run_cognify=not args.no_cognify,
        run_memify=args.memify,
        chunk_size=args.chunk_size,
        incremental_loading=not args.force_reprocess,
    )
