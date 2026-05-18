"""
Mem0 memory manager configured to use Qdrant as the vector database.

This module defines ``Mem0QdrantMemory``, a thin wrapper around the official
``mem0`` Python SDK configured to use Qdrant. It exposes a compact surface for
adding, searching, updating, and listing memories while keeping two collections:

- Condensed: distilled/context memories.
- Raw: verbatim messages for recency and audits.

Public methods retained for compatibility: add/add_async, search, update,
delete, get, get_all, history, reset, insert/insert_async, get_recent,
get_summary, get_summary_by, get_recent_by, close.
"""

from __future__ import annotations
from typing import Any, Dict, Iterable, List, Optional, Tuple
import os
import asyncio
import logging
from threading import Lock
from mem0 import Memory
try:
    # Native async client (available in newer mem0 versions)
    from mem0 import AsyncMemory  # type: ignore
except Exception:  # pragma: no cover - optional dependency across versions
    AsyncMemory = None  # type: ignore

extraction_prompt = """
You extract ETL workflow facts and actionable instructions exchanged between a user and an ETL agent.

Return STRICT JSON only. Requirements:
- Output exactly one top-level object with key "facts".
- Use DOUBLE QUOTES for all keys AND string values (valid JSON). No single quotes.
- Do NOT include any prose, code fences, or extra keys. Output JSON only.

Examples (input → output):

Input: Hi.
Output: {"facts": []}

Input: The file looks fine.
Output: {"facts": []}

Input: The header is around row 50.
Output: {"facts": ["Header is around row 50"]}

Input: Drop column 10 and rename amt to amount.
Output: {"facts": ["Drop column 10", "Rename column amt to amount"]}

Input: Create derived column gross_margin = revenue - cogs.
Output: {"facts": ["Create derived column gross_margin = revenue - cogs"]}

Input: Filter out rows where status = 'cancelled'.
Output: {"facts": ["Filter rows where status = 'cancelled'"]}

Input: Join on order_id and sku.
Output: {"facts": ["Join on order_id and sku"]}
"""

