"""Abstract base class for message queue implementations."""

from abc import ABC, abstractmethod
from typing import Callable, Awaitable, Dict, Any


class MessageQueueInterface(ABC):
    """Abstract interface for message queue operations.

    Supports both Redis Streams (local) and AWS SQS (production).
    """

    @abstractmethod
    async def publish(self, stream_key: str, message: Dict[str, Any]) -> str:
        """Publish a message to the specified stream/queue.

        Args:
            stream_key: Stream/queue identifier
            message: Message payload as dictionary

        Returns:
            Message ID assigned by the queue
        """
        pass

    @abstractmethod
    async def subscribe(
        self,
        stream_key: str,
        consumer_group: str,
        callback: Callable[[Dict[str, Any]], Awaitable[None]]
    ) -> None:
        """Subscribe to a stream/queue and process messages via callback.

        Args:
            stream_key: Stream/queue identifier
            consumer_group: Consumer group name
            callback: Async function to process each message
        """
        pass

    @abstractmethod
    async def acknowledge(
        self,
        stream_key: str,
        consumer_group: str,
        message_id: str
    ) -> None:
        """Acknowledge successful processing of a message.

        Args:
            stream_key: Stream/queue identifier
            consumer_group: Consumer group name
            message_id: ID of the message to acknowledge
        """
        pass

    @abstractmethod
    async def close(self) -> None:
        """Close connection and cleanup resources."""
        pass
