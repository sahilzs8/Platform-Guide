"""
Conversation Summary Service using Redis for ephemeral storage.

This service manages conversation summaries for long-running conversations,
storing them in Redis with configurable TTL for fast retrieval.
"""

import os
import json
import logging
from typing import Optional, Dict, Any
from datetime import timedelta
import redis.asyncio as aioredis

logger = logging.getLogger(__name__)


class ConversationSummaryService:
    """
    Service for managing conversation summaries in Redis.

    Key format: conversation_summary:{user_id}:{project_id}
    TTL: Configurable via CONVERSATION_SUMMARY_TTL_DAYS (default: 7 days)
    """

    def __init__(self):
        """Initialize Redis connection for summary storage."""
        redis_host = os.environ.get("REDIS_HOST", "localhost")
        redis_port = int(os.environ.get("REDIS_PORT", "6379"))
        redis_db = int(os.environ.get("REDIS_DB", "0"))

        self.redis_url = f"redis://{redis_host}:{redis_port}/{redis_db}"
        self._redis_client: Optional[aioredis.Redis] = None

        # TTL configuration (default: 7 days)
        ttl_days = int(os.environ.get("CONVERSATION_SUMMARY_TTL_DAYS", "7"))
        self.ttl_seconds = int(timedelta(days=ttl_days).total_seconds())

        logger.info(f"ConversationSummaryService initialized with TTL: {ttl_days} days")

    async def _get_redis_client(self) -> aioredis.Redis:
        """Get or create Redis client connection."""
        if self._redis_client is None:
            self._redis_client = await aioredis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=True
            )
        return self._redis_client

    def _get_key(self, user_id: str, project_id: str) -> str:
        """
        Generate Redis key for conversation summary.

        Args:
            user_id: User identifier
            project_id: Project/conversation identifier

        Returns:
            Redis key string
        """
        return f"conversation_summary:{user_id}:{project_id}"

    async def get_summary(
        self,
        user_id: str,
        project_id: str
    ) -> Optional[str]:
        """
        Retrieve conversation summary from Redis.

        Args:
            user_id: User identifier
            project_id: Project/conversation identifier

        Returns:
            Summary text or None if not found
        """
        try:
            redis_client = await self._get_redis_client()
            key = self._get_key(user_id, project_id)

            summary_data = await redis_client.get(key)

            if summary_data:
                # Parse JSON to get summary text and metadata
                data = json.loads(summary_data)
                logger.debug(
                    f"Retrieved summary for user={user_id}, project={project_id}, "
                    f"length={len(data.get('summary', ''))} chars"
                )
                return data.get("summary")

            logger.debug(f"No summary found for user={user_id}, project={project_id}")
            return None

        except Exception as e:
            logger.error(f"Error retrieving summary: {e}", exc_info=True)
            return None

    async def update_summary(
        self,
        user_id: str,
        project_id: str,
        summary: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """
        Update conversation summary in Redis with TTL.

        Args:
            user_id: User identifier
            project_id: Project/conversation identifier
            summary: Updated summary text
            metadata: Optional metadata (message_count, last_updated, etc.)

        Returns:
            True if successful, False otherwise
        """
        try:
            redis_client = await self._get_redis_client()
            key = self._get_key(user_id, project_id)

            # Store summary with metadata
            summary_data = {
                "summary": summary,
                "user_id": user_id,
                "project_id": project_id,
                "metadata": metadata or {}
            }

            # Set with TTL
            await redis_client.setex(
                key,
                self.ttl_seconds,
                json.dumps(summary_data)
            )

            logger.info(
                f"Updated summary for user={user_id}, project={project_id}, "
                f"length={len(summary)} chars, TTL={self.ttl_seconds}s"
            )
            return True

        except Exception as e:
            logger.error(f"Error updating summary: {e}", exc_info=True)
            return False

    async def delete_summary(
        self,
        user_id: str,
        project_id: str
    ) -> bool:
        """
        Delete conversation summary from Redis.

        Args:
            user_id: User identifier
            project_id: Project/conversation identifier

        Returns:
            True if deleted, False otherwise
        """
        try:
            redis_client = await self._get_redis_client()
            key = self._get_key(user_id, project_id)

            deleted = await redis_client.delete(key)

            if deleted:
                logger.info(f"Deleted summary for user={user_id}, project={project_id}")
            else:
                logger.warning(f"No summary to delete for user={user_id}, project={project_id}")

            return bool(deleted)

        except Exception as e:
            logger.error(f"Error deleting summary: {e}", exc_info=True)
            return False

    async def get_summary_metadata(
        self,
        user_id: str,
        project_id: str
    ) -> Optional[Dict[str, Any]]:
        """
        Retrieve conversation summary metadata.

        Args:
            user_id: User identifier
            project_id: Project/conversation identifier

        Returns:
            Metadata dictionary or None if not found
        """
        try:
            redis_client = await self._get_redis_client()
            key = self._get_key(user_id, project_id)

            summary_data = await redis_client.get(key)

            if summary_data:
                data = json.loads(summary_data)
                return data.get("metadata", {})

            return None

        except Exception as e:
            logger.error(f"Error retrieving summary metadata: {e}", exc_info=True)
            return None

    async def close(self):
        """Close Redis connection."""
        if self._redis_client:
            await self._redis_client.close()
            self._redis_client = None
            logger.info("Redis connection closed")
