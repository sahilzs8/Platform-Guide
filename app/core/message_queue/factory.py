"""Factory for creating message queue instances based on configuration."""

import os
from app.core.message_queue.base import MessageQueueInterface
from app.core.message_queue.redis_stream_queue import RedisStreamQueue
from app.core.message_queue.sqs_queue import SQSQueue
from app.services.logging_service import get_logger

logger = get_logger(__name__)


def get_message_queue() -> MessageQueueInterface:
    """Get message queue implementation based on configuration.

    Determines which queue implementation to use based on the
    MESSAGE_QUEUE_TYPE environment variable:
    - "redis" (default): Redis Streams for local development
    - "sqs": AWS SQS for production

    Returns:
        MessageQueueInterface: Configured queue instance

    Raises:
        ValueError: If unknown queue type specified
    """
    queue_type = os.environ.get("MESSAGE_QUEUE_TYPE", "redis").lower()

    if queue_type == "sqs":
        logger.info("Using AWS SQS message queue")
        return SQSQueue()
    elif queue_type == "redis":
        logger.info("Using Redis Streams message queue")
        return RedisStreamQueue()
    else:
        raise ValueError(
            f"Unknown MESSAGE_QUEUE_TYPE: {queue_type}. "
            f"Valid options: 'redis', 'sqs'"
        )
