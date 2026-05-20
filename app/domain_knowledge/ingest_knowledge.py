"""Cognee ingestion pipeline for finance docs and schema tables stored in Qdrant."""

from __future__ import annotations

import asyncio
import json
import os
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

from dotenv import load_dotenv

from .vector_adapters import (
    build_vector_config,
    ensure_qdrant_adapter_registered,
    reset_collection_namespace,
    reset_dataset,
    set_collection_namespace,
    set_dataset,
)


load_dotenv(override=True)
ensure_qdrant_adapter_registered()


FINANCE_DATASET = "financial_domain"
SCHEMA_DATASET = "schema_knowledge"
FINANCE_COLLECTION = "financial_domain"
SCHEMA_COLLECTION = "schema_knowledge"
DEFAULT_FINANCE_DIR = Path(__file__).parent / "finance_knowledge"
DEFAULT_SCHEMA_PATH = Path(__file__).parent / "schema_knowledge"
SCHEMA_FILE_PATTERN = "*.json"


@dataclass(frozen=True)
class IngestionTarget:
    """Describe a logical dataset/collection pairing in Qdrant."""

    dataset: str
    collection_namespace: Optional[str]


FINANCE_TARGET = IngestionTarget(dataset=FINANCE_DATASET, collection_namespace=FINANCE_COLLECTION)
SCHEMA_TARGET = IngestionTarget(dataset=SCHEMA_DATASET, collection_namespace=SCHEMA_COLLECTION)


@contextmanager
def _namespaced_collection(namespace: Optional[str]):
    token = set_collection_namespace(namespace)
    try:
        yield
    finally:
        reset_collection_namespace(token)


@contextmanager
def _dataset_name_context(dataset: Optional[str]):
    token = set_dataset(dataset)
    try:
        yield
    finally:
        reset_dataset(token)


def _ensure_env_ready() -> None:
    if not os.getenv("LLM_API_KEY"):
        raise EnvironmentError(
            "Missing LLM_API_KEY. Set it in your environment or .env before running ingestion."
        )

    provider = os.getenv("VECTOR_DB_PROVIDER", "").strip().lower()
    if provider != "qdrant":
        raise EnvironmentError(
            "VECTOR_DB_PROVIDER must be set to 'qdrant' to use the Qdrant-backed ingestion pipeline."
        )


def _require_cognee():
    try:
        import cognee
    except ImportError as exc:  # pragma: no cover - import guard
        raise RuntimeError(
            "Cognee is required for ingestion. Install it with `pip install cognee`."
        ) from exc

    return cognee


def _collect_source_files(directory: Path, recursive: bool = True) -> list[str]:
    if not directory.exists() or not directory.is_dir():
        raise FileNotFoundError(f"Files directory not found: {directory}")

    pattern = "**/*" if recursive else "*"
    files: list[str] = []
    for candidate in sorted(directory.glob(pattern)):
        if candidate.is_file() and not candidate.name.startswith("."):
            files.append(str(candidate.resolve()))

    if not files:
        raise FileNotFoundError(f"No files found under: {directory}")

    return files


def _load_schema_documents(schema_source: Path | str | None = None) -> list[dict[str, Any]]:
    base_path = Path(schema_source) if schema_source else DEFAULT_SCHEMA_PATH

    if not base_path.exists():
        raise FileNotFoundError(f"Schema source not found: {base_path}")

    if base_path.is_dir():
        json_paths = sorted(p for p in base_path.glob(SCHEMA_FILE_PATTERN) if p.is_file())
    else:
        if base_path.suffix.lower() != ".json":
            raise ValueError(f"Unsupported schema file type: {base_path.suffix}")
        json_paths = [base_path]

    documents: list[dict[str, Any]] = []
    for json_path in json_paths:
        with json_path.open("r", encoding="utf-8") as handle:
            documents.append(json.load(handle))

    if not documents:
        raise FileNotFoundError(f"No schema JSON documents found in {base_path}")

    return documents


def _derive_joinable_tables(table: dict[str, Any]) -> list[str]:
    table_name = table.get("name")
    if not table_name:
        return []

    joinable: set[str] = set()

    for relationship in table.get("relationships", []):
        target = relationship.get("to_table")
        if target and target != table_name:
            joinable.add(target)

    for column in table.get("columns", []):
        references = column.get("references") or []
        for reference in references:
            if not reference:
                continue
            target = reference.split(".")[0].strip()
            if target and target != table_name:
                joinable.add(target)

    return sorted(joinable)


