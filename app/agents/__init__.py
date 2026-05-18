"""Agents package.

Keep this module import-safe: do not eagerly import concrete runners/agents here.
Some runners have heavy side effects at import time (e.g. observability setup),
and tests frequently import submodules under `app.agents.*`.
"""

from .base import BaseAgentRunner

__all__ = [
    "BaseAgentRunner",
]
