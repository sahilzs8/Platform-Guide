"""
High‑level service for interacting with conversational memory via mem0.

``MemoryService`` wraps ``Mem0QdrantMemory`` and provides small, purpose-built
helpers for storing and retrieving conversations (user↔agent and agent↔agent),
searching condensed memories, getting recent raw messages, and generating user
summaries.

Connection can be configured via kwargs or environment variables:
- ``QDRANT_CONDENSED_COLLECTION_NAME`` (default: ``omnizen_memories_condensed``)
- ``QDRANT_RAW_COLLECTION_NAME`` (default: ``omnizen_memories_raw``)
- ``QDRANT_HOST`` (default: ``localhost``)
- ``QDRANT_PORT`` (default: ``6333``)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
import logging
from threading import Lock

import os

# Import the Mem0-backed memory manager.  This class wraps the official
# ``mem0`` Python SDK and configures it to use Qdrant as the vector store.
from app.memory import Mem0QdrantMemory


class MemoryService:
    """
    High‑level service for interacting with conversational memory via mem0.

    The service wraps a single instance of ``Mem0QdrantMemory`` (a
    wrapper around the official mem0 SDK) and provides convenience
    methods for storing and querying memory across different scopes
    (file, workflow, user, cross‑user tasks).  The connection
    parameters can be passed directly or drawn from environment
    variables.  Only the mem0 backend is supported, and an
    ``ImportError`` will be raised if the ``mem0ai`` package is not
    installed.
    """
    
    _instances: Dict[str, "MemoryService"] = {}
    _instances_lock: Lock = Lock()

    def __new__(cls, **kwargs: Any) -> "MemoryService":
        signature = cls._config_signature(kwargs)
        with cls._instances_lock:
            instance = cls._instances.get(signature)
            if instance is None:
                instance = super().__new__(cls)
                instance._service_signature = signature
                cls._instances[signature] = instance
            return instance

    def __init__(self, **kwargs: Any) -> None:
        """
        Initialise the memory service.

        All keyword arguments are forwarded to ``Mem0QdrantMemory``. If a
        parameter is not supplied it will be looked up from environment
        variables. Embedder and LLM settings are enforced to use Azure
        via environment variables inside ``Mem0QdrantMemory``.
        """
        if getattr(self, "_initialized", False):
            return

        self.backend_kwargs: Dict[str, Any] = kwargs
        # The underlying Mem0QdrantMemory instance.  This is initialised lazily
        # when the ``manager`` property is accessed.
        self._manager: Optional[Mem0QdrantMemory] = None
        self._logger = logging.getLogger(__name__)
        self._initialized = True

    @staticmethod
    def _config_signature(kwargs: Dict[str, Any]) -> str:
        try:
            items = tuple((key, repr(kwargs[key])) for key in sorted(kwargs.keys()))
        except Exception:
            items = tuple()
        return str(items)

    @property
    def manager(self) -> Mem0QdrantMemory:
        """
        Lazily initialise and cache a ``Mem0QdrantMemory`` instance.

        The configuration parameters are derived from the values passed
        during construction or from environment variables.  The manager
        will be reused across calls.
        """
        if self._manager is None:
            async_debug = self.backend_kwargs.get("async_debug", False)
            collection_name = self.backend_kwargs.get(
                "collection_name",
                os.environ.get("QDRANT_CONDENSED_COLLECTION_NAME", "omnizen_memories_condensed"),
            )
            raw_collection_name = self.backend_kwargs.get(
                "raw_collection_name",
                os.environ.get("QDRANT_RAW_COLLECTION_NAME", "omnizen_memories_raw"),
            )
            url = self.backend_kwargs.get("url", os.environ.get("QDRANT_URL"))
            host = self.backend_kwargs.get("host", os.environ.get("QDRANT_HOST", "localhost"))
            port_val = self.backend_kwargs.get("port")
            if port_val is None:
                port_env = os.environ.get("QDRANT_PORT")
                port_val = int(port_env) if port_env else 6333
            port: int = int(port_val)

            graph = self.backend_kwargs.get("graph")
            if url:
                self._logger.debug(
                    "Initializing Mem0QdrantMemory (collection=%s, raw=%s, url=%s)",
                    collection_name,
                    raw_collection_name,
                    url,
                )
            else:
                self._logger.debug(
                    "Initializing Mem0QdrantMemory (collection=%s, raw=%s, host=%s, port=%s)",
                    collection_name,
                    raw_collection_name,
                    host,
                    port,
                )
            self._manager = Mem0QdrantMemory.acquire_shared(
                collection_name=collection_name,
                raw_collection_name=raw_collection_name,
                url=url,
                host=host,
                port=port,
                graph=graph,
                async_debug=async_debug,
            )
        return self._manager

    # Storage helpers (specialized)

    # Query helpers
    def query_memory(
        self,
        *,
        query_text: str,
        user_id: str,
        run_id: str,
        tags: Optional[Dict[str, Any]] = None,
        top_k: int = 3,
    ) -> List[str]:
        """
        Search for memories matching the query and optional tag filters.

        Args:
            query_text: The natural language query to search for.
            user_id: Required user identity for scoping the search.
            run_id: Required run/workflow identity for scoping the search.
            tags: Optional tag filters to restrict the search.  These will
                be passed to Mem0 as the ``filters`` argument.
            top_k: Maximum number of results to return.

        Returns:
            A list of condensed memory strings.
        """

        # Build mem0 search arguments.  user_id and run_id are mandatory.
        agent_id: Optional[str] = None
        filters: Optional[Dict[str, Any]] = None
        if tags:
            # Copy tags so we can remove scoping keys from the filters passed to mem0
            filters = tags.copy()
            filters.pop("user_id", None)
            agent_id = filters.pop("agent_id", None)
            filters.pop("run_id", None)
        self._logger.debug(
            "query_memory q_len=%d user_id=%s agent_id=%s run_id=%s filters_keys=%s top_k=%d",
            len(query_text) if isinstance(query_text, str) else 0,
            user_id,
            agent_id,
            run_id,
            list((filters or {}).keys()),
            top_k,
        )
        texts = self.manager.search(
            query=query_text,
            user_id=user_id,
            agent_id=agent_id,
            run_id=run_id,
            filters=filters,
            top_k=top_k,
        )
        self._logger.debug(
            "query_memory completed results=%d user_id=%s agent_id=%s run_id=%s top_k=%d",
            len(texts),
            user_id,
            agent_id,
            run_id,
            top_k,
        )
        return texts

    def get_recent_user_conversations(
        self,
        *,
        tags: Optional[Dict[str, Any]] = None,
        k: int = 5,
    ) -> List[str]:
        """
        Retrieve the most recent ``k`` memories matching the tags.

        Args:
            tags: Optional tag dictionary to restrict the recency query.
                If provided, the ``user_id`` value (if any) will be used to
                scope the retrieval to that user.  Other tag values are
                currently ignored for recency, as the Mem0 SDK does not
                support arbitrary tag filters in its recency helper.
            k: Number of records to return.

        Returns:
            A list of the most recent raw memory strings for the specified
            user, sorted by creation time in descending order.
        """
        user_id = None
        if tags and isinstance(tags, dict):
            user_id = tags.get("user_id")
        if not user_id:
            raise ValueError("get_recent_conversations requires tags with a 'user_id'.")
        self._logger.debug("get_recent_user_conversations user_id=%s k=%d", user_id, k)
        texts = self.manager.get_recent(user_id=user_id, top_k=k)
        self._logger.debug("get_recent_user_conversations returned=%d user_id=%s k=%d", len(texts), user_id, k)
        return texts

    def get_user_summary(self, user_id: str) -> List[str]:
        """Return condensed memories (strings) for the specified user.

        Args:
            user_id: Unique identifier of the user.
        

        Returns:
            List of condensed memory strings.
        """
        self._logger.debug("get_user_summary user_id=%s", user_id)
        texts = self.manager.get_summary(user_id=user_id)
        self._logger.debug("get_user_summary returned=%d user_id=%s", len(texts), user_id)
        return texts

    def get_recent_raw_turns(
        self,
        *,
        user_id: str,
        agent_id: str,
        run_id: str,
        num_turns: int = 5,
    ) -> List[Dict[str, str]]:
        """Return the last N conversation turns as paired user/assistant dicts.

        Fetches raw entries with metadata, separates by role using the
        ``conversation_type`` tag (``user_request`` vs ``userbuddy_response``),
        pairs them chronologically, and returns the last ``num_turns`` pairs.

        Args:
            user_id: Required user identity.
            agent_id: Required agent identity.
            run_id: Required run/workflow identity.
            num_turns: Number of recent turn pairs to return.

        Returns:
            List of dicts: ``[{"user": "...", "assistant": "..."}, ...]``
            ordered oldest-first.
        """
        # Fetch enough raw entries to cover the requested turns (2 entries per turn)
        raw_entries = self.manager.get_recent_raw_with_metadata(
            user_id=user_id,
            agent_id=agent_id,
            run_id=run_id,
            k=num_turns * 4,  # fetch extra to account for non-paired entries
        )

        # Pair chronologically to avoid index-misalignment when one side has extras.
        chronological_entries = list(reversed(raw_entries))
        turns: List[Dict[str, str]] = []
        pending_user_text: Optional[str] = None
        for entry in chronological_entries:
            metadata = entry.get("metadata", {}) if isinstance(entry, dict) else {}
            tags = metadata.get("tags", {}) if isinstance(metadata, dict) else {}
            conv_type = tags.get("conversation_type", "") if isinstance(tags, dict) else ""

            text = self._extract_text(entry)
            if not text:
                continue

            if conv_type == "user_request":
                pending_user_text = text
            elif conv_type == "userbuddy_response" and pending_user_text:
                turns.append({"user": pending_user_text, "assistant": text})
                pending_user_text = None

        # Return only the last num_turns pairs
        result = turns[-num_turns:] if len(turns) > num_turns else turns
        self._logger.debug(
            "get_recent_raw_turns returned=%d pairs (user_id=%s agent_id=%s run_id=%s num_turns=%d)",
            len(result),
            user_id,
            agent_id,
            run_id,
            num_turns,
        )
        return result

    @staticmethod
    def _extract_text(entry: Dict[str, Any]) -> Optional[str]:
        """Extract text content from a raw memory entry dict."""
        if not isinstance(entry, dict):
            return None
        for key in ("memory", "content", "text", "data"):
            val = entry.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return None

    def get_recent_by(self, *, user_id: str, run_id: str, tags: Optional[Dict[str, Any]] = None, k: int = 5) -> List[str]:
        """Return the most recent raw memory strings filtered by user_id, run_id and optional tags.

        This is a thin wrapper over the backend's ``get_recent_by``. user_id and run_id
        are mandatory, with optional additional tag filters.

        Args:
            user_id: Required user identity.
            run_id: Required run/workflow identity.
            tags: Optional dictionary containing additional filters like ``agent_id``.
            k: Number of records to return.

        Returns:
            List of raw memory strings.
        """
        combined_tags = {"user_id": user_id, "run_id": run_id}
        if tags:
            combined_tags.update(tags)
        self._logger.debug("get_recent_by tags_keys=%s k=%d", list(combined_tags.keys()), k)
        texts = self.manager.get_recent_by(tags=combined_tags, k=k)
        self._logger.debug("get_recent_by returned=%d tags_keys=%s k=%d", len(texts), list(combined_tags.keys()), k)
        return texts

    # Agent-to-Agent convenience

    def get_agent_conversation(
        self,
        *,
        writer_agent_id: str,
        user_id: str,
        run_id: str,
        top_k: int = 50,
    ) -> List[str]:
        """Retrieve messages authored by ``writer_agent_id``.

        Attempts summary-style retrieval from the condensed store. If no
        condensed results are found, returns a placeholder message instead of
        falling back to raw entries.
        """
        # 1) Try condensed summary path
        summary_limit = max(10, top_k)
        summary = self.manager.get_summary_by(
            user_id=user_id,
            agent_id=writer_agent_id,
            run_id=run_id,
            top_k=summary_limit,
        )
        if summary:
            self._logger.info(
                "get_agent_conversation using summary path (writer_agent_id=%s user_id=%s run_id=%s count=%d)",
                writer_agent_id,
                user_id,
                run_id,
                len(summary),
            )
            return summary[:top_k]

        # No condensed summaries available; return placeholder instead of raw fallback
        self._logger.info(
            "get_agent_conversation: condensed summary empty (writer=%s, user=%s, run=%s)",
            writer_agent_id,
            user_id,
            run_id,
        )
        return ["Condensed summary is empty for now"]

    # User↔Agent convenience with strict tag validation
    async def store_user_agent_conversation(
        self,
        *,
        text: str,
        user_id: str,
        agent_id: str,
        role: str,
        run_id: str,
        extra_tags: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Store a message between a user and an agent with mandatory tags.

        Args:
            text: Message content.
            user_id: Required user identity.
            agent_id: Required agent identity (mapped to mem0 agent_id).
            role: Conversation role ("user" or "assistant").
            run_id: Required run/workflow identity.
            extra_tags: Optional additional tags to record.
            metadata: Optional metadata payload.

        Raises:
            ValueError: If required tags are missing/empty.
        """
        if not user_id or not agent_id or not run_id:
            raise ValueError("user_id, agent_id and run_id are all required to store user↔agent conversations.")
        tags: Dict[str, Any] = {"user_id": user_id, "agent_id": agent_id, "run_id": run_id}
        if extra_tags:
            tags.update(extra_tags)
        self._logger.debug(
            "store_user_agent_conversation role=%s user_id=%s agent_id=%s run_id=%s text_len=%d",
            role,
            user_id,
            agent_id,
            run_id,
            len(text) if isinstance(text, str) else 0,
        )
        result = await self.manager.insert_async(text=text, role=role, tags=tags, metadata=metadata)
        self._logger.info(
            "Stored user↔agent message (role=%s user_id=%s agent_id=%s run_id=%s len=%d)",
            role,
            user_id,
            agent_id,
            run_id,
            len(text) if isinstance(text, str) else 0,
        )
        return result

    async def store_agent_to_agent(
        self,
        *,
        text: str,
        writer_agent_id: str,
        user_id: str,
        run_id: str,
        role: str = "assistant",
        extra_tags: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Store a message authored by an agent (no recipient scoping).

        All of ``writer_agent_id``, ``user_id`` and ``run_id`` are required.
        The message is tagged under ``agent_id`` and scoped by ``user_id``/``run_id``.
        """
        if not writer_agent_id or not user_id or not run_id:
            raise ValueError("writer_agent_id, user_id and run_id are all required for agent message storage.")
        tags: Dict[str, Any] = {
            "agent_id": writer_agent_id,
            "user_id": user_id,
            "run_id": run_id,
        }
        if extra_tags:
            tags.update(extra_tags)
        self._logger.debug(
            "store_agent_to_agent role=%s writer_agent_id=%s user_id=%s run_id=%s text_len=%d",
            role,
            writer_agent_id,
            user_id,
            run_id,
            len(text) if isinstance(text, str) else 0,
        )
        result = await self.manager.insert_async(text=text, role=role, tags=tags, metadata=metadata)
        self._logger.info(
            "Stored agent message (role=%s writer_agent_id=%s user_id=%s run_id=%s len=%d)",
            role,
            writer_agent_id,
            user_id,
            run_id,
            len(text) if isinstance(text, str) else 0,
        )
        return result

    def get_user_agent_conversation(
        self,
        *,
        user_id: str,
        agent_id: str,
        run_id: str,
        top_k: int = 10,
        raw_k: int = 5,
    ) -> List[str]:
        """Retrieve user↔agent history with labelled raw and condensed entries.

        Raw messages (latest ``raw_k``) are returned first, followed by condensed
        summaries (capped at ``top_k``). Entries are deduplicated so the same
        content does not appear twice when it exists in both raw and condensed
        stores.
        """
        if not user_id or not agent_id or not run_id:
            raise ValueError("user_id, agent_id and run_id are all required to retrieve user↔agent conversations.")

        labelled_entries: List[str] = []
        seen: set[str] = set()

        # Fetch recent raw memories first and label them for easier prompting.
        if raw_k > 0:
            recent_raw = self.get_recent_by(
                user_id=user_id,
                run_id=run_id,
                tags={"agent_id": agent_id},
                k=raw_k,
            )
            raw_count = 0
            for raw_text in recent_raw:
                normalized = raw_text.strip()
                if not normalized:
                    continue
                if normalized in seen:
                    continue
                seen.add(normalized)
                labelled_entries.append(f"Previous raw conversation: {normalized}")
                raw_count += 1
        else:
            raw_count = 0

        # Append condensed memories, skipping any content already surfaced above.
        condensed_count = 0
        if top_k > 0:
            condensed = self.manager.get_summary_by(
                user_id=user_id,
                agent_id=agent_id,
                run_id=run_id,
                top_k=top_k,
            )
            for condensed_text in condensed:
                normalized = condensed_text.strip()
                if not normalized:
                    continue
                if normalized in seen:
                    continue
                seen.add(normalized)
                labelled_entries.append(f"Previous condensed conversation: {normalized}")
                condensed_count += 1

        self._logger.info(
            "get_user_agent_conversation compiled=%d raw=%d condensed=%d (user_id=%s agent_id=%s run_id=%s raw_k=%d top_k=%d)",
            len(labelled_entries),
            raw_count,
            condensed_count,
            user_id,
            agent_id,
            run_id,
            raw_k,
            top_k,
        )
        return labelled_entries

    def hybrid_search(
        self,
        *,
        query: str,
        user_id: str,
        run_id: str,
        agent_id: Optional[str] = None,
        semantic_top_k: int = 5,
        keyword_top_k: int = 3
    ) -> Dict[str, Any]:
        """
        Perform hybrid search combining semantic and keyword-based retrieval.

        This method implements a hybrid search strategy that combines:
        1. Semantic search on condensed collection (distilled facts and context)
        2. Keyword-based search on raw collection (verbatim messages)

        The hybrid approach ensures both high-level semantic relevance and
        exact keyword matches are captured.

        Args:
            query: Search query text
            user_id: Required user identity
            run_id: Required run/workflow identity
            agent_id: Optional agent filter
            semantic_top_k: Number of semantic results from condensed (default: 5)
            keyword_top_k: Number of keyword results from raw (default: 3)

        Returns:
            Dictionary containing:
                - semantic_results: List of condensed memory strings
                - keyword_results: List of raw memory strings
                - combined_results: Deduplicated combined list
                - result_count: Total unique results
        """
        self._logger.info(
            f"hybrid_search query_len={len(query)} user_id={user_id} "
            f"run_id={run_id} agent_id={agent_id} "
            f"semantic_top_k={semantic_top_k} keyword_top_k={keyword_top_k}"
        )

        # 1. Semantic search on condensed collection (distilled context)
        try:
            semantic_results = self.manager.search(
                query=query,
                user_id=user_id,
                agent_id=agent_id,
                run_id=run_id,
                filters=None,
                top_k=semantic_top_k
            )
            self._logger.debug(
                f"hybrid_search: semantic search returned {len(semantic_results)} results"
            )
        except Exception as e:
            self._logger.error(f"hybrid_search: semantic search failed: {e}")
            semantic_results = []

        # 2. Keyword-based search on raw collection (verbatim messages)
        # For keyword search, we use the raw collection with semantic search
        # as Qdrant's full-text search capabilities can be leveraged via mem0
        try:
            # Build tags for filtering
            tags_filter = {"user_id": user_id, "run_id": run_id}
            if agent_id:
                tags_filter["agent_id"] = agent_id

            # Search raw collection using the raw_memory instance
            # This gives us recent messages that match the query
            raw_search_results = self.manager.raw_memory.search(  # type: ignore[attr-defined]
                query=query,
                user_id=user_id,
                agent_id=agent_id,
                run_id=run_id,
                filters=None,
                limit=keyword_top_k
            )

            # Extract text from raw search results
            keyword_results = []
            if isinstance(raw_search_results, dict):
                entries = raw_search_results.get("results", [])
            elif isinstance(raw_search_results, list):
                entries = raw_search_results
            else:
                entries = []

            for entry in entries:
                if isinstance(entry, dict):
                    text = entry.get("memory") or entry.get("text") or entry.get("content")
                else:
                    text = getattr(entry, "memory", None) or getattr(entry, "text", None)

                if text and isinstance(text, str) and text.strip():
                    keyword_results.append(text)

                if len(keyword_results) >= keyword_top_k:
                    break

            self._logger.debug(
                f"hybrid_search: keyword search returned {len(keyword_results)} results"
            )

        except Exception as e:
            self._logger.warning(
                f"hybrid_search: keyword search failed (may not be supported): {e}. "
                "Falling back to recent raw messages."
            )
            # Fallback: use recent raw messages as keyword results
            try:
                keyword_results = self.get_recent_by(
                    user_id=user_id,
                    run_id=run_id,
                    tags={"agent_id": agent_id} if agent_id else None,
                    k=keyword_top_k
                )
            except Exception as fallback_error:
                self._logger.error(
                    f"hybrid_search: fallback to recent messages also failed: {fallback_error}"
                )
                keyword_results = []

        # 3. Combine and deduplicate results
        seen = set()
        combined_results = []

        # Add semantic results first (higher priority)
        for result in semantic_results:
            normalized = result.strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                combined_results.append({
                    "text": result,
                    "source": "semantic",
                    "collection": "condensed"
                })

        # Add keyword results
        for result in keyword_results:
            normalized = result.strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                combined_results.append({
                    "text": result,
                    "source": "keyword",
                    "collection": "raw"
                })

        self._logger.info(
            f"hybrid_search completed: semantic={len(semantic_results)}, "
            f"keyword={len(keyword_results)}, combined={len(combined_results)}, "
            f"deduplicated={len(semantic_results) + len(keyword_results) - len(combined_results)}"
        )

        return {
            "semantic_results": semantic_results,
            "keyword_results": keyword_results,
            "combined_results": combined_results,
            "result_count": len(combined_results),
            "query": query
        }

    def close(self) -> None:
        """Close the underlying memory manager connection."""
        if self._manager is not None:
            self._manager.close()
            self._manager = None
            self._logger.debug("Closed Mem0QdrantMemory manager")

        signature = getattr(self, "_service_signature", None)
        if signature is not None:
            with self._instances_lock:
                if self._instances.get(signature) is self:
                    self._instances.pop(signature, None)

    @classmethod
    def close_all(cls) -> None:
        """Close all shared memory service instances for the process."""
        with cls._instances_lock:
            instances = list(cls._instances.values())
            cls._instances.clear()

        for instance in instances:
            try:
                if instance._manager is not None:
                    instance._manager.close()
                    instance._manager = None
            except Exception:
                pass
