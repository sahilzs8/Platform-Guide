"""
Hindsight Service — singleton for Hindsight client and memory/mental-model operations.
Uses hindsight-client >= 0.4.x. Mental model calls use the client's async API directly
so asyncio.timeout() runs inside a task (to_thread would trigger "Timeout context manager
should be used inside a task").
"""

import asyncio
import atexit
import inspect
import os
from typing import Any, Optional

from app.services.logging_service import get_logger

logger = get_logger(__name__)

HINDSIGHT_RETAIN_CUSTOM_INSTRUCTIONS = """
You are a user preference extractor.

Given a conversation, extract preferences that are:
- Reusable across future sessions
- Stated explicitly OR strongly implied by corrections/rewrites
- Generalized (not tied to one specific task)

Before extracting, ask: would this apply if the user returned with a completely different task? If no, skip it.

Skip anything that is:
- A one-time request
- Task-specific and not reusable
- Ambiguous with no clear signal
""".strip()

try:
    from hindsight_client import Hindsight
    HINDSIGHT_AVAILABLE = True
except ImportError as e:
    logger.warning("[Hindsight Service] Hindsight client not available. Install with: pip install hindsight-client")
    logger.debug("[Hindsight Service] Import error: %s", e)
    HINDSIGHT_AVAILABLE = False
    Hindsight = None

try:
    from hindsight_client_api.models import create_mental_model_request, mental_model_trigger
    _HAVE_MENTAL_MODEL_MODELS = True
except ImportError:
    _HAVE_MENTAL_MODEL_MODELS = False


