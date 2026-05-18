"""TaskIQ tasks for governance message processing."""

from typing import Dict, Any, Optional
from taskiq import Context, TaskiqDepends
from typing import Annotated

# Ensure Opik is configured in the worker process so governance traces are sent
import app.utils.observability_util  # noqa: F401

from app.core.taskiq_broker import taskiq_broker
from app.core.message_queue.project_lock import get_lock_manager
from app.services.logging_service import get_logger

logger = get_logger(__name__)


@taskiq_broker.task(
    retry_on_error=True,  # 3 attempts with exponential backoff
    task_name="process_governance_message"
)
async def process_governance_message_task(
    ctx: Annotated[Context, TaskiqDepends()],
    message_body: Dict[str, Any],
    stream_key: str,
    consumer_group: str,
    message_id: str,
    receipt_handle: Optional[str] = None  # For SQS acknowledgment
):
    """Background task to process governance message with per-project locking.

    This task:
    1. Acquires a Redis lock for user_id:chat_id
    2. Processes the message via the governance consumer callback
    3. Releases the lock

    Benefits of TaskIQ:
    - Built-in retry with exponential backoff
    - Persists across process restarts
    - Consistent with existing memory_storage_tasks pattern

    Args:
        ctx: TaskIQ context
        message_body: Parsed message payload
        stream_key: Queue/stream identifier
        consumer_group: Consumer group name
        message_id: Message ID for logging
        receipt_handle: SQS receipt handle (None for Redis)
    """
    user_id = message_body.get("user_id", 0)
    chat_id = message_body.get("chat_id", 0)

    logger.info(
        f"[Governance Task] Processing message {message_id} "
        f"(user={user_id}, chat={chat_id})"
    )

    try:
        # Get lock manager
        lock_manager = get_lock_manager()
        lock = await lock_manager.get_lock(int(user_id), int(chat_id))

        # Acquire lock (blocks if another task holds it)
        async with lock:
            logger.debug(
                f"[Governance Task] Acquired lock for user={user_id}, chat={chat_id}"
            )

            # Import here to avoid circular dependency
            from app.agents.governance_agent.consumer import GovernanceConsumer

            # Process message
            consumer = GovernanceConsumer()
            await consumer.process_message(message_body)

            # Note: Message is already acknowledged by the queue consumer
            # before the task is queued, so we don't need to ack here

            logger.info(
                f"[Governance Task] Completed message {message_id} "
                f"(user={user_id}, chat={chat_id})"
            )

            return {
                "success": True,
                "message_id": message_id,
                "user_id": user_id,
                "chat_id": chat_id
            }

    except TimeoutError:
        logger.warning(
            f"[Governance Task] Lock timeout for message {message_id} "
            f"(user={user_id}, chat={chat_id})"
        )
        raise  # TaskIQ will retry

    except Exception as exc:
        logger.error(
            f"[Governance Task] Failed to process message {message_id}: {exc}",
            exc_info=True
        )
        raise  # TaskIQ will retry
