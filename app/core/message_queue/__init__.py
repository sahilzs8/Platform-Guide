"""Message queue abstraction for internal and external messaging."""

from app.core.message_queue.base import MessageQueueInterface
from app.core.message_queue.factory import get_message_queue

__all__ = ["MessageQueueInterface", "get_message_queue"]
