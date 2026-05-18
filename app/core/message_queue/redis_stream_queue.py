"""Redis Streams implementation of message queue interface."""

import os
import json
import asyncio
from typing import Callable, Awaitable, Dict, Any, Optional
import redis.asyncio as aioredis

from app.core.message_queue.base import MessageQueueInterface
from app.services.logging_service import get_logger

logger = get_logger(__name__)


class RedisStreamQueue(MessageQueueInterface):
    """Message queue implementation using Redis Streams.

    Uses Redis Streams for both internal agent communication and
    chat service messaging. Supports consumer groups for reliable
    message processing.
    """

    def __init__(self):
        """Initialize Redis connection."""
        redis_host = os.environ.get("REDIS_HOST", "localhost")
        redis_port = int(os.environ.get("REDIS_PORT", "6379"))
        redis_db = int(os.environ.get("REDIS_DB", "0"))

        self.redis_url = f"redis://{redis_host}:{redis_port}/{redis_db}"
        self._redis_client: Optional[aioredis.Redis] = None

        logger.info(f"RedisStreamQueue initialized: {redis_host}:{redis_port}/{redis_db}")

    async def _get_redis_client(self) -> aioredis.Redis:
        """Get or create Redis client connection."""
        if self._redis_client is None:
            self._redis_client = await aioredis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=True
            )
        return self._redis_client

    async def publish(self, stream_key: str, message: Dict[str, Any]) -> str:
        """Publish a message to a Redis stream.

        Args:
            stream_key: Name of the Redis stream
            message: Message payload as dictionary

        Returns:
            Message ID assigned by Redis (e.g., "1234567890123-0")
        """
        try:
            redis_client = await self._get_redis_client()

            # Convert message to flat key-value pairs for Redis stream
            # Serialize complex values as JSON
            flat_message = {}
            for key, value in message.items():
                if isinstance(value, (dict, list)):
                    flat_message[key] = json.dumps(value)
                elif value is None:
                    flat_message[key] = ""
                else:
                    flat_message[key] = str(value)

            # Add message to stream
            message_id = await redis_client.xadd(stream_key, flat_message)

            logger.debug(f"Published to {stream_key}: {message_id}")
            return message_id

        except Exception as e:
            logger.error(f"Error publishing to {stream_key}: {e}", exc_info=True)
            raise

    async def subscribe(
        self,
        stream_key: str,
        consumer_group: str,
        callback: Callable[[Dict[str, Any]], Awaitable[None]]
    ) -> None:
        """Subscribe to a Redis stream and process messages.

        Creates consumer group if it doesn't exist. Continuously reads
        messages and processes them via the callback function.

        Args:
            stream_key: Name of the Redis stream
            consumer_group: Consumer group name
            callback: Async function to process each message
        """
        try:
            redis_client = await self._get_redis_client()

            # Create consumer group if it doesn't exist
            try:
                await redis_client.xgroup_create(
                    stream_key,
                    consumer_group,
                    id="0",
                    mkstream=True
                )
                logger.info(f"Created consumer group '{consumer_group}' for stream '{stream_key}'")
            except aioredis.ResponseError as e:
                if "BUSYGROUP" not in str(e):
                    raise
                logger.debug(f"Consumer group '{consumer_group}' already exists")

            # Generate unique consumer name
            consumer_name = f"{consumer_group}-{os.getpid()}"

            logger.info(f"Starting to consume from {stream_key} as {consumer_name}")

            # Process messages continuously
            while True:
                try:
                    # Read messages from stream
                    # Using '>' reads only new messages not yet delivered to any consumer
                    messages = await redis_client.xreadgroup(
                        groupname=consumer_group,
                        consumername=consumer_name,
                        streams={stream_key: ">"},
                        count=10,
                        block=5000  # Block for 5 seconds waiting for messages
                    )

                    if not messages:
                        continue

                    # Process each message
                    for stream, stream_messages in messages:
                        for message_id, message_data in stream_messages:
                            try:
                                # Deserialize message
                                parsed_message = self._parse_message(message_data)

                                # Kick off TaskIQ task (non-blocking, persisted, retryable)
                                from app.tasks.governance_tasks import process_governance_message_task

                                await process_governance_message_task.kiq(
                                    message_body=parsed_message,
                                    stream_key=stream_key,
                                    consumer_group=consumer_group,
                                    message_id=message_id,
                                    receipt_handle=None  # Redis doesn't use receipt handles
                                )

                                # Acknowledge immediately after queueing task
                                # Task will handle actual processing with lock
                                await self.acknowledge(stream_key, consumer_group, message_id)

                                logger.debug(
                                    f"[Redis] Queued TaskIQ task for message {message_id} "
                                    f"(user={parsed_message.get('user_id')}, chat={parsed_message.get('chat_id')})"
                                )

                            except Exception as e:
                                logger.error(
                                    f"[Redis] Error queueing task for message {message_id}: {e}",
                                    exc_info=True
                                )
                                # Don't acknowledge failed messages - they'll be reprocessed

                except asyncio.CancelledError:
                    logger.info(f"Consumer {consumer_name} cancelled")
                    break
                except Exception as e:
                    logger.error(f"Error in consumer loop: {e}", exc_info=True)
                    await asyncio.sleep(5)  # Back off on error

        except Exception as e:
            logger.error(f"Error subscribing to {stream_key}: {e}", exc_info=True)
            raise

    def _parse_message(self, message_data: Dict[str, str]) -> Dict[str, Any]:
        """Parse message from Redis stream format.

        Converts flat key-value pairs back to structured message,
        deserializing JSON values where applicable.

        Args:
            message_data: Raw message data from Redis

        Returns:
            Parsed message dictionary
        """
        parsed = {}
        for key, value in message_data.items():
            if not value:  # Empty string represents None
                parsed[key] = None
            else:
                # Try to parse as JSON
                try:
                    parsed[key] = json.loads(value)
                except (json.JSONDecodeError, TypeError):
                    # If not JSON, keep as string
                    parsed[key] = value
        return parsed

    async def acknowledge(
        self,
        stream_key: str,
        consumer_group: str,
        message_id: str
    ) -> None:
        """Acknowledge successful processing of a message.

        Args:
            stream_key: Name of the Redis stream
            consumer_group: Consumer group name
            message_id: ID of the message to acknowledge
        """
        try:
            redis_client = await self._get_redis_client()
            await redis_client.xack(stream_key, consumer_group, message_id)
            logger.debug(f"Acknowledged message {message_id} from {stream_key}")

        except Exception as e:
            logger.error(f"Error acknowledging message {message_id}: {e}", exc_info=True)
            raise

    async def close(self) -> None:
        """Close Redis connection."""
        if self._redis_client:
            await self._redis_client.close()
            self._redis_client = None
            logger.info("Redis connection closed")
