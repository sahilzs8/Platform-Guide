"""
Tool Rate Limit Plugin

Prevents excessive tool calls within a single user message by enforcing
per-tool call limits. When a tool exceeds its limit, an error response
is returned to the LLM so it can adjust its behavior.
"""

from typing import Any, Dict, Optional, Iterable

from google.genai import types
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.agents.invocation_context import InvocationContext
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext

from app.services.logging_service import get_logger

logger = get_logger(__name__)

DEFAULT_MAX_CALLS_PER_TOOL_PER_TURN = 3


class ToolRateLimitPlugin(BasePlugin):
    """
    Plugin that limits tool calls per turn to prevent runaway tool usage.

    This plugin tracks tool calls within each user message and returns an error
    response when a tool exceeds its configured limit, allowing the LLM to
    adjust its approach.

    Key behaviors:
    - Counters reset at the start of each user message (on_user_message_callback)
    - Limits enforced before each tool call (before_tool_callback)
    - Per-tool, per-user-message tracking (not cumulative across messages)

    Attributes:
        max_calls_per_tool_per_turn: Maximum times any single tool can be
            called within one user message. Default is 3.
        _tool_call_counts: Internal counter dict tracking {tool_name: count}
            for the current user message.
    """

    def __init__(
        self,
        max_calls_per_tool_per_turn: int = DEFAULT_MAX_CALLS_PER_TOOL_PER_TURN,
        per_tool_limits: Optional[Dict[str, int]] = None,
        excluded_tool_names: Optional[Iterable[str]] = None,
    ) -> None:
        """
        Initialize the Tool Rate Limit Plugin.

        Args:
            max_calls_per_tool_per_turn: Maximum calls allowed per tool per turn.
                Set to 0 or negative to disable limiting.
            per_tool_limits: Optional per-tool overrides. If provided, a tool's effective
                limit becomes per_tool_limits[tool_name] (when present) instead of the
                global max_calls_per_tool_per_turn.
            excluded_tool_names: Tool names to exclude from rate limiting (e.g. workflow_manager_tool).
        """
        super().__init__(name="tool_rate_limit_plugin")
        self.max_calls_per_tool_per_turn = max_calls_per_tool_per_turn
        self.per_tool_limits: Dict[str, int] = dict(per_tool_limits or {})
        self.excluded_tool_names = set(excluded_tool_names or [])
        self._tool_call_counts: Dict[str, int] = {}

        logger.info(
            f"[Tool Rate Limit Plugin] Initialized with "
            f"max_calls_per_tool_per_turn={max_calls_per_tool_per_turn}"
            + (f", per_tool_limits={self.per_tool_limits}" if self.per_tool_limits else "")
            + (f", excluded_tools={self.excluded_tool_names}" if self.excluded_tool_names else "")
        )

    def _reset_counts(self, reason: str) -> None:
        """
        Reset counters for a fresh user message scope.

        Args:
            reason: Short label for reset reason in logs.
        """
        previous_counts = dict(self._tool_call_counts)
        self._tool_call_counts.clear()

        if previous_counts:
            logger.debug(
                "[Tool Rate Limit Plugin] Counter reset (%s). Previous counts: %s",
                reason,
                previous_counts,
            )

    async def on_user_message_callback(
        self,
        *,
        invocation_context: InvocationContext,
        user_message: types.Content,
    ) -> Optional[types.Content]:
        """
        Reset tool call counters at the start of each user message.

        This callback runs once when a new user message is received,
        so all tool call counters are reset for that message scope.

        Args:
            invocation_context: The context for the current invocation.
            user_message: Incoming user message content.

        Returns:
            None to allow normal processing to continue.
        """
        self._reset_counts("new_user_message")
        return None  # Continue normal processing

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: Dict[str, Any],
        tool_context: ToolContext,
    ) -> Optional[Dict[str, Any]]:
        """
        Check and enforce tool call limits before each tool execution.

        This callback is invoked before a tool runs. It increments the
        call counter for the tool and checks against the configured limit.
        If the limit is exceeded, it returns an error response dict that
        short-circuits the tool call and informs the LLM.

        Args:
            tool: The tool instance about to be executed.
            tool_args: The arguments for the tool call.
            tool_context: The context for the tool execution.

        Returns:
            None to allow the tool to execute normally.
            Dict with error information if the tool limit is exceeded,
            which short-circuits the tool call.
        """
        tool_name = tool.name

        # Skip rate limiting for excluded tools
        if tool_name in self.excluded_tool_names:
            return None

        # Skip if limiting is disabled
        effective_limit = self.per_tool_limits.get(tool_name, self.max_calls_per_tool_per_turn)
        if effective_limit <= 0:
            return None

        # Increment counter
        current_count = self._tool_call_counts.get(tool_name, 0)
        new_count = current_count + 1
        self._tool_call_counts[tool_name] = new_count

        logger.debug(
            f"[Tool Rate Limit Plugin] Tool '{tool_name}' call count: "
            f"{new_count}/{effective_limit}"
        )

        # Check limit
        if new_count > effective_limit:
            error_message = (
                f"STOP: Tool '{tool_name}' has exceeded the maximum allowed calls "
                f"({effective_limit}) for this turn. "
                f"Do NOT call this tool again. You MUST return a final JSON response immediately using whatever results you already have."
            )

            logger.warning(
                f"[Tool Rate Limit Plugin] Rate limit exceeded for tool "
                f"'{tool_name}' (attempt {new_count}, limit "
                f"{effective_limit})"
            )

            # Return error dict to short-circuit tool call
            # This response goes back to the LLM as the tool result
            return {
                "error": "tool_rate_limit_exceeded",
                "message": error_message,
                "tool_name": tool_name,
                "call_count": new_count,
                "limit": effective_limit,
            }

        return None  # Allow tool execution

    def get_current_counts(self) -> Dict[str, int]:
        """
        Get the current tool call counts for debugging/monitoring.

        Returns:
            Dict mapping tool names to their current call counts.
        """
        return dict(self._tool_call_counts)