class HindsightService:
    """Singleton for Hindsight client and mental-model operations."""

    _instance: Optional["HindsightService"] = None
    _client: Optional["Hindsight"] = None

    def __new__(cls) -> "HindsightService":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        if not hasattr(self, "_initialized"):
            self._initialized = True
            self._shutdown_registered = False
            self._base_url = os.getenv("HINDSIGHT_API_URL", "http://localhost:8888")
            self._api_key = os.getenv("HINDSIGHT_API_KEY")
            self._dashboard_url = os.getenv("HINDSIGHT_DASHBOARD_URL", "http://localhost:9999/dashboard")
            # Configure retain extraction behavior for the Hindsight API
            os.environ.setdefault("HINDSIGHT_API_RETAIN_EXTRACTION_MODE", "custom")
            os.environ.setdefault("HINDSIGHT_API_RETAIN_CUSTOM_INSTRUCTIONS", HINDSIGHT_RETAIN_CUSTOM_INSTRUCTIONS)
            logger.info("[Hindsight Service] Resolved API URL: %s (storage uses this)", self._base_url)
            logger.info("[Hindsight Service] Dashboard URL: %s", self._dashboard_url)
            # if "localhost" not in self._base_url and "127.0.0.1" not in self._base_url:
            #     logger.warning(
            #         "[Hindsight Service] Using REMOTE Hindsight at %s — for local, set HINDSIGHT_API_URL=http://localhost:8888 in .env",
            #         self._base_url,
            #     )

    def get_client(self) -> Optional["Hindsight"]:
        """Return the Hindsight client, or None if unavailable."""
        if not HINDSIGHT_AVAILABLE:
            return None
        if self._client is None:
            try:
                self._client = Hindsight(base_url=self._base_url, api_key=self._api_key)
                logger.info("[Hindsight Service] Created Hindsight client for %s", self._base_url)
            except Exception as e:
                logger.error("[Hindsight Service] Failed to create client: %s", e, exc_info=True)
                return None
            if self._client:
                # create_bank() is sync and uses run_until_complete() — cannot call when event loop is already running (e.g. inside FastAPI/uvicorn).
                try:
                    asyncio.get_running_loop()
                    logger.debug("[Hindsight Service] Skipping user_preferences bank creation (async context; bank created on first use if needed)")
                except RuntimeError:
                    try:
                        self._client.create_bank(
                            bank_id="user_preferences",
                            name="User General Preferences",
                            mission=(
                                "Prioritize business rules, domain definitions, and standing user preferences "
                                "for reconciliation and reporting tasks. Deprioritize session-specific events."
                            ),
                        )
                        logger.info("[Hindsight Service] Created/updated user_preferences bank")
                    except Exception as e:
                        logger.error("[Hindsight Service] Failed to create/update preferences bank: %s", e, exc_info=True)
            if not self._shutdown_registered:
                # Best-effort process-exit cleanup (workers/app replicas each own a singleton client).
                atexit.register(self.close)
                self._shutdown_registered = True

        return self._client

    async def aclose(self) -> None:
        """Close Hindsight client resources from async shutdown paths."""
        if not HINDSIGHT_AVAILABLE:
            return
        client = self._client
        if client is None:
            return
        try:
            aclose_fn = getattr(client, "aclose", None)
            if callable(aclose_fn):
                await aclose_fn()
                logger.info("[Hindsight Service] Closed Hindsight client via aclose()")
                return

            close_fn = getattr(client, "close", None)
            if callable(close_fn):
                maybe_awaitable = close_fn()
                if inspect.isawaitable(maybe_awaitable):
                    await maybe_awaitable
                logger.info("[Hindsight Service] Closed Hindsight client via close()")
        except Exception as e:
            logger.warning("[Hindsight Service] Error closing Hindsight client asynchronously: %s", e)
        finally:
            self._client = None
            HindsightService._client = None

    def close(self) -> None:
        """Best-effort synchronous close (safe for process-exit handlers)."""
        if not HINDSIGHT_AVAILABLE:
            return
        client = self._client
        if client is None:
            return
        try:
            close_fn = getattr(client, "close", None)
            if callable(close_fn):
                maybe_awaitable = close_fn()
                if inspect.isawaitable(maybe_awaitable):
                    try:
                        loop = asyncio.get_running_loop()
                        loop.create_task(maybe_awaitable)
                    except RuntimeError:
                        asyncio.run(maybe_awaitable)
                logger.debug("[Hindsight Service] Closed Hindsight client via close()")
            else:
                aclose_fn = getattr(client, "aclose", None)
                if callable(aclose_fn):
                    try:
                        loop = asyncio.get_running_loop()
                        loop.create_task(aclose_fn())
                    except RuntimeError:
                        asyncio.run(aclose_fn())
                    logger.debug("[Hindsight Service] Closed Hindsight client via aclose()")
        except Exception as e:
            logger.warning("[Hindsight Service] Error closing Hindsight client: %s", e)
        finally:
            self._client = None
            HindsightService._client = None

    # Mental models — use client async API so timeout() runs inside a task

    async def list_mental_models_async(self, bank_id: str, tags: Optional[list[str]] = None):
        client = self.get_client()
        if not client:
            return None
        return await client._mental_models_api.list_mental_models(bank_id, tags=tags)

    async def create_mental_model_async(
        self,
        bank_id: str,
        name: str,
        source_query: str,
        tags: Optional[list[str]] = None,
        max_tokens: Optional[int] = None,
        trigger: Optional[dict[str, Any]] = None,
    ):
        client = self.get_client()
        if not client:
            return None
        if not _HAVE_MENTAL_MODEL_MODELS:
            return await asyncio.to_thread(
                client.create_mental_model,
                bank_id=bank_id,
                name=name,
                source_query=source_query,
                tags=tags,
                max_tokens=max_tokens,
                trigger=trigger,
            )
        trigger_obj = mental_model_trigger.MentalModelTrigger(**trigger) if trigger else None
        req = create_mental_model_request.CreateMentalModelRequest(
            name=name,
            source_query=source_query,
            tags=tags,
            max_tokens=max_tokens,
            trigger=trigger_obj,
        )
        return await client._mental_models_api.create_mental_model(bank_id, req)

    async def refresh_mental_model_async(self, bank_id: str, mental_model_id: str):
        client = self.get_client()
        if not client:
            return None
        return await client._mental_models_api.refresh_mental_model(bank_id, mental_model_id)
