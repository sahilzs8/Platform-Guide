"""Governance agent configuration for per-agent control.

Adding a new agent to governance
================================
1. Thinking messages + label/intervention detection (full governance):
   → Add the agent name to GOVERNANCE_NOTIFY_AGENTS below.
   The agent will be analysed by the governance LLM, labels/observations
   will be stored, intervention directives will be issued when policy
   triggers, AND user-facing "thinking" messages will be emitted.

2. Label/intervention detection only (silent observation):
   → Add the agent name to GOVERNANCE_OBSERVE_ONLY_AGENTS below.
   The agent will still be analysed and can trigger pause directives
   (e.g. RETRY.UNBOUNDED), but it will NOT produce any thinking
   messages visible to the user.

In both cases the agent name must match the `name` attribute on the
ADK agent instance (e.g. ``agent.name``).
"""

import os
from typing import Set

# Parent/main agents — publish to governance AND can trigger thinking messages
GOVERNANCE_NOTIFY_AGENTS: Set[str] = {
    "UserBuddy",
    "header_identifier_sequential",
    "schema_identifier",
    "sql_agent",
    "VisualizationAgent",
}

# Sub-agents — publish to governance for label detection ONLY (no thinking messages)
# These are still observed for loop/retry detection but do not emit user-facing updates
GOVERNANCE_OBSERVE_ONLY_AGENTS: Set[str] = {
    "sql_query_generator",
    "sql_query_reviewer",
    "header_generator",
    "header_identifier_reviewer_agent",
}

# Combined set for backwards-compat checks
GOVERNANCE_ENABLED_AGENTS: Set[str] = GOVERNANCE_NOTIFY_AGENTS | GOVERNANCE_OBSERVE_ONLY_AGENTS


def _governance_global_enabled() -> bool:
    """Return True if governance streaming is enabled globally (env)."""
    return os.environ.get("ENABLE_GOVERNANCE_STREAMING", "false").lower() == "true"


def is_governance_enabled(agent_name: str) -> bool:
    """Check if governance publishing is enabled for an agent.

    Governance can be controlled at two levels:
    1. Global: ENABLE_GOVERNANCE_STREAMING must be "true"
    2. Per-agent: GOVERNANCE_ENABLE_<AGENT_NAME> can override

    Args:
        agent_name: Name of the agent

    Returns:
        bool: True if governance should be enabled for this agent

    Examples:
        # Enable governance globally
        ENABLE_GOVERNANCE_STREAMING=true

        # Disable for specific agent
        GOVERNANCE_ENABLE_USERBUDDY=false

        # Enable for agent not in default list
        GOVERNANCE_ENABLE_MYAGENT=true
    """
    # Check global flag
    global_enabled = _governance_global_enabled()
    if not global_enabled:
        return False

    # Check per-agent override
    # Convert agent name to environment variable format: "UserBuddy" -> "USERBUDDY"
    agent_env_key = f"GOVERNANCE_ENABLE_{agent_name.upper().replace(' ', '_')}"
    agent_env_value = os.environ.get(agent_env_key)

    # If per-agent setting exists, use it
    if agent_env_value is not None:
        return agent_env_value.lower() == "true"

    # Otherwise, check if agent is in either tier
    return agent_name in GOVERNANCE_ENABLED_AGENTS


def should_notify_user(agent_name: str) -> bool:
    """Check if an agent's governance decisions should emit thinking messages.

    Only agents in GOVERNANCE_NOTIFY_AGENTS produce user-facing thinking messages.
    Observe-only agents are monitored for labels/directives but stay silent to the user.

    Args:
        agent_name: Name of the agent

    Returns:
        bool: True if thinking messages should be emitted for this agent
    """
    return agent_name in GOVERNANCE_NOTIFY_AGENTS


# =============================================================================
# Observation Configuration
# =============================================================================

# How long to retain observations in the database (days)
OBSERVATION_RETENTION_DAYS = int(
    os.environ.get("GOVERNANCE_OBSERVATION_RETENTION_DAYS", "90")
)

# Whether to store observations (can be disabled in dev/test)
OBSERVATION_STORAGE_ENABLED = os.environ.get(
    "GOVERNANCE_OBSERVATION_STORAGE_ENABLED", "true"
).lower() == "true"

# Time window for pillar aggregation queries (hours)
PILLAR_AGGREGATION_WINDOW_HOURS = int(
    os.environ.get("GOVERNANCE_PILLAR_AGGREGATION_WINDOW_HOURS", "24")
)


# =============================================================================
# Pillar Configuration
# =============================================================================

# MVP pillars for governance observations
MVP_PILLARS = [
    "SAFETY",
    "CORRECTNESS",
    "ALIGNMENT",
    "GUARDRAILS",
    "TRACKING",
]

# Whether to reject unknown labels (strict mode) or log warnings
STRICT_LABEL_VALIDATION = os.environ.get(
    "GOVERNANCE_STRICT_LABEL_VALIDATION", "false"
).lower() == "true"


# =============================================================================
# Intervention / Redis TTL (Governance v1)
# =============================================================================

# Max expected duration of a conversation turn (minutes); used for labels TTL
MAX_DURATION_MINUTES = int(
    os.environ.get("GOVERNANCE_MAX_DURATION_MINUTES", "20")
)
# Extra buffer (minutes) added to labels TTL
SAFETY_BUFFER_MINUTES = int(
    os.environ.get("GOVERNANCE_SAFETY_BUFFER_MINUTES", "15")
)
# TTL for directive keys (minutes); short-lived, overwritten if re-issued
DIRECTIVE_TTL_MINUTES = int(
    os.environ.get("GOVERNANCE_DIRECTIVE_TTL_MINUTES", "12")
)
