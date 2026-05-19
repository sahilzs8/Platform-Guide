"""Ingest the compact ZenMeter Billing KB into Cognee/Qdrant.

This module intentionally reuses the shared Omnizen ingestion pipeline.  The
v1 Billing KB is platform knowledge, so it uses a stable dataset and collection
namespace without company/tenant tagging.
"""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
from typing import Any, Optional, Sequence

from dotenv import load_dotenv

from app.domain_knowledge.billing_knowledge.runtime_config import (
    configure_billing_cognee_runtime,
    ensure_billing_cognee_setup,
)


load_dotenv(override=True)
configure_billing_cognee_runtime()


BILLING_COLLECTION = "billing_kb"
BILLING_DATASET = "zenmeter_billing_kb_v3"
DEFAULT_BILLING_DOCS_DIR = Path(__file__).parent / "docs" / BILLING_DATASET
DEFAULT_EXCLUDED_BILLING_FILES = ("00-kb-guide.md",)


def _collect_billing_files(directory: Path, recursive: bool = False) -> list[str]:
    if not directory.exists() or not directory.is_dir():
        raise FileNotFoundError(f"Billing KB docs directory not found: {directory}")

    pattern = "**/*.md" if recursive else "*.md"
    files = [
        str(candidate.resolve())
        for candidate in sorted(directory.glob(pattern))
        if candidate.is_file() and not candidate.name.startswith(".")
    ]

    if not files:
        raise FileNotFoundError(f"No Billing KB Markdown files found under: {directory}")
    return files


def _filter_excluded_files(file_list: Sequence[str], excluded_names: Sequence[str]) -> list[str]:
    excluded = {name.strip() for name in excluded_names if name.strip()}
    if not excluded:
        return list(file_list)
    return [path for path in file_list if Path(path).name not in excluded]


def _word_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").split())


def _print_dry_run(
    *,
    docs_dir: Path,
    dataset_name: str,
    collection_namespace: Optional[str],
    file_list: Sequence[str],
) -> None:
    total_words = sum(_word_count(Path(item)) for item in file_list)
    print("[billing_kb] Dry run")
    print(f"  docs_dir={str(docs_dir)!r}")
    print(f"  dataset_name={dataset_name!r}")
    print(f"  collection_namespace={collection_namespace!r}")
    print(f"  files={len(file_list)}")
    print(f"  total_words={total_words}")
    print("  selected_files:")
    for file_path in file_list:
        print(f"    - {Path(file_path).name}")


async def ingest_billing_documents(
    *,
    docs_dir: Path | str | None = None,
    dataset_name: str = BILLING_DATASET,
    collection_namespace: Optional[str] = BILLING_COLLECTION,
    recursive: bool = False,
    preferred_loaders: Optional[Sequence[str]] = None,
    run_cognify: bool = True,
    run_memify: bool = False,
    chunk_size: Optional[int] = None,
    incremental_loading: bool = True,
    dry_run: bool = False,
    vector_db_url: Optional[str] = None,
    vector_db_path: Optional[str] = None,
    exclude_files: Optional[Sequence[str]] = None,
) -> None:
    """Ingest billing KB documents into the billing Qdrant namespace."""
    configure_billing_cognee_runtime()

    resolved_docs_dir = Path(docs_dir) if docs_dir else DEFAULT_BILLING_DOCS_DIR
    file_list = _collect_billing_files(resolved_docs_dir, recursive=recursive)
    file_list = _filter_excluded_files(
        file_list,
        DEFAULT_EXCLUDED_BILLING_FILES if exclude_files is None else exclude_files,
    )

    if dry_run:
        _print_dry_run(
            docs_dir=resolved_docs_dir,
            dataset_name=dataset_name,
            collection_namespace=collection_namespace,
            file_list=file_list,
        )
        return

    from app.domain_knowledge.ingest_knowledge import (
        IngestionTarget,
        _ensure_env_ready,
        _run_ingestion_pipeline,
    )
    from app.domain_knowledge.vector_adapters import ensure_qdrant_adapter_registered

    if vector_db_url:
        os.environ["VECTOR_DB_URL"] = vector_db_url
    if vector_db_path:
        Path(vector_db_path).mkdir(parents=True, exist_ok=True)
        os.environ["VECTOR_DB_URL"] = vector_db_path
        os.environ.pop("QDRANT_URL", None)
        os.environ.pop("VECTOR_DB_PORT", None)
        os.environ["VECTOR_DB_PATH"] = vector_db_path

    ensure_qdrant_adapter_registered()
    _ensure_env_ready()
    await ensure_billing_cognee_setup()

    target = IngestionTarget(
        dataset=dataset_name,
        collection_namespace=collection_namespace,
    )

    print(
        f"[billing_kb] Ingesting {len(file_list)} file(s) "
        f"-> dataset={dataset_name!r}, namespace={collection_namespace!r}"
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

    print("[billing_kb] Done")


def ingest_billing_documents_sync(**kwargs: Any) -> None:
    asyncio.run(ingest_billing_documents(**kwargs))


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ingest the compact ZenMeter Billing KB into Cognee/Qdrant."
    )
    parser.add_argument(
        "--docs-dir",
        default=str(DEFAULT_BILLING_DOCS_DIR),
        metavar="PATH",
        help="Directory containing compact Billing KB Markdown files.",
    )
    parser.add_argument(
        "--dataset-name",
        default=BILLING_DATASET,
        help=f"Cognee dataset name. Default: {BILLING_DATASET}",
    )
    parser.add_argument(
        "--collection-namespace",
        default=BILLING_COLLECTION,
        help=f"Qdrant collection namespace. Default: {BILLING_COLLECTION}",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Collect documents recursively. Default is non-recursive for compact docs.",
    )
    parser.add_argument(
        "--no-cognify",
        action="store_true",
        help="Skip Cognee cognify after adding files.",
    )
    parser.add_argument(
        "--memify",
        action="store_true",
        help="Run Cognee memify after cognify.",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=None,
        metavar="N",
        help="Number of files per cognee.add() batch. Default: all files.",
    )
    parser.add_argument(
        "--force-reprocess",
        action="store_true",
        help="Disable Cognee incremental loading so existing files are processed again.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print selected files and settings without requiring Cognee/Qdrant env.",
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
    parser.add_argument(
        "--exclude-file",
        action="append",
        default=None,
        help="Exclude a Markdown filename from ingestion. Can be repeated.",
    )
    parser.add_argument(
        "--include-guide",
        action="store_true",
        help="Include 00-kb-guide.md in ingestion. Default excludes it because it contains KB-authoring instructions, not user-facing product knowledge.",
    )
    return parser


if __name__ == "__main__":
    args = _build_arg_parser().parse_args()
    ingest_billing_documents_sync(
        docs_dir=args.docs_dir,
        dataset_name=args.dataset_name,
        collection_namespace=args.collection_namespace,
        recursive=args.recursive,
        run_cognify=not args.no_cognify,
        run_memify=args.memify,
        chunk_size=args.chunk_size,
        incremental_loading=not args.force_reprocess,
        dry_run=args.dry_run,
        vector_db_url=args.vector_db_url,
        vector_db_path=args.vector_db_path,
        exclude_files=() if args.include_guide else args.exclude_file,
    )
