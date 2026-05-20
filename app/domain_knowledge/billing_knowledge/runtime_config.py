"""Runtime configuration helpers for Billing KB Cognee usage."""

from __future__ import annotations

import os
import asyncio
from pathlib import Path

_setup_lock: asyncio.Lock | None = None
_setup_complete = False


def configure_billing_cognee_runtime() -> Path:
    """Ensure Cognee uses writable project-local runtime directories.

    Cognee defaults its system SQLite store relative to the installed package in
    some execution contexts. In this app that can point inside site-packages,
    which is not a reliable writable runtime location. Set explicit root
    directories before importing/running Cognee.
    """
    project_root = Path(__file__).resolve().parents[3]
    runtime_root = Path(
        os.getenv("BILLING_KB_COGNEE_ROOT")
        or os.getenv("COGNEE_RUNTIME_ROOT")
        or project_root / "tmp" / "cognee"
    ).resolve()

    system_root = Path(os.getenv("SYSTEM_ROOT_DIRECTORY") or runtime_root / ".cognee_system")
    data_root = Path(os.getenv("DATA_ROOT_DIRECTORY") or runtime_root / ".data_storage")
    cache_root = Path(os.getenv("CACHE_ROOT_DIRECTORY") or runtime_root / ".cognee_cache")

    for path in (
        runtime_root,
        system_root,
        system_root / "databases",
        data_root,
        cache_root,
    ):
        path.mkdir(parents=True, exist_ok=True)

    os.environ["SYSTEM_ROOT_DIRECTORY"] = str(system_root)
    os.environ["DATA_ROOT_DIRECTORY"] = str(data_root)
    os.environ["CACHE_ROOT_DIRECTORY"] = str(cache_root)

    # If Cognee was imported before these env vars were set, clear the cached
    # config so the next search/ingestion call re-reads the corrected paths.
    try:
        from cognee.base_config import get_base_config

        get_base_config.cache_clear()
    except Exception:
        pass

    return runtime_root


async def ensure_billing_cognee_setup() -> None:
    """Initialize Cognee metadata storage for Billing KB runtime usage.

    Cognee's search path reads user/dataset metadata before retrieval. A fresh
    project-local runtime directory therefore needs Cognee setup once before the
    first search or ingestion call.
    """
    global _setup_complete, _setup_lock

    if _setup_complete:
        return

    configure_billing_cognee_runtime()

    if _setup_lock is None:
        _setup_lock = asyncio.Lock()

    async with _setup_lock:
        if _setup_complete:
            return

        from cognee.modules.engine.operations.setup import setup

        await setup()
        _setup_complete = True
