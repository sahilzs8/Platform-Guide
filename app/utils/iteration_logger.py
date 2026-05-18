"""Utility helpers for logging agent iterations to a shared file."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
import json


LOG_FILE = Path("iteration_test.txt")


def append_iteration_log(agent_name: str, iteration: int | None, phase: str, data: Any) -> None:
    """Append a structured iteration entry to the shared log file.

    Args:
        agent_name: Identifier for the agent (e.g. "sql_agent", "recon_agent").
        iteration: The loop iteration number (1-based) when available, else None.
        phase: Logical phase marker such as "generator_start" or "reviewer_response".
        data: Arbitrary payload describing the context or outputs.
    """

    try:
        entry = {
            "timestamp": datetime.utcnow().isoformat(timespec="seconds"),
            "agent": agent_name,
            "iteration": iteration,
            "phase": phase,
            "data": data,
        }

        with LOG_FILE.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, default=str) + "\n")
    except Exception:
        # Logging must never break the main workflow; swallow all errors.
        pass
