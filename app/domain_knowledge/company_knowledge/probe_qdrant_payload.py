"""One-off probe script — NOT production code.

Prints the payload of one point from every Qdrant collection so we can
identify the exact key Cognee uses for dataset membership
(candidates: ``belongs_to_set``, ``dataset_id``, ``dataset_name``, etc.).

This determines the value of COGNEE_DATASET_PAYLOAD_KEY used in the
tenant filter inside KnowledgeService.search_company().

Usage
-----
    cd omnizen
    uv run python -m app.domain_knowledge.company_knowledge.probe_qdrant_payload

Output example
--------------
    === company_kb__DocumentChunk (3 points) ===
    Point ID : abc123
    Payload  : {
      "text": "...",
      "belongs_to_set": ["company_kb_500"],   <-- this is the key
      "id": "abc123"
    }
"""

from __future__ import annotations

import asyncio
import json
import os

from dotenv import load_dotenv


load_dotenv(override=True)


async def probe() -> None:
    try:
        from qdrant_client import AsyncQdrantClient
    except ImportError:
        print("qdrant-client not installed. Run: pip install qdrant-client")
        return

    url = os.getenv("VECTOR_DB_URL") or os.getenv("QDRANT_URL")
    api_key = os.getenv("VECTOR_DB_KEY") or os.getenv("QDRANT_API_KEY")
    path = os.getenv("VECTOR_DB_PATH") or os.getenv("QDRANT_PATH")

    if path:
        client = AsyncQdrantClient(path=path)
    elif url:
        client_kwargs: dict = {"url": url}
        if api_key:
            client_kwargs["api_key"] = api_key
        client = AsyncQdrantClient(**client_kwargs)
    else:
        print(
            "No Qdrant connection info found. "
            "Set VECTOR_DB_URL (or QDRANT_URL) in your .env file."
        )
        return

    try:
        response = await client.get_collections()
        collections = [c.name for c in response.collections]

        if not collections:
            print("No collections found in Qdrant. Ingest some data first.")
            return

        print(f"Found {len(collections)} collection(s): {collections}\n")

        for col_name in sorted(collections):
            count_result = await client.count(collection_name=col_name)
            total = count_result.count
            print(f"=== {col_name} ({total} points) ===")

            if total == 0:
                print("  (empty)\n")
                continue

            points, _ = await client.scroll(
                collection_name=col_name,
                limit=1,
                with_payload=True,
                with_vectors=False,
            )

            if points:
                pt = points[0]
                print(f"  Point ID : {pt.id}")
                print(f"  Payload  :")
                print(
                    "    "
                    + json.dumps(pt.payload, indent=2, default=str).replace("\n", "\n    ")
                )
                print()
            else:
                print("  (could not scroll)\n")

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(probe())
