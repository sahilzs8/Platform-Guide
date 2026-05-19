"""Company-specific knowledge ingestion for Qdrant-backed multi-tenant KB."""

from .ingest_company_knowledge import (
    COMPANY_COLLECTION,
    COMPANY_DATASET_PREFIX,
    ingest_company_documents,
    ingest_company_documents_sync,
)

__all__ = [
    "COMPANY_COLLECTION",
    "COMPANY_DATASET_PREFIX",
    "ingest_company_documents",
    "ingest_company_documents_sync",
]
