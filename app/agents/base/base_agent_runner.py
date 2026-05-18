from abc import ABC, abstractmethod
from typing import Optional, Any, List, Dict
import inspect
import json
from dotenv import load_dotenv
from google.adk.runners import Runner
from google.adk.events.event import Event
from google.adk.sessions import DatabaseSessionService
from google.adk.sessions import Session
from google.genai.types import Content, Part
from ...core.database import get_agent_session_service
from google.adk.plugins.base_plugin import BasePlugin
from .plugins.tool_rate_limit_plugin import ToolRateLimitPlugin
from app.utils.llm_cost import (
    empty_cost_summary,
    extract_adk_event_cost_summary,
    merge_cost_summaries,
)
from app.services.logging_service import get_logger

load_dotenv()

logger = get_logger(__name__)

DEFAULT_MAX_CALLS_PER_TOOL_PER_TURN = 3
TOKEN_BUDGET_EXCEEDED_KEY = "token_budget_exceeded"


class BaseAgentRunner(ABC):
    """
    Base class for all agent runners providing common session management
    and agent interaction patterns.
    """

    def __init__(
        self,
        app_name: str,
        user_id: str,
        plugins: Optional[List[BasePlugin]] = None,
        max_calls_per_tool_per_turn: int = DEFAULT_MAX_CALLS_PER_TOOL_PER_TURN,
        per_tool_limits: Optional[Dict[str, int]] = None,
        enable_tool_rate_limiting: bool = True,
        max_total_tokens: Optional[int] = None,
    ):
        self.app_name = app_name
        self._session_service: Optional[DatabaseSessionService] = None
        self._runner: Optional[Runner] = None
        self.user_id = user_id

        # Build plugins list with optional rate limiter
        all_plugins = list(plugins) if plugins else []

        if enable_tool_rate_limiting:
            rate_limit_plugin = ToolRateLimitPlugin(
                max_calls_per_tool_per_turn=max_calls_per_tool_per_turn,
                per_tool_limits=per_tool_limits,
            )
            # Insert at beginning so it runs first
            all_plugins.insert(0, rate_limit_plugin)

        self.plugins: Optional[List[BasePlugin]] = all_plugins if all_plugins else None
        self.last_run_cost_summary = empty_cost_summary()
        self.max_total_tokens = max_total_tokens
    
    @property
    @abstractmethod
    def agent(self) -> Any:
        """Return the specific agent instance for this runner."""
        pass
    
    @property
    def session_service(self) -> DatabaseSessionService:
        """Get the singleton database session service (lazy-loaded)."""
        if self._session_service is None:
            self._session_service = get_agent_session_service()
        return self._session_service
    
    @property
    def runner(self) -> Runner:
        """Get the Runner instance for this agent (lazy-loaded)."""
        if self._runner is None:
            self._runner = Runner(
                agent=self.agent,
                app_name=self.app_name,
                session_service=self.session_service,
                plugins= self.plugins # Passing this plugin when creating runner internally

            )
        return self._runner

    async def get_or_create_session(self, user_id: str, session_id:str) -> Session:
        """
        Create a new session for the given unique user ID or retrieve existing one.
        
        Args:
            user_id: The unique user ID (can include context like file_id, job_id, etc.)
            
        Returns:
            Session: Existing session if found, or newly created session
        """
        try:
            # Try to get existing session for this unique user ID and app
            session = await self.session_service.get_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=session_id
            )
            
            if session:
                print(f"Retrieving existing session with id {session_id} for user {user_id} in app (i.e. agent) {self.app_name}")
                return session
                
        except Exception as e:
            print(f"Error retrieving existing sessions for user {user_id} with session id {session_id}: {e}, creating new session")
        
        # Create a new session if none found or error occurred.
        # This can race when multiple tool calls for the same app/user/session_id
        # start concurrently in the same turn.
        print(f"No existing sessions found for user {user_id} in app {self.app_name} with session id {session_id}, creating new session with same id")
        try:
            return await self.session_service.create_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=session_id
            )
        except Exception as create_error:
            print(
                f"Error creating session for user {user_id} with session id {session_id}: {create_error}. "
                "Retrying get_session in case another concurrent request created it first."
            )
            try:
                session = await self.session_service.get_session(
                    app_name=self.app_name,
                    user_id=user_id,
                    session_id=session_id
                )
                if session:
                    print(
                        f"Recovered existing session with id {session_id} for user {user_id} "
                        f"in app {self.app_name} after concurrent create race"
                    )
                    return session
            except Exception as retry_error:
                print(
                    f"Error retrieving session after create failure for user {user_id} "
                    f"with session id {session_id}: {retry_error}"
                )
            raise create_error
    
    async def run_agent(
        self,
        input_data: Any,
        session_id: str,
        state_delta: Optional[dict[str, Any]] = None,
    ) -> Optional[str]:
        """
        Main entry point for running the agent.
        
        This method retrieves or creates a session and executes the agent with the prepared input.
        
        Args:
            user_id: The unique user ID (should be generated by subclasses before calling this method)
            input_data: Input data that will be prepared for the agent
            
        Returns:
            Optional[str]: Agent response text, or None if no response
        """
        print(f"Creating/retrieving session for unique user {self.user_id} in app {self.app_name}")
        session = await self.get_or_create_session(self.user_id, session_id)
        # print("Event from the session", session.events)

        user_inputs = await self.prepare_user_input(input_data)
        response = await self.call_agent_async(
            self.runner,
            session.id,
            user_inputs,
            state_delta=state_delta,
        )
        
        print(f"Agent {self.app_name} response: {response}")
        return response
    
    @abstractmethod
    async def prepare_user_input(self, input_data: Any) -> List[str]:
        """
        Prepare the user input for the agent.
        Must be implemented by subclasses for custom input formatting.
        
        Args:
            input_data: Input data that will be prepared for the agent
            session: Current session containing plugin data in state
            
        Returns:
            List[str]: Prepared input strings for the agent
        """
        pass
    
    async def call_agent_async(
        self,
        runner: Runner,
        session_id: str,
        user_inputs: List[str],
        state_delta: Optional[dict[str, Any]] = None,
    ) -> Optional[str]:
        """Execute the agent and process the response."""
        parts = [Part(text=user_input) for user_input in user_inputs]
        content = Content(role="user", parts=parts)
        final_response_text = None
        self.last_run_cost_summary = empty_cost_summary()

        try:
            async for event in runner.run_async(
                user_id=self.user_id,
                session_id=session_id,
                new_message=content,
                state_delta=state_delta,
            ):
                if not getattr(event, "partial", False):
                    event_cost_summary = extract_adk_event_cost_summary(event)
                    if event_cost_summary:
                        self.last_run_cost_summary = merge_cost_summaries(
                            self.last_run_cost_summary,
                            event_cost_summary,
                        )

                    if (
                        self.max_total_tokens
                        and self.last_run_cost_summary["total_tokens"] >= self.max_total_tokens
                    ):
                        logger.warning(
                            "[%s] Token budget exceeded: %d >= %d — stopping agent loop",
                            self.app_name,
                            self.last_run_cost_summary["total_tokens"],
                            self.max_total_tokens,
                        )
                        final_response_text = json.dumps({TOKEN_BUDGET_EXCEEDED_KEY: True})
                        break

                print("**Event from the runner", event)
                response = await self.process_agent_response(event)
                if response:
                    final_response_text = response
        except Exception as e:
            print(f"Error during {self.app_name} agent call: {e}")
            raise
        finally:
            await self._close_plugins()

        return final_response_text

    async def _close_plugins(self) -> None:
        """Close request-scoped plugins that expose cleanup hooks."""
        if not self.plugins:
            return

        for plugin in self.plugins:
            close_fn = getattr(plugin, "close", None)
            if not callable(close_fn):
                continue

            try:
                maybe_awaitable = close_fn()
                if inspect.isawaitable(maybe_awaitable):
                    await maybe_awaitable
            except Exception as exc:
                print(f"Error closing plugin {getattr(plugin, 'name', type(plugin).__name__)}: {exc}")
    
    async def process_agent_response(self, event: Event) -> Optional[str]:
        """
        Process individual agent response events.
        Can be overridden by subclasses for custom response processing.
        """
        if event.is_final_response():
            if (
                event.content
                and event.content.parts
                and hasattr(event.content.parts[0], "text")
                and event.content.parts[0].text
            ): 
                return event.content.parts[0].text.strip()
        return None 