def _build_join_graph(documents: Sequence[dict[str, Any]]) -> dict[str, list[str]]:
    adjacency: dict[str, set[str]] = defaultdict(set)

    for document in documents:
        for table in document.get("tables", []):
            name = table.get("name")
            if not name:
                continue
            adjacency.setdefault(name, set())
            for related in _derive_joinable_tables(table):
                adjacency[name].add(related)
                adjacency.setdefault(related, set()).add(name)

    return {key: sorted(value - {key}) for key, value in adjacency.items()}


def _format_schema_table(
    domain: str,
    table: dict[str, Any],
    join_graph: Optional[Mapping[str, Sequence[str]]] = None,
) -> str:
    name = table.get("name", "Unknown")
    description = table.get("description", "").strip()
    tags = ", ".join(table.get("tags", [])) or "None"

    join_candidates = []
    if join_graph and name in join_graph:
        join_candidates = list(join_graph[name])
    else:
        join_candidates = _derive_joinable_tables(table)

    lines: list[str] = [
        f"DOMAIN: {domain}",
        f"TABLE: {name}",
        f"DESCRIPTION: {description}",
        f"TAGS: {tags}",
        f"JOINABLE_TABLES: {', '.join(join_candidates) if join_candidates else 'None'}",
        "COLUMNS:",
    ]

    for column in table.get("columns", []):
        col_name = column.get("name", "")
        col_type = column.get("type", "")
        col_desc = column.get("description", "")
        flags: list[str] = []
        if column.get("is_primary_key"):
            flags.append("PK")
        if column.get("is_foreign_key"):
            flags.append("FK")
        flag_text = f" [{' '.join(flags)}]" if flags else ""
        references = column.get("references") or []
        ref_text = f" -> {', '.join(references)}" if references else ""
        lines.append(f"- {col_name} ({col_type}){flag_text}: {col_desc}{ref_text}")

    lines.append("RELATIONSHIPS:")
    relationships = table.get("relationships", [])
    if relationships:
        for relationship in relationships:
            rel_type = relationship.get("type", "")
            to_table = relationship.get("to_table", "")
            via_column = relationship.get("via_column", "")
            rel_desc = relationship.get("description", "")
            lines.append(f"- {rel_type} -> {to_table} via {via_column}: {rel_desc}")
    else:
        lines.append("- None recorded")

    sample_queries = table.get("sample_queries", [])
    if sample_queries:
        lines.append("SAMPLE_QUERIES:")
        lines.extend(f"- {query}" for query in sample_queries)

    return "\n".join(lines)


def _schema_text_entries(documents: Sequence[dict[str, Any]]) -> list[str]:
    join_graph = _build_join_graph(documents)
    entries: list[str] = []

    for document in documents:
        domain = document.get("domain", "")
        for table in document.get("tables", []):
            entries.append(_format_schema_table(domain, table, join_graph))

    if not entries:
        raise ValueError("No tables found in schema documents")

    return entries


async def _run_ingestion_pipeline(
    data: Iterable[str],
    target: IngestionTarget,
    *,
    preferred_loaders: Optional[Sequence[str]] = None,
    run_cognify: bool = True,
    run_memify: bool = False,
    chunk_size: Optional[int] = None,
    incremental_loading: bool = True,
) -> None:
    cognee = _require_cognee()
    vector_config = build_vector_config()

    with _namespaced_collection(target.collection_namespace):
        with _dataset_name_context(target.dataset):
            data_iter = iter(data)
            data_ingested = False

            if chunk_size and chunk_size > 0:
                while True:
                    batch = list(islice(data_iter, chunk_size))
                    if not batch:
                        break
                    await cognee.add(
                        data=batch,
                        dataset_name=target.dataset,
                        preferred_loaders=preferred_loaders,
                        vector_db_config=vector_config,
                        incremental_loading=incremental_loading,
                    )
                    data_ingested = True
            else:
                batch = list(data_iter)
                if not batch:
                    return
                await cognee.add(
                    data=batch,
                    dataset_name=target.dataset,
                    preferred_loaders=preferred_loaders,
                    vector_db_config=vector_config,
                    incremental_loading=incremental_loading,
                )
                data_ingested = True

            if not data_ingested:
                return

            if run_cognify:
                await cognee.cognify(
                    datasets=target.dataset,
                    vector_db_config=vector_config,
                    incremental_loading=incremental_loading,
                )

            if run_memify:
                await cognee.memify(dataset=target.dataset, vector_db_config=vector_config)


