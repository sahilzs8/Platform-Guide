"""
Summary Generation Service using Azure OpenAI via LiteLLM.

This service generates and maintains rolling conversation summaries
for long-running conversations, helping agents maintain context over time.
"""

import os
import logging
from typing import List, Dict, Any, Optional
import litellm

logger = logging.getLogger(__name__)


class SummaryGenerator:
    """
    Service for generating conversation summaries using Azure OpenAI.

    Uses litellm to call Azure OpenAI gpt-4o-mini for generating concise,
    context-rich summaries of conversations.
    """

    # System prompt for conversation summarization
    SUMMARIZATION_SYSTEM_PROMPT = """You are an expert at creating concise, context-rich conversation summaries for ETL and data analysis workflows.

Your task is to maintain a rolling summary that captures:
1. Key decisions and instructions from the user
2. Important file configurations and data specifications
3. ETL transformations and business rules defined
4. Data analysis insights and findings
5. Current workflow state and next steps

Guidelines:
- If previous_summary is empty, create a fresh summary from the new messages
- If previous_summary exists, update it by:
  * Preserving critical context from previous_summary
  * Adding new information from new messages
  * Removing redundant or superseded information
  * Maintaining chronological coherence
- Keep summaries concise 
- Focus on actionable facts and decisions, not conversational pleasantries
- Use bullet points for clarity
- Prioritize recent context while preserving essential historical context

Output only the updated summary text, without any preamble or explanation."""

    def __init__(self):
        """Initialize Summary Generator with Azure OpenAI configuration."""
        # Azure OpenAI configuration from environment
        self.azure_api_key = os.environ.get("AZURE_AI_API_KEY")
        self.azure_api_base = os.environ.get("AZURE_AI_API_BASE")

        # Model configuration - gpt-4o-nano
        self.model_name = "azure_ai/gpt-4o-mini"

        # Validate configuration
        if not self.azure_api_key or not self.azure_api_base:
            raise ValueError(
                "Azure OpenAI configuration missing. Required env vars: "
                "AZURE_AI_API_KEY, AZURE_AI_API_BASE"
            )

        logger.info(f"SummaryGenerator initialized with model: {self.model_name}")

    async def generate_summary(
        self,
        previous_summary: str,
        new_messages: List[Dict[str, Any]],
        max_retries: int = 3
    ) -> Optional[str]:
        """
        Generate an updated conversation summary.

        Args:
            previous_summary: Previous summary text (empty string for first message)
            new_messages: List of new messages to incorporate
                         Each message: {"role": "user/assistant", "content": "..."}
            max_retries: Maximum number of retry attempts on failure

        Returns:
            Updated summary text or None on failure
        """
        try:
            # Format the summarization prompt
            user_prompt = self._format_summarization_prompt(
                previous_summary=previous_summary,
                new_messages=new_messages
            )

            logger.debug(
                f"Generating summary: previous_length={len(previous_summary)}, "
                f"new_messages_count={len(new_messages)}"
            )

            # Call Azure OpenAI via litellm
            response = await litellm.acompletion(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": self.SUMMARIZATION_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt}
                ],
                api_key=self.azure_api_key,
                api_base=self.azure_api_base,
                temperature=0.3,  # Lower temperature for more consistent summaries
                max_tokens=1000,  # Limit summary length
                num_retries=max_retries
            )

            # Extract summary from response
            summary = response.choices[0].message.content.strip()

            logger.info(
                f"Generated summary: length={len(summary)} chars, "
                f"messages_processed={len(new_messages)}"
            )

            return summary

        except litellm.RateLimitError as e:
            logger.error(f"Rate limit error during summary generation: {e}")
            raise  # Re-raise to handle at higher level

        except Exception as e:
            logger.error(f"Error generating summary: {e}", exc_info=True)
            return None

    def _format_summarization_prompt(
        self,
        previous_summary: str,
        new_messages: List[Dict[str, Any]]
    ) -> str:
        """
        Format the user prompt for summarization.

        Args:
            previous_summary: Previous summary text
            new_messages: List of new messages

        Returns:
            Formatted prompt string
        """
        prompt_parts = []

        # Add previous summary if it exists
        if previous_summary:
            prompt_parts.append("=== PREVIOUS SUMMARY ===")
            prompt_parts.append(previous_summary)
            prompt_parts.append("")

        # Add new messages
        prompt_parts.append("=== NEW MESSAGES ===")
        for idx, message in enumerate(new_messages, 1):
            role = message.get("role", "unknown")
            content = message.get("content", "")
            prompt_parts.append(f"[{idx}] {role.upper()}: {content}")

        prompt_parts.append("")
        prompt_parts.append("=== TASK ===")
        if previous_summary:
            prompt_parts.append(
                "Update the previous summary by incorporating the new messages. "
                "Preserve critical context and add new information. "
                "Remove redundant or superseded information."
            )
        else:
            prompt_parts.append(
                "Create a concise summary of the conversation based on the messages above."
            )

        return "\n".join(prompt_parts)

    def generate_summary_sync(
        self,
        previous_summary: str,
        new_messages: List[Dict[str, Any]],
        max_retries: int = 3
    ) -> Optional[str]:
        """
        Synchronous version of generate_summary for non-async contexts.

        Args:
            previous_summary: Previous summary text
            new_messages: List of new messages
            max_retries: Maximum retry attempts

        Returns:
            Updated summary text or None on failure
        """
        try:
            user_prompt = self._format_summarization_prompt(
                previous_summary=previous_summary,
                new_messages=new_messages
            )

            logger.debug(
                f"Generating summary (sync): previous_length={len(previous_summary)}, "
                f"new_messages_count={len(new_messages)}"
            )

            response = litellm.completion(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": self.SUMMARIZATION_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt}
                ],
                api_key=self.azure_api_key,
                api_base=self.azure_api_base,
                temperature=0.3,
                max_tokens=1000,
                num_retries=max_retries
            )

            summary = response.choices[0].message.content.strip()

            logger.info(
                f"Generated summary (sync): length={len(summary)} chars, "
                f"messages_processed={len(new_messages)}"
            )

            return summary

        except litellm.RateLimitError as e:
            logger.error(f"Rate limit error during summary generation (sync): {e}")
            raise

        except Exception as e:
            logger.error(f"Error generating summary (sync): {e}", exc_info=True)
            return None