class Mem0QdrantMemory:
    """High‑level wrapper around mem0 configured with a Qdrant vector store.

    Embeddings are enforced to use Azure OpenAI only. Any provided embedder
    configuration is ignored; the Azure settings are taken from environment
    variables and applied to both condensed and raw mem0 instances.
    """

    _shared_lock: Lock = Lock()
    _shared_instances: Dict[str, "Mem0QdrantMemory"] = {}
    _shared_refcounts: Dict[str, int] = {}

    def _require_azure_embedder_from_env(self) -> Dict[str, Any]:
        """Return Azure OpenAI embedder config from env or raise a clear error.
        """
        api_key = os.environ.get("AZURE_AI_API_KEY")
        # Accept either AZURE_AI_API_BASE or EMBEDDING_AZURE_ENDPOINT for endpoint
        endpoint = os.environ.get("AZURE_AI_API_BASE") 
        deployment = os.environ.get("EMBEDDING_AZURE_DEPLOYMENT")
        api_version = os.environ.get("EMBEDDING_AZURE_API_VERSION")

        missing = []
        if not api_key:
            missing.append("AZURE_AI_API_KEY")
        if not endpoint:
            # Mention both accepted env var names for clarity
            missing.append("AZURE_AI_API_BASE/EMBEDDING_AZURE_ENDPOINT")
        if not deployment:
            missing.append("EMBEDDING_AZURE_DEPLOYMENT")
        if not api_version:
            missing.append("EMBEDDING_AZURE_API_VERSION")
        if missing:
            raise ValueError(
                "Azure embeddings required but missing env vars: " + ", ".join(missing)
            )

        return {
            "provider": "azure_openai",
            "config": {
                "model": deployment,
                "azure_kwargs": {
                    "azure_endpoint": endpoint,
                    "azure_deployment": deployment,
                    "api_key": api_key,
                    "api_version": api_version,
                },
            },
        }

    def _require_azure_llm_from_env(self) -> Dict[str, Any]:
        """Return Azure OpenAI LLM config from env or raise a clear error.

        """
        api_key = (os.environ.get("AZURE_AI_API_KEY"))
        # Accept either AZURE_AI_API_BASE, LLM_AZURE_ENDPOINT, or EMBEDDING_AZURE_ENDPOINT for endpoint
        endpoint = (
            os.environ.get("AZURE_AI_API_BASE")
            or os.environ.get("LLM_AZURE_ENDPOINT")
            or os.environ.get("EMBEDDING_AZURE_ENDPOINT")
        )
        deployment = os.environ.get("LLM_AZURE_DEPLOYMENT")
        api_version = os.environ.get("LLM_AZURE_API_VERSION")

        missing = []
        if not api_key:
            missing.append("AZURE_AI_API_KEY")
        if not endpoint:
            # Mention both accepted env var names for clarity
            missing.append("AZURE_AI_API_BASE/LLM_AZURE_ENDPOINT")
        if not deployment:
            missing.append("LLM_AZURE_DEPLOYMENT")
        if not api_version:
            missing.append("LLM_AZURE_API_VERSION")
        if missing:
            raise ValueError(
                "Azure LLM required but missing env vars: " + ", ".join(missing)
            )

        return {
            "provider": "azure_openai",
            "config": {
                "model": deployment,
                "azure_kwargs": {
                    "azure_endpoint": endpoint,
                    "azure_deployment": deployment,
                    "api_key": api_key,
                    "api_version": api_version,
                },
            },
        }

    def __init__(
        self,
        *,
        collection_name: str = "omnizen_memories_condensed",
        host: str = "localhost",
        port: int = 6333,
        url: Optional[str] = None,
        embedding_model_dims: int = 1536,
        graph: Optional[Dict[str, Any]] = None,
        async_debug: bool = False,
        raw_collection_name: Optional[str] = None,
    ) -> None:
        """
        Initialise the mem0 memory with Qdrant backend.

        Args:
            collection_name: Name of the Qdrant collection for condensed memories.
            host: Qdrant host (used when ``url`` is not provided).
            port: Qdrant port (used when ``url`` is not provided).
            url: Full Qdrant URL including protocol, e.g.
                ``https://qdrant.example.com`` or ``http://localhost:6333``.
                When provided, ``host`` and ``port`` are ignored.
            embedding_model_dims: Dimensionality of the embedding model.
            graph: Optional graph memory configuration dictionary.
            raw_collection_name: Optional collection name for raw memories.
                Defaults to ``omnizen_memories_raw``.
        """
        self._shared_signature: Optional[str] = None

        raw_collection = raw_collection_name or "omnizen_memories_raw"

        qdrant_config: Dict[str, Any] = {
            "embedding_model_dims": embedding_model_dims,
        }
        if url:
            qdrant_config["url"] = url
        else:
            qdrant_config["host"] = host
            qdrant_config["port"] = port

        base_vector_config: Dict[str, Any] = {
            "provider": "qdrant",
            "config": qdrant_config,
        }


        condensed_config: Dict[str, Any] = {
            "vector_store": {
                **base_vector_config,
                "config": {
                    **base_vector_config["config"],
                    "collection_name": collection_name,
                },
            },
            "custom_fact_extraction_prompt": extraction_prompt,
        }

        raw_config: Dict[str, Any] = {
            "vector_store": {
                **base_vector_config,
                "config": {
                    **base_vector_config["config"],
                    "collection_name": raw_collection,
                },
            },
            "custom_fact_extraction_prompt": extraction_prompt,
        }

        azure_embedder = self._require_azure_embedder_from_env()
        azure_llm = self._require_azure_llm_from_env()

        for config in (condensed_config, raw_config):
            config["embedder"] = azure_embedder
            config["llm"] = azure_llm
            if graph:
                config["graph"] = graph

        # Persist configs for optional async client creation later
        self._condensed_config: Dict[str, Any] = condensed_config
        self._raw_config: Dict[str, Any] = raw_config

        self.condensed_memory = Memory.from_config(condensed_config)
        self.raw_memory = Memory.from_config(raw_config)

        # Async mem0 clients (lazily initialised when used and if available)
        self._async_condensed_memory = None
        self._async_raw_memory = None
        # Debug flag for reporting which async backend is used
        self._async_debug = async_debug
        self._async_backend_reported = False
        self._logger = logging.getLogger(__name__)

    @classmethod
    def acquire_shared(cls, **kwargs: Any) -> "Mem0QdrantMemory":
        """Return a cached Mem0QdrantMemory for the supplied configuration."""

        signature = cls._config_signature(kwargs)
        if signature is None:
            return cls(**kwargs)

        with cls._shared_lock:
            existing = cls._shared_instances.get(signature)
            if existing is not None:
                cls._shared_refcounts[signature] = cls._shared_refcounts.get(signature, 0) + 1
                return existing

            instance = cls(**kwargs)
            instance._shared_signature = signature
            cls._shared_instances[signature] = instance
            cls._shared_refcounts[signature] = cls._shared_refcounts.get(signature, 0) + 1
            return instance

    @classmethod
    def release_shared(cls, instance: "Mem0QdrantMemory") -> None:
        """Release a reference obtained via ``acquire_shared``."""

        signature = getattr(instance, "_shared_signature", None)
        if not signature:
            instance._shutdown()
            return

        should_close = False
        with cls._shared_lock:
            stored = cls._shared_instances.get(signature)
            refcount = cls._shared_refcounts.get(signature)
            if stored is not instance or refcount is None:
                should_close = True
            elif refcount > 1:
                cls._shared_refcounts[signature] = refcount - 1
                return
            else:
                cls._shared_refcounts.pop(signature, None)
                cls._shared_instances.pop(signature, None)
                should_close = True

        if should_close:
            instance._shared_signature = None
            instance._shutdown()

    @staticmethod
    def _config_signature(config: Dict[str, Any]) -> Optional[str]:
        try:
            items = tuple((key, repr(config[key])) for key in sorted(config.keys()))
        except Exception:
            return None
        return str(items)

    async def _ensure_async_clients(self) -> None:
        """Initialise native mem0 AsyncMemory clients if supported.

        Creates async clients on first use using the same configs as the
        synchronous clients. No-op if AsyncMemory is unavailable.
        """
        if AsyncMemory is None:  # type: ignore
            return
        created = False
        if self._async_condensed_memory is None:
            self._async_condensed_memory = await AsyncMemory.from_config(  # type: ignore
                config_dict=self._condensed_config
            )
            created = True
        if self._async_raw_memory is None:
            self._async_raw_memory = await AsyncMemory.from_config(  # type: ignore
                config_dict=self._raw_config
            )
            created = True
        if created:
            self._logger.debug("[Mem0QdrantMemory] Initialised async clients for condensed+raw")

    # CRUD operations
    def add(
        self,
        messages: Iterable[Dict[str, str]] | str,
        *,
        user_id: str,
        run_id: str,
        agent_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        infer: bool = True,
    ) -> Any:
        """Add one or more messages to the condensed store via mem0.

        - If ``messages`` is a string, it is wrapped as an ``assistant`` message.
        - Both ``user_id`` and ``run_id`` are mandatory.
        """

        # Validate required parameters
        if not user_id or not run_id:
            raise ValueError("Both user_id and run_id must be provided.")

        # Normalise messages into the expected format
        if isinstance(messages, str):
            messages = [
                {
                    "role": "assistant",  # default role for plain strings
                    "content": messages,
                }
            ]

        result = self.condensed_memory.add(
            messages,
            user_id=user_id,
            agent_id=agent_id,
            run_id=run_id,
            metadata=metadata,
            infer=infer,
        )
        try:
            msg_count = len(messages)  # type: ignore[arg-type]
        except Exception:
            msg_count = None
        self._logger.debug(
            "[Mem0QdrantMemory] Added to condensed store (msgs=%s user_id=%s agent_id=%s run_id=%s infer=%s)",
            msg_count,
            user_id,
            agent_id,
            run_id,
            infer,
        )
        return result

    async def add_async(
        self,
        messages: Iterable[Dict[str, str]] | str,
        *,
        user_id: str,
        run_id: str,
        agent_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        infer: bool = True,
    ) -> Any:
        """Async add using mem0 AsyncMemory when available, else a thread pool.

        Both user_id and run_id are mandatory.
        """
        if AsyncMemory is not None:  # type: ignore
            if self._async_debug and not self._async_backend_reported:
                self._logger.debug("[Mem0QdrantMemory] Using native AsyncMemory for async add")
                self._async_backend_reported = True
            await self._ensure_async_clients()
            assert self._async_condensed_memory is not None
            result = await self._async_condensed_memory.add(  # type: ignore
                messages,
                user_id=user_id,
                agent_id=agent_id,
                run_id=run_id,
                metadata=metadata,
                infer=infer,
            )
            try:
                msg_count = len(messages)  # type: ignore[arg-type]
            except Exception:
                msg_count = None
            self._logger.debug(
                "[Mem0QdrantMemory] Async add to condensed complete (msgs=%s user_id=%s agent_id=%s run_id=%s)",
                msg_count,
                user_id,
                agent_id,
                run_id,
            )
            return result
        # Fallback
        if self._async_debug and not self._async_backend_reported:
            self._logger.debug("[Mem0QdrantMemory] Using thread fallback for async add")
            self._async_backend_reported = True
        res = await asyncio.to_thread(
            self.add,
            messages,
            user_id=user_id,
            agent_id=agent_id,
            run_id=run_id,
            metadata=metadata,
            infer=infer,
        )
        self._logger.debug(
            "[Mem0QdrantMemory] Async add via thread completed (user_id=%s agent_id=%s run_id=%s)",
            user_id,
            agent_id,
            run_id,
        )
        return res

    def search(
        self,
        query: str,
        *,
        user_id: str,
        run_id: str,
        agent_id: Optional[str] = None,
        filters: Optional[Dict[str, Any]] = None,
        top_k: Optional[int] = None,
    ) -> List[str]:
        """Search condensed memories with natural language and optional filters.

        Both user_id and run_id are mandatory.
        Returns up to ``top_k`` matching memory strings if provided.
        """

        # Validate required parameters
        if not user_id or not run_id:
            raise ValueError("Both user_id and run_id must be provided.")

        results = self.condensed_memory.search(
            query=query,
            user_id=user_id,
            agent_id=agent_id,
            run_id=run_id,
            filters=filters,
        )
        entries = self._normalise_result(results)
        if top_k is not None:
            entries = entries[:top_k]
        texts: List[str] = []
        for entry in entries:
            text = self._memory_content(entry)
            if isinstance(text, str):
                texts.append(text)
        self._logger.debug(
            "[Mem0QdrantMemory] Search completed (results=%d user_id=%s agent_id=%s run_id=%s top_k=%s filters_keys=%s)",
            len(texts),
            user_id,
            agent_id,
            run_id,
            top_k,
            list((filters or {}).keys()) if isinstance(filters, dict) else None,
        )
        return texts

    def update(self, memory_id: str, *, data: str) -> Any:
        """Update the textual content of an existing condensed memory."""
        res = self.condensed_memory.update(memory_id=memory_id, data=data)
        self._logger.debug("[Mem0QdrantMemory] Updated memory (memory_id=%s)", memory_id)
        return res

    def delete(
        self,
        *,
        memory_id: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> Any:
        """
        Delete a memory or a set of memories.
        * ``memory_id`` – delete a single memory
        * ``user_id`` – delete all memories for a user
        * ``agent_id`` – delete all memories for an agent
        * ``run_id`` – delete all memories for a run

        Args:
            memory_id: ID of the memory to delete.
            user_id: Delete all memories belonging to this user.
            agent_id: Delete all memories belonging to this agent.
            run_id: Delete all memories belonging to this run.

        Returns:
            The result from the corresponding mem0 delete call.
        """
        if memory_id:
            try:
                self.raw_memory.delete(memory_id=memory_id)
            except Exception:
                pass
            res = self.condensed_memory.delete(memory_id=memory_id)
            self._logger.debug("[Mem0QdrantMemory] Deleted memory by id (memory_id=%s)", memory_id)
            return res
        if user_id:
            try:
                self.raw_memory.delete_all(user_id=user_id)
            except Exception:
                pass
            res = self.condensed_memory.delete_all(user_id=user_id)
            self._logger.debug("[Mem0QdrantMemory] Deleted all memories for user (user_id=%s)", user_id)
            return res
        if agent_id:
            try:
                self.raw_memory.delete_all(agent_id=agent_id)
            except Exception:
                pass
            res = self.condensed_memory.delete_all(agent_id=agent_id)
            self._logger.debug("[Mem0QdrantMemory] Deleted all memories for agent (agent_id=%s)", agent_id)
            return res
        if run_id:
            try:
                self.raw_memory.delete_all(run_id=run_id)
            except Exception:
                pass
            res = self.condensed_memory.delete_all(run_id=run_id)
            self._logger.debug("[Mem0QdrantMemory] Deleted all memories for run (run_id=%s)", run_id)
            return res
        raise ValueError("At least one of memory_id, user_id, agent_id or run_id must be provided for deletion.")

    def get(self, memory_id: str) -> Any:
        """Retrieve a single memory by ID (condensed first, then raw)."""
        try:
            res = self.condensed_memory.get(memory_id)
            self._logger.debug("[Mem0QdrantMemory] Get memory from condensed (memory_id=%s)", memory_id)
            return res
        except Exception:
            res = self.raw_memory.get(memory_id)
            self._logger.debug("[Mem0QdrantMemory] Get memory from raw (memory_id=%s)", memory_id)
            return res

    def get_all(
        self,
        *,
        user_id: str,
        run_id: str,
        agent_id: Optional[str] = None,
    ) -> List[str]:
        """Retrieve all condensed memories for a given user and run.

        Both user_id and run_id are mandatory.
        """
        # Validate required parameters
        if not user_id or not run_id:
            raise ValueError("Both user_id and run_id must be provided.")
        
        result = self.condensed_memory.get_all(user_id=user_id, agent_id=agent_id, run_id=run_id)
        entries = self._normalise_result(result)
        texts: List[str] = []
        for entry in entries:
            text = self._memory_content(entry)
            if isinstance(text, str):
                texts.append(text)
        self._logger.debug(
            "[Mem0QdrantMemory] get_all returned %d items (user_id=%s agent_id=%s run_id=%s)",
            len(texts),
            user_id,
            agent_id,
            run_id,
        )
        return texts

    def history(self, memory_id: str) -> Any:
        """
        Retrieve the history of updates for a memory.

        Args:
            memory_id: Identifier of the memory.

        Returns:
            A list of prior versions or updates, as returned by mem0.Memory.history.
        """
        return self.condensed_memory.history(memory_id)

    def reset(self) -> Any:
        """
        Reset all memories in the collection. 

        Returns:
            The result from mem0.Memory.reset.
        """
        try:
            self.raw_memory.reset()
        except Exception:
            pass
        res = self.condensed_memory.reset()
        self._logger.debug("[Mem0QdrantMemory] Reset collections (condensed+raw)")
        return res

    # Compatibility methods
    def insert(
        self,
        *,
        role: str = "assistant",
        text: str,
        tags: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Insert a single message into both raw and condensed stores.

        Tags map to mem0 context (user_id, agent_id, run_id). All tags are
        persisted under metadata["tags"].
        """
        user_id, agent_id, run_id = self._context_from_tags(tags)

        base_meta: Dict[str, Any] = (metadata or {}).copy()
        base_meta.setdefault("tags", tags)
        message = {"role": role, "content": text}

        raw_result = self.raw_memory.add(
            [message],
            user_id=user_id,
            agent_id=agent_id,
            run_id=run_id,
            metadata=base_meta,
            infer=False,
        )

        condensed_result = self.condensed_memory.add(
            [message],
            user_id=user_id,
            agent_id=agent_id,
            run_id=run_id,
            metadata=base_meta,
            infer=True,
        )
        self._logger.debug(
            "[Mem0QdrantMemory] Inserted message into raw+condensed (user_id=%s agent_id=%s run_id=%s role=%s len=%d)",
            user_id,
            agent_id,
            run_id,
            role,
            len(text) if isinstance(text, str) else 0,
        )
        return {"raw": raw_result, "condensed": condensed_result}

    async def insert_async(
        self,
        *,
        role: str = "assistant",
        text: str,
        tags: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Async insert using native mem0 AsyncMemory if available.

        Falls back to background threads when the AsyncMemory client is not
        available.
        """

        user_id, agent_id, run_id = self._context_from_tags(tags)

        base_meta: Dict[str, Any] = (metadata or {}).copy()
        base_meta.setdefault("tags", tags)
        message = {"role": role, "content": text}

        if AsyncMemory is not None:  # type: ignore
            if self._async_debug and not self._async_backend_reported:
                self._logger.debug("[Mem0QdrantMemory] Using native AsyncMemory for async insert")
                self._async_backend_reported = True
            await self._ensure_async_clients()
            assert self._async_condensed_memory is not None
            assert self._async_raw_memory is not None

            raw_result, condensed_result = await asyncio.gather(
                self._async_raw_memory.add(  # type: ignore
                    [message],
                    user_id=user_id,
                    agent_id=agent_id,
                    run_id=run_id,
                    metadata=base_meta,
                    infer=False,
                ),
                self._async_condensed_memory.add(  # type: ignore
                    [message],
                    user_id=user_id,
                    agent_id=agent_id,
                    run_id=run_id,
                    metadata=base_meta,
                    infer=True,
                ),
            )
            self._logger.debug(
                "[Mem0QdrantMemory] Async insert completed via native client (user_id=%s agent_id=%s run_id=%s role=%s len=%d)",
                user_id,
                agent_id,
                run_id,
                role,
                len(text) if isinstance(text, str) else 0,
            )
            return {"raw": raw_result, "condensed": condensed_result}

        if self._async_debug and not self._async_backend_reported:
            self._logger.debug("[Mem0QdrantMemory] Using thread fallback for async insert")
            self._async_backend_reported = True

        async def _add_raw():
            return await asyncio.to_thread(
                self.raw_memory.add,
                [message],
                user_id=user_id,
                agent_id=agent_id,
                run_id=run_id,
                metadata=base_meta,
                infer=False,
            )

        async def _add_condensed():
            return await asyncio.to_thread(
                self.condensed_memory.add,
                [message],
                user_id=user_id,
                agent_id=agent_id,
                run_id=run_id,
                metadata=base_meta,
                infer=True,
            )

        raw_result, condensed_result = await asyncio.gather(_add_raw(), _add_condensed())
        self._logger.debug(
            "[Mem0QdrantMemory] Async insert completed via thread fallback (user_id=%s agent_id=%s run_id=%s role=%s len=%d)",
            user_id,
            agent_id,
            run_id,
            role,
            len(text) if isinstance(text, str) else 0,
        )
        return {"raw": raw_result, "condensed": condensed_result}


    @staticmethod
    def _normalise_result(result: Any) -> List[Any]:
        """Normalise mem0 responses to a list of memory entries."""

        if isinstance(result, dict):
            entries = result.get("results")
            return entries if isinstance(entries, list) else []
        if isinstance(result, list):
            return result
        return []

    @staticmethod
    def _memory_created_at(entry: Any) -> Any:
        """Extract a creation timestamp-like field from a memory entry."""

        if isinstance(entry, dict):
            for key in ("created_at", "createdAt", "timestamp"):
                value = entry.get(key)
                if value is not None:
                    return value
        else:
            for attr in ("created_at", "createdAt", "timestamp"):
                value = getattr(entry, attr, None)
                if value is not None:
                    return value
        return 0

    @staticmethod
    def _memory_content(entry: Any) -> Optional[str]:
        """Extract textual content from a memory entry if present.

        Prefers the canonical 'memory' key when returned by mem0, but also
        falls back to common alternatives (content, text, data).
        """

        # Prefer canonical key used by mem0 responses
        if isinstance(entry, dict):
            val = entry.get("memory")
            if isinstance(val, str) and val.strip():
                return val
            for key in ("content", "text", "data"):
                value = entry.get(key)
                if isinstance(value, str) and value.strip():
                    return value
        else:
            val = getattr(entry, "memory", None)
            if isinstance(val, str) and val.strip():
                return val
            for attr in ("content", "text", "data"):
                value = getattr(entry, attr, None)
                if isinstance(value, str) and value.strip():
                    return value
        return None


    def get_recent(self, *, user_id: str, top_k: int = 5) -> List[str]:
        """
        Retrieve the most recent ``top_k`` user's raw memories from the raw collection.

        Args:
            user_id: Unique identifier of the user to filter by.
            top_k: Number of most recent memories to return.

        Returns:
            A list of raw memory strings sorted by creation time descending.
        """
        if not user_id:
            raise ValueError("user_id must be provided to retrieve recent raw memories.")

        result = self.raw_memory.get_all(user_id=user_id)
        memories = self._normalise_result(result)
        sorted_memories = sorted(memories, key=self._memory_created_at, reverse=True)
        texts: List[str] = []
        for entry in sorted_memories[:top_k]:
            text = self._memory_content(entry)
            if isinstance(text, str):
                texts.append(text)
        self._logger.debug(
            "[Mem0QdrantMemory] get_recent returned %d items (user_id=%s top_k=%d)",
            len(texts),
            user_id,
            top_k,
        )
        return texts

    def get_summary(self, *, user_id: str) -> List[str]:
        """Return condensed memories as a list of strings for the user."""

        result = self.condensed_memory.get_all(user_id=user_id)
        entries = self._normalise_result(result)
        texts: List[str] = []
        for entry in entries:
            text = self._memory_content(entry)
            if isinstance(text, str):
                texts.append(text)
        self._logger.debug(
            "[Mem0QdrantMemory] get_summary returned %d items (user_id=%s)",
            len(texts),
            user_id,
        )
        return texts

    def get_summary_by(
        self,
        *,
        user_id: str,
        run_id: str,
        agent_id: Optional[str] = None,
        top_k: Optional[int] = None,
    ) -> List[str]:
        """Return condensed memory strings filtered by user/agent/run.

        Both user_id and run_id are mandatory. agent_id is optional.
        Summary-only retrieval (no semantic search).
        """
        if not user_id or not run_id:
            raise ValueError("Both user_id and run_id must be provided.")

        result = self.condensed_memory.get_all(user_id=user_id, agent_id=agent_id, run_id=run_id)
        entries = self._normalise_result(result)
        entries.sort(key=self._memory_created_at, reverse=True)

        texts: List[str] = []
        for entry in entries:
            text = self._memory_content(entry)
            if isinstance(text, str):
                texts.append(text)
                if top_k is not None and len(texts) >= top_k:
                    break
        self._logger.debug(
            "[Mem0QdrantMemory] get_summary_by returned %d items (user_id=%s agent_id=%s run_id=%s top_k=%s)",
            len(texts),
            user_id,
            agent_id,
            run_id,
            top_k,
        )
        return texts

    def get_recent_raw_with_metadata(
        self,
        *,
        user_id: str,
        run_id: str,
        agent_id: Optional[str] = None,
        k: int = 20,
    ) -> List[Dict[str, Any]]:
        """Return recent raw memory entries with full metadata for filtering.

        Unlike ``get_recent_by`` which strips metadata and returns only text,
        this method preserves the full entry dicts (including
        ``metadata.tags.conversation_type`` and ``created_at``).

        Args:
            user_id: Required user identity.
            run_id: Required run/workflow identity.
            agent_id: Optional agent identity filter.
            k: Maximum number of entries to return.

        Returns:
            List of raw memory entry dicts sorted by creation time descending.
        """
        if not user_id or not run_id:
            raise ValueError("Both user_id and run_id must be provided.")

        result = self.raw_memory.get_all(user_id=user_id, agent_id=agent_id, run_id=run_id)
        entries = self._normalise_result(result)
        sorted_entries = sorted(entries, key=self._memory_created_at, reverse=True)
        self._logger.debug(
            "[Mem0QdrantMemory] get_recent_raw_with_metadata returned %d items (user_id=%s agent_id=%s run_id=%s k=%d)",
            min(len(sorted_entries), k),
            user_id,
            agent_id,
            run_id,
            k,
        )
        return sorted_entries[:k]

    def get_recent_by(self, *, tags: Dict[str, Any], k: int = 5) -> List[str]:
        """Return the most recent raw memory strings filtered by tags.

        Both ``user_id`` and ``run_id`` must be present in tags. ``agent_id`` is optional.

        Args:
            tags: Dictionary that must contain ``user_id`` and ``run_id``,
                and may optionally contain ``agent_id``.
            k: Number of most recent entries to return.

        Returns:
            List of raw memory strings.
        """
        if not isinstance(tags, dict):
            raise ValueError("tags must be a dictionary.")

        user_id = tags.get("user_id")
        agent_id = tags.get("agent_id")
        run_id = tags.get("run_id")

        if not user_id or not run_id:
            raise ValueError("Both user_id and run_id must be provided in tags.")

        result = self.raw_memory.get_all(user_id=user_id, agent_id=agent_id, run_id=run_id)
        entries = self._normalise_result(result)
        sorted_entries = sorted(entries, key=self._memory_created_at, reverse=True)
        texts: List[str] = []
        for entry in sorted_entries[:k]:
            text = self._memory_content(entry)
            if isinstance(text, str):
                texts.append(text)
        self._logger.debug(
            "[Mem0QdrantMemory] get_recent_by returned %d items (user_id=%s agent_id=%s run_id=%s k=%d)",
            len(texts),
            user_id,
            agent_id,
            run_id,
            k,
        )
        return texts

    def close(self) -> None:
        """Close underlying clients, respecting shared usage."""

        if getattr(self, "_shared_signature", None):
            self.release_shared(self)
            return

        self._shutdown()

    def _shutdown(self) -> None:
        for client in (getattr(self, "condensed_memory", None), getattr(self, "raw_memory", None)):
            if client is None:
                continue
            close_fn = getattr(client, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass
        self._logger.debug("[Mem0QdrantMemory] Closed mem0 clients (condensed+raw)")

    # Internal helpers
    @staticmethod
    def _context_from_tags(tags: Dict[str, Any]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        """Extract (user_id, agent_id, run_id) from generic tag dictionary."""
        if not isinstance(tags, dict):  # defensive guard
            return None, None, None
        user_id = tags.get("user_id")
        agent_id = tags.get("agent_id") or tags.get("sub_agent")
        run_id = (
            tags.get("run_id")
            or tags.get("workflow_id")
        )
        return user_id, agent_id, run_id

