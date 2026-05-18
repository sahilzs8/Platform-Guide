"""Assemble per-turn LLM runtime input as four canonical named blocks.

The four blocks — USER, GENERAL_INFO, TASK_INFO, INSTRUCTION — form the
"content" half of a two-tier agent context: the agent's system prompt carries
the static IDENTITY/OBJECTIVE/TOOLS/TASK_EXECUTION/INTERACTION/SAFETY/
OUTPUT_FORMAT sections; this helper formats the dynamic per-turn payload that
those prompts expect to be wrapped around.

Callers build a mapping of block name to body string and this helper returns
them as a list of XML-tagged strings in canonical order, skipping empty bodies.
"""

from __future__ import annotations

from typing import Mapping

RUNTIME_BLOCK_ORDER: tuple[str, ...] = (
    "USER",
    "GENERAL_INFO",
    "TASK_INFO",
    "INSTRUCTION",
)


def build_runtime_context(blocks: Mapping[str, str]) -> list[str]:
    """Return runtime blocks as XML-tagged strings in canonical order.

    Empty or falsy bodies are skipped so short turns stay short. Unknown block
    names raise ``ValueError`` so typos surface immediately instead of being
    silently dropped.
    """
    unknown = set(blocks) - set(RUNTIME_BLOCK_ORDER)
    if unknown:
        raise ValueError(f"Unknown runtime blocks: {sorted(unknown)}")

    out: list[str] = []
    for name in RUNTIME_BLOCK_ORDER:
        body = blocks.get(name)
        if not body:
            continue
        out.append(f"<{name}>\n{body}\n</{name}>")
    return out