async def ingest_financial_documents(
    *,
    finance_dir: Path | str | None = None,
    dataset_name: str = FINANCE_TARGET.dataset,
    collection_namespace: Optional[str] = FINANCE_TARGET.collection_namespace,
    recursive: bool = True,
    preferred_loaders: Optional[Sequence[str]] = None,
    run_cognify: bool = True,
    run_memify: bool = False,
    chunk_size: Optional[int] = None,
) -> None:
    """Ingest finance knowledge documents into the dedicated Qdrant collection."""

    _ensure_env_ready()

    files_path = Path(finance_dir) if finance_dir else DEFAULT_FINANCE_DIR
    file_list = _collect_source_files(files_path, recursive=recursive)

    target = IngestionTarget(dataset=dataset_name, collection_namespace=collection_namespace)
    await _run_ingestion_pipeline(
        data=file_list,
        target=target,
        preferred_loaders=preferred_loaders,
        run_cognify=run_cognify,
        run_memify=run_memify,
        chunk_size=chunk_size,
    )


async def ingest_schema_documents(
    *,
    schema_source: Path | str | None = None,
    dataset_name: str = SCHEMA_TARGET.dataset,
    collection_namespace: Optional[str] = SCHEMA_TARGET.collection_namespace,
    table_batch_size: int = 1,
    run_cognify: bool = True,
    run_memify: bool = False,
) -> None:
    """Ingest schema JSON metadata into the dedicated Qdrant collection table-by-table."""

    _ensure_env_ready()

    documents = _load_schema_documents(schema_source)
    text_entries = _schema_text_entries(documents)
    batch_size = table_batch_size if table_batch_size and table_batch_size > 0 else 1

    target = IngestionTarget(dataset=dataset_name, collection_namespace=collection_namespace)
    await _run_ingestion_pipeline(
        data=text_entries,
        target=target,
        run_cognify=run_cognify,
        run_memify=run_memify,
        chunk_size=batch_size,
    )


async def ingest_finance_and_schema(
    *,
    finance_dir: Path | str | None = None,
    schema_source: Path | str | None = None,
    finance_dataset: str = FINANCE_TARGET.dataset,
    finance_namespace: Optional[str] = FINANCE_TARGET.collection_namespace,
    schema_dataset: str = SCHEMA_TARGET.dataset,
    schema_namespace: Optional[str] = SCHEMA_TARGET.collection_namespace,
    schema_table_batch_size: int = 1,
    run_cognify: bool = True,
    run_memify: bool = False,
) -> None:
    """Ingest finance documents and schema tables concurrently."""

    await asyncio.gather(
        ingest_financial_documents(
            finance_dir=finance_dir,
            dataset_name=finance_dataset,
            collection_namespace=finance_namespace,
            run_cognify=run_cognify,
            run_memify=run_memify,
        ),
        ingest_schema_documents(
            schema_source=schema_source,
            dataset_name=schema_dataset,
            collection_namespace=schema_namespace,
            table_batch_size=schema_table_batch_size,
            run_cognify=run_cognify,
            run_memify=run_memify,
        ),
    )


def ingest_financial_documents_sync(**kwargs: Any) -> None:
    asyncio.run(ingest_financial_documents(**kwargs))


def ingest_schema_documents_sync(**kwargs: Any) -> None:
    asyncio.run(ingest_schema_documents(**kwargs))


def ingest_finance_and_schema_sync(**kwargs: Any) -> None:
    asyncio.run(ingest_finance_and_schema(**kwargs))


__all__ = [
    "FINANCE_DATASET",
    "SCHEMA_DATASET",
    "FINANCE_COLLECTION",
    "SCHEMA_COLLECTION",
    "FINANCE_TARGET",
    "SCHEMA_TARGET",
    "DEFAULT_FINANCE_DIR",
    "DEFAULT_SCHEMA_PATH",
    "ingest_financial_documents",
    "ingest_schema_documents",
    "ingest_finance_and_schema",
    "ingest_financial_documents_sync",
    "ingest_schema_documents_sync",
    "ingest_finance_and_schema_sync",
    "_ensure_env_ready",
    "_load_schema_documents",
    "_format_schema_table",
    "_build_join_graph",
]
