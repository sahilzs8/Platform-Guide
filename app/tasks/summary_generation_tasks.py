"""
Summary Generation Tasks for Background Processing

This module contains Taskiq tasks for asynchronously generating
and updating conversation summaries using LLM.
"""

from app.services.logging_service import get_logger
from app.core.taskiq_broker import taskiq_broker
from app.services.conversation_summary_service import ConversationSummaryService
from app.services.summary_generator import SummaryGenerator
from app.services.memory_service import MemoryService
from taskiq import Context, TaskiqDepends
from typing import Annotated, Dict, Any
import litellm

logger = get_logger(__name__)


@taskiq_broker.task(
    retry_on_error=True,  # Uses configured retry: 3 attempts, exponential backoff
    task_name="generate_conversation_summary"
)
async def generate_conversation_summary_task(
    ctx: Annotated[Context, TaskiqDepends()],
    user_id: str,
    project_id: str,
    user_message: str,
    agent_response: str,
    agent_name: str
) -> Dict[str, Any]:
    """
    Background task to generate and update conversation summary.

    This task:
    1. Retrieves the previous summary from Redis
    2. Fetches recent messages from memory for context
    3. Generates an updated summary using LLM
    4. Stores the updated summary in Redis

    Args:
        ctx: Taskiq context (injected)
        user_id: User identifier
        project_id: Project/conversation identifier
        user_message: Latest user message
        agent_response: Latest agent response
        agent_name: Name of the agent (for logging)

    Returns:
        Dictionary with task result metadata
    """
    summary_service = ConversationSummaryService()

    try:
        logger.info(
            f"[Summary Task] Starting summary generation for {agent_name} - "
            f"user: {user_id}, project: {project_id}"
        )

        # Initialize services
        summary_generator = SummaryGenerator()
        memory_service = MemoryService()

        # 1. Retrieve previous summary from Redis
        previous_summary = await summary_service.get_summary(
            user_id=user_id,
            project_id=project_id
        )

        if previous_summary:
            logger.debug(
                f"[Summary Task] Retrieved previous summary: {len(previous_summary)} chars"
            )
        else:
            logger.info("[Summary Task] No previous summary found (first message)")
            previous_summary = ""

        # 2. Prepare new messages for summarization
        new_messages = [
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": agent_response}
        ]

        # Optionally fetch a few recent messages from memory for better context
        # (This ensures summary generation has slightly more context than just the latest exchange)
        try:
            recent_memories = memory_service.get_recent_by(
                user_id=user_id,
                run_id=project_id,
                top_k=4  # Get 4 recent messages (2 exchanges) for context
            )

            if recent_memories:
                # Prepend recent messages to new_messages for richer context
                context_messages = []
                for memory in recent_memories:
                    # Extract role and content from memory
                    role = "user" if memory.get("role") == "user" else "assistant"
                    content = memory.get("memory", "")
                    if content:
                        context_messages.append({"role": role, "content": content})

                # Combine: recent context + latest exchange
                new_messages = context_messages + new_messages

                logger.debug(
                    f"[Summary Task] Added {len(context_messages)} recent messages for context"
                )

        except Exception as e:
            logger.warning(
                f"[Summary Task] Could not fetch recent messages for context: {e}. "
                "Proceeding with just the latest exchange."
            )

        # 3. Generate updated summary using LLM
        logger.info(
            f"[Summary Task] Generating summary with {len(new_messages)} messages"
        )

        updated_summary = await summary_generator.generate_summary(
            previous_summary=previous_summary,
            new_messages=new_messages
        )

        if not updated_summary:
            logger.error(
                f"[Summary Task] Summary generation failed for {agent_name} - "
                "no summary returned from generator"
            )
            return {
                "success": False,
                "agent": agent_name,
                "user_id": user_id,
                "project_id": project_id,
                "error": "Summary generation returned None"
            }

        logger.info(
            f"[Summary Task] ✓ Generated summary: {len(updated_summary)} chars"
        )

        # 4. Store updated summary in Redis
        metadata = {
            "agent_name": agent_name,
            "message_count": len(new_messages),
            "previous_summary_length": len(previous_summary),
            "new_summary_length": len(updated_summary)
        }

        success = await summary_service.update_summary(
            user_id=user_id,
            project_id=project_id,
            summary=updated_summary,
            metadata=metadata
        )

        if success:
            logger.info(
                f"[Summary Task] ✓ Summary stored successfully in Redis for {agent_name} - "
                f"user: {user_id}, project: {project_id}, length: {len(updated_summary)} chars"
            )
        else:
            logger.error(
                f"[Summary Task] ✗ Failed to store summary in Redis for {agent_name}"
            )

        return {
            "success": success,
            "agent": agent_name,
            "user_id": user_id,
            "project_id": project_id,
            "summary_length": len(updated_summary),
            "previous_summary_length": len(previous_summary),
            "messages_processed": len(new_messages)
        }

    except litellm.RateLimitError as rate_limit_error:
        # Handle rate limit errors gracefully
        logger.error(
            f"[Summary Task] ⚠ Rate limit error during summary generation: {rate_limit_error}. "
            "Task will retry."
        )
        # Re-raise to trigger Taskiq retry
        raise

    except Exception as exc:
        logger.error(
            f"[Summary Task] ✗ Failed to generate summary for {agent_name}: {str(exc)}",
            exc_info=True
        )
        # Re-raise to trigger Taskiq retry
        raise
    finally:
        try:
            await summary_service.close()
        except Exception as close_error:
            logger.warning(
                f"[Summary Task] Failed to close summary service: {close_error}"
            )
