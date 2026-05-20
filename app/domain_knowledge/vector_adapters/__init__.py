"""Helper utilities for registering community vector adapters."""

import os
from contextvars import ContextVar
from functools import lru_cache
from urllib.parse import urlparse
from typing import Dict, Any, Optional

from cognee.infrastructure.databases.vector.config import get_vectordb_config


def ensure_qdrant_adapter_registered() -> None:
    """Register the Qdrant adapter when VECTOR_DB_PROVIDER requests it."""

    if os.getenv("VECTOR_DB_PROVIDER", "").lower() != "qdrant":
        return

    register_qdrant_adapter()


# ---------------------------------------------------------------------------
# Collection namespace ContextVar (existing — do not remove)
# ---------------------------------------------------------------------------

collection_namespace_context: ContextVar[str | None] = ContextVar(
    "qdrant_collection_namespace", default=None
)


def build_vector_config(collection_namespace: Optional[str] = None) -> Dict[str, Any]:
    """Merge current vector DB settings with an optional namespace."""

    base_config = get_vectordb_config().to_dict()
    vector_path = os.getenv("VECTOR_DB_PATH") or os.getenv("QDRANT_PATH")
    vector_url = os.getenv("VECTOR_DB_URL") or os.getenv("QDRANT_URL")

    if vector_path:
        base_config["vector_db_url"] = vector_path
    elif vector_url:
        base_config["vector_db_url"] = vector_url
        parsed = urlparse(vector_url)
        if parsed.port:
            base_config["vector_db_port"] = str(parsed.port)

    return base_config


def set_collection_namespace(namespace: Optional[str]):
    if namespace is None:
        return None
    return collection_namespace_context.set(namespace)


def reset_collection_namespace(token):
    if token is not None:
        collection_namespace_context.reset(token)


# ---------------------------------------------------------------------------
# Dataset ContextVar — set during ingestion so index_data_points can tag
# every indexed point with the Cognee dataset name for tenant isolation.
# ---------------------------------------------------------------------------

dataset_context: ContextVar[str | None] = ContextVar(
    "qdrant_dataset_name", default=None
)


def set_dataset(name: Optional[str]):
    """Return a token that can be passed to reset_dataset."""
    if name is None:
        return None
    return dataset_context.set(name)


def reset_dataset(token) -> None:
    if token is not None:
        dataset_context.reset(token)


# ---------------------------------------------------------------------------
# Payload filter ContextVar — set at query time to enforce tenant isolation.
# ---------------------------------------------------------------------------

try:
    from qdrant_client.http import models as _qmodels
    _FilterType = Optional[_qmodels.Filter]
except Exception:  # qdrant_client not installed yet during import
    _FilterType = None  # type: ignore[assignment]

payload_filter_context: ContextVar[Any] = ContextVar(
    "qdrant_payload_filter", default=None
)


def set_payload_filter(flt) -> Any:
    """Set an active Qdrant Filter for the current async context.  Returns a reset token."""
    if flt is None:
        return None
    return payload_filter_context.set(flt)


def reset_payload_filter(token) -> None:
    if token is not None:
        payload_filter_context.reset(token)


@lru_cache(maxsize=1)
def register_qdrant_adapter() -> None:
    try:
        import qdrant_client  # noqa: F401  # ensure dependency is present
    except ImportError as exc:  # pragma: no cover - informative error path
        raise ImportError(
            "The 'qdrant-client' package is required for Qdrant support. "
            "Install it with `pip install qdrant-client`."
        ) from exc

    from cognee.infrastructure.databases.vector import use_vector_adapter

    from .qdrant_adapter import QDrantAdapter

    use_vector_adapter("qdrant", QDrantAdapter)
