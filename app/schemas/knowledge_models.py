"""Pydantic schemas for knowledge service inputs and outputs."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field


class ColumnMetadata(BaseModel):
    name: str
    type: Optional[str] = None
    description: Optional[str] = None
    is_primary_key: bool = False
    is_foreign_key: bool = False
    references: List[str] = Field(default_factory=list)


class TableMetadata(BaseModel):
    domain: Optional[str] = None
    description: Optional[str] = None
    columns: List[ColumnMetadata] = Field(default_factory=list)
    primary_keys: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)


class SchemaPrimaryEntry(BaseModel):
    table: str
    joinable_tables: List[str] = Field(default_factory=list)
    hits: List[Any] = Field(default_factory=list)
    text: List[str] = Field(default_factory=list)
    metadata: Optional[TableMetadata] = None


class SchemaRelatedEntry(BaseModel):
    sources: List[str] = Field(default_factory=list)
    hits: List[Any] = Field(default_factory=list)
    text: List[str] = Field(default_factory=list)
    fallback: bool = False
    metadata: Optional[TableMetadata] = None


class SchemaCombinedEntry(BaseModel):
    table: str
    metadata: Optional[TableMetadata] = None
    joinable_tables: List[str] = Field(default_factory=list)
    primary_hits: List[Any] = Field(default_factory=list)
    primary_text: List[str] = Field(default_factory=list)
    related_hits: List[Any] = Field(default_factory=list)
    related_text: List[str] = Field(default_factory=list)
    related_sources: List[str] = Field(default_factory=list)
    related_fallback: bool = False


class SchemaQueryPayload(BaseModel):
    primary: List[SchemaPrimaryEntry] = Field(default_factory=list)
    related: Dict[str, SchemaRelatedEntry] = Field(default_factory=dict)
    combined: List[SchemaCombinedEntry] = Field(default_factory=list)
    unmapped_results: List[Any] = Field(default_factory=list)
    unmapped_text: List[str] = Field(default_factory=list)


class SchemaQueryResult(SchemaQueryPayload):
    query: str
    kind: Literal["schema"] = "schema"
    requested_n: Optional[int] = None
    top_k: int
    related_top_k: int


class FinanceItem(BaseModel):
    raw: Any
    text: str
    origin: Literal["primary"] = "primary"


class FinanceQueryResult(BaseModel):
    query: str
    kind: Literal["finance"] = "finance"
    requested_n: Optional[int] = None
    top_k: int
    related_top_k: int = 0
    primary: List[FinanceItem] = Field(default_factory=list)
    related: List[Any] = Field(default_factory=list)
    combined: List[FinanceItem] = Field(default_factory=list)
    unmapped_results: List[Any] = Field(default_factory=list)
    unmapped_text: List[str] = Field(default_factory=list)


class QueryRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    kind: Literal["schema", "finance"] = "schema"
    top_k: int = Field(default=5, ge=0)
    related_top_k: int = Field(default=3, ge=0)
    n: Optional[int] = Field(default=None, ge=0)
    include_related: bool = True
    query_type: Optional[str] = None


QueryResult = Union[SchemaQueryResult, FinanceQueryResult]


__all__ = [
    "ColumnMetadata",
    "TableMetadata",
    "SchemaPrimaryEntry",
    "SchemaRelatedEntry",
    "SchemaCombinedEntry",
    "SchemaQueryPayload",
    "SchemaQueryResult",
    "FinanceItem",
    "FinanceQueryResult",
    "QueryRequest",
    "QueryResult",
]
