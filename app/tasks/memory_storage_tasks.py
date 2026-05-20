from app.services.logging_service import get_logger
from app.core.taskiq_broker import taskiq_broker
from app.services.memory_service import MemoryService
from taskiq import Context, TaskiqDepends
from typing import Annotated, Dict, Any, Optional

logger = get_logger(__name__)

@taskiq_broker.task(
    retry_on_error=True,  # Uses configured retry: 3 attempts, exponential backoff
    task_name="store_agent_memory"
)
async def store_agent_memory_task(
    ctx: Annotated[Context, TaskiqDepends()],
    text: str,
    writer_agent_id: str,
    user_id: str,
    run_id: str,
    role: str = "assistant",
    extra_tags: Optional[Dict[str, Any]] = None,
    metadata: Optional[Dict[str, Any]] = None
):
    """
    Background task to store agent memory using mem0.

    Automatically retries on failure (Qdrant connection issues, etc.)
    and persists across process restarts.

    Args:
        text: Memory text to store
        writer_agent_id: Agent that generated the memory
        user_id: User ID
        run_id: Run/project ID
        role: Message role (default: assistant)
        extra_tags: Additional tags
        metadata: Additional metadata
    """
    try:
        logger.debug(
            f"[Memory Task] Storing memory for {writer_agent_id} "
            f"(user: {user_id}, run: {run_id}, size: {len(text)} chars)"
        )

        memory_service = MemoryService()

        result = await memory_service.store_agent_to_agent(
            text=text,
            writer_agent_id=writer_agent_id,
            user_id=user_id,
            run_id=run_id,
            role=role,
            extra_tags=extra_tags or {},
            metadata=metadata
        )

        logger.info(
            f"[Memory Task] ✓ Memory stored successfully for {writer_agent_id} "
            f"(user: {user_id}, run: {run_id})"
        )

        return {"success": True, "agent": writer_agent_id, "size": len(text)}

    except Exception as exc:
        logger.error(
            f"[Memory Task] ✗ Failed to store memory for {writer_agent_id}: {str(exc)}",
            exc_info=True
        )
        raise  # Taskiq will retry automatically

@taskiq_broker.task(
    retry_on_error=True,
    task_name="store_user_agent_memory"
)
async def store_user_agent_memory_task(
    ctx: Annotated[Context, TaskiqDepends()],
    text: str,
    user_id: str,
    agent_id: str,
    role: str,
    run_id: str,
    extra_tags: Optional[Dict[str, Any]] = None,
    metadata: Optional[Dict[str, Any]] = None
):
    """
    Background task to store user-agent conversation memory.

    Args:
        text: Message content
        user_id: User ID
        agent_id: Agent ID (UserBuddy, ReconciliationCoordinator, etc.)
        role: Message role (user/assistant)
        run_id: Run/project ID
        extra_tags: Additional tags
        metadata: Additional metadata
    """
    try:
        logger.debug(
            f"[Memory Task] Storing user-agent memory for {agent_id} "
            f"(user: {user_id}, role: {role}, size: {len(text)} chars)"
        )

        memory_service = MemoryService()

        result = await memory_service.store_user_agent_conversation(
            text=text,
            user_id=user_id,
            agent_id=agent_id,
            role=role,
            run_id=run_id,
            extra_tags=extra_tags or {},
            metadata=metadata
        )

        logger.info(
            f"[Memory Task] ✓ User-agent memory stored for {agent_id} "
            f"(user: {user_id}, role: {role})"
        )

        return {"success": True, "agent": agent_id, "role": role, "size": len(text)}

    except Exception as exc:
        logger.error(
            f"[Memory Task] ✗ Failed to store user-agent memory for {agent_id}: {str(exc)}",
            exc_info=True
        )
        raise  # Taskiq will retry
