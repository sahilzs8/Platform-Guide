"""Probe Qdrant payloads for Billing KB collections."""

from __future__ import annotations

import argparse
import asyncio
import json
import os

from dotenv import load_dotenv

from app.domain_knowledge.billing_knowledge.ingest_billing_knowledge import BILLING_COLLECTION


load_dotenv(override=True)


def _client_kwargs(
    *,
    vector_db_url: str | None = None,
    vector_db_path: str | None = None,
) -> dict:
    url = vector_db_url or os.getenv("VECTOR_DB_URL") or os.getenv("QDRANT_URL")
    api_key = os.getenv("VECTOR_DB_KEY") or os.getenv("QDRANT_API_KEY")
    path = vector_db_path or os.getenv("VECTOR_DB_PATH") or os.getenv("QDRANT_PATH")

    if path:
        return {"path": path}
    if url:
        kwargs = {"url": url}
        if api_key:
            kwargs["api_key"] = api_key
        return kwargs
    return {"location": ":memory:"}


async def probe_billing_payloads(
    *,
    namespace: str = BILLING_COLLECTION,
    sample_limit: int = 3,
    vector_db_url: str | None = None,
    vector_db_path: str | None = None,
) -> None:
    try:
        from qdrant_client import AsyncQdrantClient
    except ImportError:
        print("qdrant-client not installed. Run: uv sync")
        return

    client = AsyncQdrantClient(
        **_client_kwargs(vector_db_url=vector_db_url, vector_db_path=vector_db_path)
    )
    try:
        try:
            response = await client.get_collections()
        except Exception as exc:
            print(
                "Could not connect to Qdrant. Start Qdrant or pass a reachable "
                f"--vector-db-url/--vector-db-path. Details: {exc}"
            )
            return
        prefix = f"{namespace}__"
        collections = sorted(c.name for c in response.collections if c.name.startswith(prefix))

        if not collections:
            print(f"No Qdrant collections found with prefix {prefix!r}.")
            return

        print(f"Found {len(collections)} Billing KB collection(s): {collections}\n")

        for collection_name in collections:
            count_result = await client.count(collection_name=collection_name)
            total = count_result.count
            print(f"=== {collection_name} ({total} points) ===")
            if total == 0:
                print("  (empty)\n")
                continue

            points, _ = await client.scroll(
                collection_name=collection_name,
                limit=sample_limit,
                with_payload=True,
                with_vectors=False,
            )

            for point in points:
                payload = point.payload or {}
                print(f"  Point ID: {point.id}")
                print(f"  Payload keys: {sorted(payload.keys())}")
                print("  Payload:")
                print(
                    "    "
                    + json.dumps(payload, indent=2, default=str).replace("\n", "\n    ")
                )
                print()
    finally:
        await client.close()


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Probe Billing KB Qdrant payloads.")
    parser.add_argument(
        "--namespace",
        default=BILLING_COLLECTION,
        help=f"Qdrant collection namespace. Default: {BILLING_COLLECTION}",
    )
    parser.add_argument("--sample-limit", type=int, default=3, help="Sample points per collection.")
    parser.add_argument(
        "--vector-db-url",
        default=None,
        help="Override VECTOR_DB_URL for this run without editing .env.",
    )
    parser.add_argument(
        "--vector-db-path",
        default=None,
        help="Override VECTOR_DB_PATH for this run without editing .env.",
    )
    return parser


if __name__ == "__main__":
    args = _build_arg_parser().parse_args()
    asyncio.run(
        probe_billing_payloads(
            namespace=args.namespace,
            sample_limit=args.sample_limit,
            vector_db_url=args.vector_db_url,
            vector_db_path=args.vector_db_path,
        )
    )
