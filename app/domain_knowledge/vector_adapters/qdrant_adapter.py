"""Community Qdrant adapter for Cognee.

Based on https://github.com/topoteretes/cognee-community (MIT) with minor
adjustments for async handling and configuration flexibility.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, List, Optional, Sequence

from cognee.infrastructure.databases.exceptions import MissingQueryParameterError
from cognee.infrastructure.databases.vector import VectorDBInterface
from cognee.infrastructure.databases.vector.embeddings.EmbeddingEngine import (
    EmbeddingEngine,
)
from cognee.infrastructure.databases.vector.exceptions import CollectionNotFoundError
from cognee.infrastructure.databases.vector.models.ScoredResult import ScoredResult
from cognee.infrastructure.engine import DataPoint
from cognee.infrastructure.engine.utils import parse_id
from cognee.shared.logging_utils import get_logger
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

from . import collection_namespace_context, dataset_context, payload_filter_context

logger = get_logger("QDrantAdapter")


class IndexSchema(DataPoint):
    text: str
    dataset_name: Optional[str] = None

    metadata: dict = {"index_fields": ["text"]}


class QDrantAdapter(VectorDBInterface):
    """Implements Cognee's vector interface on top of Qdrant."""

    name = "Qdrant"

    def __init__(
        self,
        url: Optional[str],
        api_key: Optional[str],
        embedding_engine: EmbeddingEngine,
        qdrant_path: Optional[str] = None,
    ) -> None:
        self.embedding_engine = embedding_engine
        self._url = url or None
        self._api_key = api_key or None
        self._path = qdrant_path
        self._port = self._resolve_port()
        self._lock = asyncio.Lock()

    @staticmethod
    def _resolve_port() -> Optional[int]:
        port_value = os.getenv("VECTOR_DB_PORT")
        if not port_value:
            return None
        try:
            return int(port_value)
        except ValueError:
            logger.warning("Invalid VECTOR_DB_PORT=%s; ignoring.", port_value)
            return None

    def _client_kwargs(self) -> dict[str, Any]:
        if self._path:
            return {"path": self._path}

        if self._url:
            if self._url.startswith("file://"):
                return {"path": self._url[len("file://") :]}
            if os.path.exists(self._url):
                return {"path": self._url}

            kwargs: dict[str, Any] = {"url": self._url}
            if self._api_key:
                kwargs["api_key"] = self._api_key
            if self._port:
                kwargs["port"] = self._port
            return kwargs

        return {"location": ":memory:"}

    def get_qdrant_client(self) -> AsyncQdrantClient:
        return AsyncQdrantClient(**self._client_kwargs())

    def _namespaced_collection(self, collection_name: str) -> str:
        namespace = collection_namespace_context.get()
        if namespace:
            return f"{namespace}__{collection_name}"
        return collection_name

    async def embed_data(self, data: Sequence[str]) -> List[List[float]]:
        return await self.embedding_engine.embed_text(list(data))

    async def has_collection(self, collection_name: str) -> bool:
        collection_name = self._namespaced_collection(collection_name)
        client = self.get_qdrant_client()
        try:
            return await client.collection_exists(collection_name)
        finally:
            await client.close()

    async def create_collection(
        self,
        collection_name: str,
        payload_schema: Optional[Any] = None,
    ) -> None:
        collection_name = self._namespaced_collection(collection_name)
        async with self._lock:
            client = self.get_qdrant_client()
            try:
                if await client.collection_exists(collection_name):
                    return

                await client.create_collection(
                    collection_name=collection_name,
                    vectors_config={
                        "text": models.VectorParams(
                            size=self.embedding_engine.get_vector_size(),
                            distance=models.Distance.COSINE,
                        )
                    },
                    # future: expose hnsw/optimizer configs via kwargs/env
                )
            finally:
                await client.close()

    async def create_data_points(self, collection_name: str, data_points: List[DataPoint]) -> None:
        if not data_points:
            return

        client = self.get_qdrant_client()
        try:
            collection_name = self._namespaced_collection(collection_name)
            vectors = await self.embed_data(
                [DataPoint.get_embeddable_data(point) for point in data_points]
            )

            points = [
                models.PointStruct(
                    id=str(point.id),
                    payload=point.model_dump(),
                    vector={"text": vectors[idx]},
                )
                for idx, point in enumerate(data_points)
            ]

            await client.upsert(collection_name=collection_name, points=points)
        except UnexpectedResponse as error:
            if "Collection not found" in str(error):
                raise CollectionNotFoundError(
                    message=f"Collection {collection_name} not found!"
                ) from error
            raise
        finally:
            await client.close()

    async def create_vector_index(self, index_name: str, index_property_name: str) -> None:
        await self.create_collection(f"{index_name}_{index_property_name}")

    async def index_data_points(
        self, index_name: str, index_property_name: str, data_points: List[DataPoint]
    ) -> None:
        if not data_points:
            return

        index_collection = f"{index_name}_{index_property_name}"
        current_dataset = dataset_context.get()
        await self.create_data_points(
            index_collection,
            [
                IndexSchema(
                    id=point.id,
                    text=getattr(point, point.metadata.get("index_fields", ["text"])[0]),
                    dataset_name=current_dataset,
                )
                for point in data_points
            ],
        )

    async def retrieve(self, collection_name: str, data_point_ids: List[str]) -> Any:
        collection_name = self._namespaced_collection(collection_name)
        client = self.get_qdrant_client()
        try:
            return await client.retrieve(
                collection_name,
                data_point_ids,
                with_payload=True,
            )
        finally:
            await client.close()

    async def _ensure_query_vector(
        self, query_text: Optional[str], query_vector: Optional[List[float]]
    ) -> List[float]:
        if query_vector is not None:
            return query_vector
        if query_text is None:
            raise MissingQueryParameterError()
        return (await self.embed_data([query_text]))[0]

    async def search(
        self,
        collection_name: str,
        query_text: Optional[str] = None,
        query_vector: Optional[List[float]] = None,
        limit: int = 15,
        with_vector: bool = False,
    ) -> List[ScoredResult]:
        namespaced_collection = self._namespaced_collection(collection_name)

        if not await self.has_collection(collection_name):
            return []

        vector = await self._ensure_query_vector(query_text, query_vector)

        client = self.get_qdrant_client()
        try:
            if limit == 0:
                info = await client.count(collection_name=namespaced_collection)
                limit = info.count
                if limit == 0:
                    return []

            results = await client.search(
                collection_name=namespaced_collection,
                query_vector=models.NamedVector(name="text", vector=vector),
                limit=limit,
                with_vectors=with_vector,
                query_filter=payload_filter_context.get(),
            )
        finally:
            await client.close()

        return [
            ScoredResult(
                id=parse_id(item.id),
                payload={**item.payload, "id": parse_id(item.id)},
                score=1 - item.score,
            )
            for item in results
        ]

    async def batch_search(
        self,
        collection_name: str,
        query_texts: Sequence[str],
        limit: Optional[int] = None,
        with_vectors: bool = False,
    ) -> List[List[ScoredResult]]:
        if not query_texts:
            return []

        namespaced_collection = self._namespaced_collection(collection_name)

        if not await self.has_collection(collection_name):
            return [[] for _ in query_texts]

        vectors = await self.embed_data(list(query_texts))

        active_filter = payload_filter_context.get()
        requests = [
            models.SearchRequest(
                vector=models.NamedVector(name="text", vector=vector),
                limit=limit,
                with_vector=with_vectors,
                filter=active_filter,
            )
            for vector in vectors
        ]

        client = self.get_qdrant_client()
        try:
            batches = await client.search_batch(
                collection_name=namespaced_collection, requests=requests
            )
        finally:
            await client.close()

        return [
            [
                ScoredResult(
                    id=parse_id(item.id),
                    payload={**item.payload, "id": parse_id(item.id)},
                    score=1 - item.score,
                )
                for item in batch
            ]
            for batch in batches
        ]

    async def delete_data_points(self, collection_name: str, data_point_ids: List[str]) -> Any:
        collection_name = self._namespaced_collection(collection_name)
        client = self.get_qdrant_client()
        try:
            return await client.delete(
                collection_name=collection_name,
                points_selector=models.PointIdsList(
                    ids=[str(point_id) for point_id in data_point_ids]
                ),
            )
        finally:
            await client.close()

    async def prune(self) -> None:
        client = self.get_qdrant_client()
        try:
            response = await client.get_collections()
            for collection in response.collections:
                await client.delete_collection(collection.name)
        finally:
            await client.close()
