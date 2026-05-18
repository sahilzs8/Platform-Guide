"""Unified Cognee knowledge service for finance docs and schema tables in Qdrant."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from dotenv import load_dotenv

from app.domain_knowledge.ingest_knowledge import (
    DEFAULT_SCHEMA_PATH,
    FINANCE_COLLECTION,
    FINANCE_DATASET,
    SCHEMA_COLLECTION,
    SCHEMA_DATASET,
    _build_join_graph,
    _format_schema_table,
    _load_schema_documents,
)
from app.domain_knowledge.vector_adapters import (
    ensure_qdrant_adapter_registered,
    reset_collection_namespace,
    reset_payload_filter,
    set_collection_namespace,
    set_payload_filter,
)
from app.schemas.knowledge_models import (
    ColumnMetadata,
    FinanceItem,
    FinanceQueryResult,
    QueryRequest,
    QueryResult,
    SchemaCombinedEntry,
    SchemaPrimaryEntry,
    SchemaQueryPayload,
    SchemaQueryResult,
    SchemaRelatedEntry,
    TableMetadata,
)


load_dotenv(override=True)
ensure_qdrant_adapter_registered()


@dataclass(frozen=True)
class CollectionSpec:
    dataset: str
    namespace: Optional[str]
    default_query_type: str


FINANCE_SPEC = CollectionSpec(
    dataset=FINANCE_DATASET,
    namespace=FINANCE_COLLECTION,
    default_query_type="GRAPH_COMPLETION",
)
SCHEMA_SPEC = CollectionSpec(
    dataset=SCHEMA_DATASET,
    namespace=SCHEMA_COLLECTION,
    default_query_type="CHUNKS",
)

# Company knowledge constants — shared collection, per-tenant dataset naming
COMPANY_NAMESPACE = "company_kb"
COMPANY_DATASET_PREFIX = "company_kb_"
COMPANY_DATASET_PAYLOAD_KEY = "dataset_name"


@dataclass
class SchemaTableMetadata:
    domain: str
    table: Mapping[str, Any]


@dataclass
class SchemaHit:
    text: str
    raw: Any
    table: Optional[str] = None


def _extract_text(result: Any) -> str:
    if isinstance(result, str):
        return result
    if isinstance(result, dict):
        return result.get("context") or result.get("text") or str(result)
    if hasattr(result, "context"):
        return getattr(result, "context")
    return str(result)


def _parse_table_name(text: str) -> Optional[str]:
    for line in text.splitlines():
        if line.strip().upper().startswith("TABLE:"):
            _, value = line.split(":", 1)
            return value.strip()
    return None


class KnowledgeService:
    """Provide finance and schema lookups backed by Cognee/Qdrant collections."""

    def __init__(
        self,
        *,
        finance_dataset: str = FINANCE_SPEC.dataset,
        finance_namespace: Optional[str] = FINANCE_SPEC.namespace,
        schema_dataset: str = SCHEMA_SPEC.dataset,
        schema_namespace: Optional[str] = SCHEMA_SPEC.namespace,
        schema_source: Path | str | None = None,
        dataset: Optional[str] = None,
        collection_namespace: Optional[str] = None,
    ) -> None:
        """Initialise service with dataset + namespace selections.

        `dataset` and `collection_namespace` mirror the legacy single-dataset API and
        override the finance collection when provided.
        """

        self.finance_spec = CollectionSpec(
            dataset=dataset or finance_dataset,
            namespace=(collection_namespace if collection_namespace is not None else finance_namespace),
            default_query_type=FINANCE_SPEC.default_query_type,
        )
        self.schema_spec = CollectionSpec(
            dataset=schema_dataset,
            namespace=schema_namespace,
            default_query_type=SCHEMA_SPEC.default_query_type,
        )

        self._schema_source = Path(schema_source) if schema_source else DEFAULT_SCHEMA_PATH
        self._cognee = None
        self._search_type_enum = None

        self._schema_documents: Optional[List[dict[str, Any]]] = None
        self._schema_join_graph: Optional[Dict[str, List[str]]] = None
        self._schema_table_index: Optional[Dict[str, SchemaTableMetadata]] = None

    def _get_cognee(self):
        if self._cognee is None or self._search_type_enum is None:
            try:
                import cognee
                from cognee import SearchType
            except ImportError as exc:  # pragma: no cover - import guard
                raise RuntimeError(
                    "Cognee is not installed. Install it with `pip install cognee`."
                ) from exc

            self._cognee = cognee
            self._search_type_enum = SearchType

        return self._cognee, self._search_type_enum

    async def _search(
        self,
        *,
        question: str,
        spec: CollectionSpec,
        query_type: Optional[str],
        top_k: int,
    ) -> Any:
        cognee, search_type_enum = self._get_cognee()
        type_name = (query_type or spec.default_query_type).upper()

        if not hasattr(search_type_enum, type_name):
            raise ValueError(f"Invalid Cognee SearchType: {type_name}")

        token = set_collection_namespace(spec.namespace)
        try:
            return await cognee.search(
                query_text=question,
                query_type=getattr(search_type_enum, type_name),
                datasets=spec.dataset,
                top_k=top_k,
            )
        finally:
            reset_collection_namespace(token)

    def _ensure_schema_metadata(self) -> None:
        if self._schema_table_index is not None and self._schema_join_graph is not None:
            return

        documents = _load_schema_documents(self._schema_source)
        join_graph = _build_join_graph(documents)
        table_index: Dict[str, SchemaTableMetadata] = {}

        for document in documents:
            domain = document.get("domain", "")
            for table in document.get("tables", []):
                name = table.get("name")
                if name:
                    table_index[name] = SchemaTableMetadata(domain=domain, table=table)

        self._schema_documents = documents
        self._schema_join_graph = join_graph
        self._schema_table_index = table_index

    def _joinable_tables(self, table_name: str) -> List[str]:
        self._ensure_schema_metadata()
        assert self._schema_join_graph is not None
        return list(self._schema_join_graph.get(table_name, []))

    def _table_metadata(self, table_name: str) -> Optional[SchemaTableMetadata]:
        self._ensure_schema_metadata()
        assert self._schema_table_index is not None
        return self._schema_table_index.get(table_name)

    def _table_details(self, table_name: str) -> Optional[TableMetadata]:
        meta = self._table_metadata(table_name)
        if not meta:
            return None

        table = meta.table
        columns_details: List[ColumnMetadata] = []
        primary_keys: List[str] = []

        for column in table.get("columns", []):
            name = column.get("name")
            if not name:
                continue

            is_pk = bool(column.get("is_primary_key"))
            if is_pk:
                primary_keys.append(name)

            columns_details.append(
                ColumnMetadata(
                    name=name,
                    type=column.get("type"),
                    description=column.get("description"),
                    is_primary_key=is_pk,
                    is_foreign_key=bool(column.get("is_foreign_key")),
                    references=list(column.get("references") or []),
                )
            )

        return TableMetadata(
            domain=meta.domain or None,
            description=table.get("description"),
            columns=columns_details,
            primary_keys=primary_keys,
            tags=list(table.get("tags") or []),
        )

    def _fallback_table_hit(self, table_name: str) -> Optional[SchemaHit]:
        meta = self._table_metadata(table_name)
        if not meta:
            return None

        text = _format_schema_table(
            meta.domain,
            meta.table,
            join_graph=self._schema_join_graph,
        )
        payload = {
            "context": text,
            "source": "schema_json",
            "table": table_name,
            "metadata": self._table_details(table_name),
        }
        return SchemaHit(text=text, raw=payload, table=table_name)

    def _group_schema_hits(
        self, results: Sequence[Any]
    ) -> tuple[Dict[str, List[SchemaHit]], List[SchemaHit]]:
        grouped: Dict[str, List[SchemaHit]] = {}
        leftovers: List[SchemaHit] = []

        for result in results:
            text = _extract_text(result)
            table_name = _parse_table_name(text)
            hit = SchemaHit(text=text, raw=result, table=table_name)
            if table_name:
                grouped.setdefault(table_name, []).append(hit)
            else:
                leftovers.append(hit)

        return grouped, leftovers

    def _merge_schema_results(
        self,
        primary: Sequence[SchemaPrimaryEntry],
        related: Mapping[str, SchemaRelatedEntry],
        limit: Optional[int],
    ) -> List[SchemaCombinedEntry]:
        merged: List[SchemaCombinedEntry] = []
        seen: set[str] = set()

        def build_entry(
            table_name: str,
            primary_entry: Optional[SchemaPrimaryEntry],
            related_entry: Optional[SchemaRelatedEntry],
        ) -> SchemaCombinedEntry:
            joinable = (
                primary_entry.joinable_tables if primary_entry else self._joinable_tables(table_name)
            )
            metadata = primary_entry.metadata if primary_entry else None
            if metadata is None and related_entry:
                metadata = related_entry.metadata

            return SchemaCombinedEntry(
                table=table_name,
                metadata=metadata,
                joinable_tables=joinable,
                primary_hits=primary_entry.hits if primary_entry else [],
                primary_text=primary_entry.text if primary_entry else [],
                related_hits=related_entry.hits if related_entry else [],
                related_text=related_entry.text if related_entry else [],
                related_sources=related_entry.sources if related_entry else [],
                related_fallback=related_entry.fallback if related_entry else False,
            )

        for entry in primary:
            table_name = entry.table
            related_entry = related.get(table_name)
            merged.append(build_entry(table_name, entry, related_entry))
            seen.add(table_name)

        for table_name, related_entry in related.items():
            if table_name in seen:
                continue
            merged.append(build_entry(table_name, None, related_entry))
            seen.add(table_name)

        if limit is not None:
            return merged[: max(limit, 0)]
        return merged

    async def _execute_query_request(self, request: QueryRequest) -> Dict[str, Any]:
        kind = (request.kind or "schema").lower()

        if kind == "schema":
            related_top_k = request.related_top_k if request.include_related else 0
            payload = await self.schema_with_related_tables(
                request.text,
                top_k=request.top_k,
                related_top_k=related_top_k,
                n=request.n,
            )
            return SchemaQueryResult(
                query=request.text,
                requested_n=request.n,
                top_k=request.top_k,
                related_top_k=related_top_k,
                **payload.model_dump(),
            )

        if kind == "finance":
            top_k = max(request.top_k, 0)
            n = request.n if request.n is not None else top_k
            raw_results = await self.search_finance(
                request.text,
                top_k=top_k,
                query_type=request.query_type,
            )

            if isinstance(raw_results, list):
                primary_items = [
                    FinanceItem(raw=item, text=_extract_text(item))
                    for item in raw_results
                ]
            else:
                primary_items = [FinanceItem(raw=raw_results, text=_extract_text(raw_results))]

            combined = primary_items[: max(n, 0)] if n is not None else list(primary_items)

            return FinanceQueryResult(
                query=request.text,
                requested_n=request.n,
                top_k=top_k,
                primary=list(primary_items),
                combined=list(combined),
            )

        raise ValueError(f"Unsupported query kind: {request.kind}")

    async def batch_query(self, requests: Sequence[QueryRequest]) -> List[QueryResult]:
        if not requests:
            return []

        tasks = [self._execute_query_request(request) for request in requests]
        return await asyncio.gather(*tasks)

    async def search_finance(
        self,
        question: str,
        *,
        top_k: int = 10,
        query_type: Optional[str] = None,
    ) -> Any:
        return await self._search(
            question=question,
            spec=self.finance_spec,
            query_type=query_type,
            top_k=top_k,
        )

    async def search_schema(
        self,
        question: str,
        *,
        top_k: int = 10,
        query_type: Optional[str] = None,
    ) -> Any:
        return await self._search(
            question=question,
            spec=self.schema_spec,
            query_type=query_type,
            top_k=top_k,
        )

    async def _fetch_schema_table(self, table_name: str, top_k: int) -> Sequence[Any]:
        prompt = f"TABLE: {table_name}"
        return await self._search(
            question=prompt,
            spec=self.schema_spec,
            query_type="CHUNKS",
            top_k=top_k,  
        )

    async def schema_with_related_tables(
        self,
        question: str,
        *,
        top_k: int = 5,
        related_top_k: int = 3,
        n: Optional[int] = None,
    ) -> SchemaQueryPayload:
        primary_raw = await self.search_schema(question, top_k=top_k)
        grouped, leftovers = self._group_schema_hits(primary_raw)

        related_plan: Dict[str, set[str]] = {}
        for table_name in grouped:
            for related_table in self._joinable_tables(table_name):
                related_plan.setdefault(related_table, set()).add(table_name)

        to_fetch = {table: sources for table, sources in related_plan.items() if table not in grouped}
        fetched_map: Dict[str, Sequence[Any]] = {}

        if to_fetch:
            table_keys = list(to_fetch.keys())
            fetch_results = await asyncio.gather(
                *(self._fetch_schema_table(table, related_top_k) for table in table_keys),
                return_exceptions=True,
            )
            for table, result in zip(table_keys, fetch_results):
                if isinstance(result, Exception):  # pragma: no cover - defensive
                    fetched_map[table] = []
                else:
                    fetched_map[table] = result

        related_payload: Dict[str, SchemaRelatedEntry] = {}
        for table, sources in related_plan.items():
            if table in grouped:
                hits = grouped[table]
            else:
                raw_results = fetched_map.get(table, [])
                table_grouped, _ = self._group_schema_hits(raw_results)
                hits = table_grouped.get(table, [])
                if not hits:
                    fallback = self._fallback_table_hit(table)
                    if fallback:
                        hits = [fallback]

            if not hits:
                continue

            fallback_used = any(
                isinstance(hit.raw, dict) and hit.raw.get("source") == "schema_json"
                for hit in hits
            )

            related_payload[table] = SchemaRelatedEntry(
                sources=sorted(sources),
                hits=[hit.raw for hit in hits],
                text=[hit.text for hit in hits],
                fallback=fallback_used,
                metadata=self._table_details(table),
            )

        primary_payload = [
            SchemaPrimaryEntry(
                table=table_name,
                joinable_tables=self._joinable_tables(table_name),
                hits=[hit.raw for hit in hits],
                text=[hit.text for hit in hits],
                metadata=self._table_details(table_name),
            )
            for table_name, hits in grouped.items()
        ]

        combined_limit = n if n is not None else top_k + max(related_top_k, 0)
        combined = self._merge_schema_results(primary_payload, related_payload, combined_limit)

        return SchemaQueryPayload(
            primary=primary_payload,
            related=related_payload,
            combined=combined,
            unmapped_results=[hit.raw for hit in leftovers],
            unmapped_text=[hit.text for hit in leftovers],
        )

    async def graph_completion(self, question: str, top_k: int = 10) -> Any:
        return await self.search_finance(question, top_k=top_k, query_type="GRAPH_COMPLETION")

    async def chunks(self, question: str, top_k: int = 10) -> Any:
        return await self.search_schema(question, top_k=top_k, query_type="CHUNKS")

    def search_finance_sync(
        self,
        question: str,
        *,
        top_k: int = 10,
        query_type: Optional[str] = None,
    ) -> Any:
        return asyncio.run(self.search_finance(question, top_k=top_k, query_type=query_type))

    def search_schema_sync(
        self,
        question: str,
        *,
        top_k: int = 10,
        query_type: Optional[str] = None,
    ) -> Any:
        return asyncio.run(self.search_schema(question, top_k=top_k, query_type=query_type))

    def schema_with_related_tables_sync(
        self,
        question: str,
        *,
        top_k: int = 5,
        related_top_k: int = 3,
        n: Optional[int] = None,
    ) -> SchemaQueryPayload:
        return asyncio.run(
            self.schema_with_related_tables(
                question=question,
                top_k=top_k,
                related_top_k=related_top_k,
                n=n,
            )
        )

    def graph_completion_sync(self, question: str, top_k: int = 10) -> Any:
        return asyncio.run(self.graph_completion(question, top_k=top_k))

    def chunks_sync(self, question: str, top_k: int = 10) -> Any:
        return asyncio.run(self.chunks(question, top_k=top_k))

    def batch_query_sync(self, requests: Sequence[QueryRequest]) -> List[QueryResult]:
        return asyncio.run(self.batch_query(requests))

    async def search_company(
        self,
        question: str,
        *,
        group_level_id: str,
        top_k: int = 10,
        query_type: Optional[str] = None,
    ) -> Any:
        """Retrieve company-specific knowledge, scoped to the given tenant.

        Tenant isolation is enforced at the Qdrant level by injecting a
        ``dataset_name`` payload filter before delegating to cognee.search.
        Raises ``ValueError`` if ``group_level_id`` is empty.
        """
        if not group_level_id or not str(group_level_id).strip():
            raise ValueError(
                "search_company requires a non-empty group_level_id; refusing to query "
                "shared company_kb collection without tenant scoping."
            )

        dataset = f"{COMPANY_DATASET_PREFIX}{group_level_id}"
        spec = CollectionSpec(
            dataset=dataset,
            namespace=COMPANY_NAMESPACE,
            default_query_type="CHUNKS",
        )

        from qdrant_client.http import models as qmodels
        tenant_filter = qmodels.Filter(
            must=[
                qmodels.FieldCondition(
                    key="tags.group_level_id",
                    match=qmodels.MatchValue(value=group_level_id),
                )
            ]
        )

        filter_token = set_payload_filter(tenant_filter)
        try:
            return await self._search(
                question=question,
                spec=spec,
                query_type=query_type,
                top_k=top_k,
            )
        finally:
            reset_payload_filter(filter_token)

    def search_company_sync(
        self,
        question: str,
        *,
        group_level_id: str,
        top_k: int = 10,
        query_type: Optional[str] = None,
    ) -> Any:
        return asyncio.run(
            self.search_company(
                question,
                group_level_id=group_level_id,
                top_k=top_k,
                query_type=query_type,
            )
        )


__all__ = [
    "KnowledgeService",
    "CollectionSpec",
    "FINANCE_SPEC",
    "SCHEMA_SPEC",
    "COMPANY_NAMESPACE",
    "COMPANY_DATASET_PREFIX",
    "COMPANY_DATASET_PAYLOAD_KEY",
    "QueryRequest",
    "SchemaQueryResult",
    "FinanceQueryResult",
    "SchemaQueryPayload",
]
