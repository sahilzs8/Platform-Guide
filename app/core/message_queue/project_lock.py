"""Redis-based distributed lock for per-project message processing."""

import asyncio
import os
import uuid
from typing import Optional
import redis.asyncio as aioredis

from app.services.logging_service import get_logger

logger = get_logger(__name__)

DEFAULT_LOCK_TTL = 300  # 5 minutes
DEFAULT_ACQUIRE_TIMEOUT = 60  # 1 minute max wait
DEFAULT_RETRY_INTERVAL = 0.1  # 100ms between retries


class ProjectLock:
    """Distributed lock for ensuring one task per project at a time.

    Uses Redis SET NX (set if not exists) with TTL for lock acquisition.
    Lock is automatically released after TTL even if process crashes.
    """

    def __init__(
        self,
        redis_client: aioredis.Redis,
        user_id: int,
        chat_id: int,
        lock_ttl: int = DEFAULT_LOCK_TTL,
        acquire_timeout: float = DEFAULT_ACQUIRE_TIMEOUT
    ):
        self.redis_client = redis_client
        self.lock_key = f"governance:lock:{user_id}:{chat_id}"
        self.lock_ttl = lock_ttl
        self.acquire_timeout = acquire_timeout
        self.lock_value = str(uuid.uuid4())  # Unique value to ensure we only release our own lock
        self._acquired = False

    async def acquire(self) -> bool:
        """Acquire the lock, waiting if necessary.

        Returns:
            True if lock acquired, False if timeout exceeded
        """
        start_time = asyncio.get_event_loop().time()
        retry_interval = DEFAULT_RETRY_INTERVAL

        while True:
            # Try to acquire lock with SET NX (set if not exists)
            acquired = await self.redis_client.set(
                self.lock_key,
                self.lock_value,
                nx=True,  # Only set if key doesn't exist
                ex=self.lock_ttl  # Expire after TTL
            )

            if acquired:
                self._acquired = True
                logger.debug(f"[Lock] Acquired lock: {self.lock_key}")
                return True

            # Check timeout
            elapsed = asyncio.get_event_loop().time() - start_time
            if elapsed >= self.acquire_timeout:
                logger.warning(f"[Lock] Timeout acquiring lock: {self.lock_key}")
                return False

            # Wait before retry (with exponential backoff, capped at 2s)
            await asyncio.sleep(retry_interval)
            retry_interval = min(retry_interval * 2, 2.0)

    async def release(self) -> bool:
        """Release the lock if we own it.

        Uses Lua script to ensure atomicity - only deletes if value matches.

        Returns:
            True if lock was released, False otherwise
        """
        if not self._acquired:
            return False

        # Lua script for atomic check-and-delete
        # Only delete if the value matches (we own the lock)
        lua_script = """
        if redis.call("get", KEYS[1]) == ARGV[1] then
            return redis.call("del", KEYS[1])
        else
            return 0
        end
        """

        try:
            result = await self.redis_client.eval(lua_script, 1, self.lock_key, self.lock_value)
            self._acquired = False

            if result:
                logger.debug(f"[Lock] Released lock: {self.lock_key}")
                return True
            else:
                logger.warning(f"[Lock] Lock was not ours to release: {self.lock_key}")
                return False

        except Exception as e:
            logger.error(f"[Lock] Error releasing lock: {e}")
            return False

    async def __aenter__(self):
        """Context manager entry - acquire lock."""
        acquired = await self.acquire()
        if not acquired:
            raise TimeoutError(f"Could not acquire lock: {self.lock_key}")
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - release lock."""
        await self.release()
        return False  # Don't suppress exceptions


class ProjectLockManager:
    """Manager for creating and tracking project locks."""

    def __init__(self):
        self._redis_client: Optional[aioredis.Redis] = None

    async def _get_redis_client(self) -> aioredis.Redis:
        """Get or create Redis client."""
        if self._redis_client is None:
            redis_host = os.environ.get("REDIS_HOST", "localhost")
            redis_port = int(os.environ.get("REDIS_PORT", "6379"))
            redis_db = int(os.environ.get("REDIS_DB", "0"))

            self._redis_client = await aioredis.from_url(
                f"redis://{redis_host}:{redis_port}/{redis_db}",
                encoding="utf-8",
                decode_responses=True
            )
        return self._redis_client

    async def get_lock(self, user_id: int, chat_id: int) -> ProjectLock:
        """Create a lock for a specific user/project.

        Args:
            user_id: User identifier
            chat_id: Chat/project identifier

        Returns:
            ProjectLock instance
        """
        redis_client = await self._get_redis_client()
        return ProjectLock(redis_client, user_id, chat_id)

    async def close(self):
        """Close Redis connection."""
        if self._redis_client:
            await self._redis_client.close()
            self._redis_client = None


# Singleton instance
_lock_manager: Optional[ProjectLockManager] = None


def get_lock_manager() -> ProjectLockManager:
    """Get singleton lock manager instance."""
    global _lock_manager
    if _lock_manager is None:
        _lock_manager = ProjectLockManager()
    return _lock_manager
