"""
Workflow Re-Run Utilities

Pure utility module for extracting entry inputs when re-executing workflows
with new files. The LLM (User Buddy) is responsible for intelligent file mapping
decisions.

Key concepts:
- Entry inputs: The initial file bindings (type: "file") that a workflow needs
  from the user. Intermediate bindings (type: "workflow_step") are produced by
  other steps and don't need user-provided files.
- File mapping: The LLM examines available files and decides which should replace
  each original entry input file, using its file reading tools for intelligent
  schema comparison.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class EntryInput:
    """An input binding that requires a user-provided file."""

    binding_key: str  # e.g., "header_file1"
    input_type: str  # "single_file" or "multi_file"
    original_file_ids: List[str]  # original file id(s)
    original_filenames: List[str]  # original filename(s)
    used_by_steps: List[Dict[str, Any]] = field(default_factory=list)
    expected_columns: Optional[List[str]] = None  # columns from step config for matching


@dataclass
class AvailableFile:
    """A file currently available in the user's session."""

    file_id: str
    filename: str
    status: str
    columns: Optional[List[str]] = None


def extract_entry_inputs_from_steps(
    steps: List[Dict[str, Any]],
    file_information: Optional[Dict[str, Any]] = None,
) -> List[EntryInput]:
    """
    Scan workflow steps' input_bindings to identify entry inputs (type: "file").

    Entry inputs are the initial file bindings that need user-provided files.
    Bindings with type: "workflow_step" are intermediate (produced by other steps)
    and are excluded.

    Deduplicates by file_id: if the same original file is referenced by multiple
    steps, it appears once with all referencing steps listed.

    Args:
        steps: List of step dicts (serialized WorkflowStep format). Each must have
            at least 'input_bindings', 'step_id', 'name', 'step_type', 'step_index'.
        file_information: Optional dict mapping file_id -> {filename, status, ...}
            for resolving file_ids to filenames.

    Returns:
        List of EntryInput objects, one per unique entry file.
    """
    file_information = file_information or {}

    # Track by file_id to deduplicate
    # file_id -> {binding_key, input_type, original_filenames, used_by_steps}
    seen_file_ids: Dict[str, Dict[str, Any]] = {}
    # For multi-file bindings, track by frozenset of ids
    seen_multi_ids: Dict[frozenset, Dict[str, Any]] = {}

    for step in steps:
        input_bindings = step.get("input_bindings") or {}
        step_info = {
            "step_id": str(step.get("step_id", "")),
            "step_name": step.get("name", ""),
            "step_type": step.get("step_type", ""),
            "step_index": step.get("step_index", 0),
        }

        for binding_key, binding_value in input_bindings.items():
            if not isinstance(binding_value, dict):
                continue

            binding_type = binding_value.get("type", "")
            if binding_type != "file":
                continue

            # Single file: {"type": "file", "id": "..."}
            if "id" in binding_value:
                file_id = binding_value["id"]
                if file_id in seen_file_ids:
                    seen_file_ids[file_id]["used_by_steps"].append(step_info)
                else:
                    file_info = file_information.get(file_id, {})
                    filename = file_info.get("filename", f"file_{file_id[:8]}")
                    if isinstance(file_info, dict):
                        filename = file_info.get("filename", filename)

                    seen_file_ids[file_id] = {
                        "binding_key": binding_key,
                        "input_type": "single_file",
                        "original_file_ids": [file_id],
                        "original_filenames": [filename],
                        "used_by_steps": [step_info],
                    }

            # Multi file: {"type": "file", "ids": ["...", "..."]}
            elif "ids" in binding_value:
                file_ids = binding_value["ids"]
                ids_key = frozenset(file_ids)

                if ids_key in seen_multi_ids:
                    seen_multi_ids[ids_key]["used_by_steps"].append(step_info)
                else:
                    filenames = []
                    for fid in file_ids:
                        file_info = file_information.get(fid, {})
                        fname = file_info.get("filename", f"file_{fid[:8]}") if isinstance(file_info, dict) else f"file_{fid[:8]}"
                        filenames.append(fname)

                    seen_multi_ids[ids_key] = {
                        "binding_key": binding_key,
                        "input_type": "multi_file",
                        "original_file_ids": list(file_ids),
                        "original_filenames": filenames,
                        "used_by_steps": [step_info],
                    }

    # Build EntryInput list
    entry_inputs = []

    for data in seen_file_ids.values():
        entry_inputs.append(EntryInput(**data))

    for data in seen_multi_ids.values():
        entry_inputs.append(EntryInput(**data))

    # Disambiguate duplicate binding_keys (e.g., two config steps both named "input_file")
    key_counts: Dict[str, List[int]] = {}
    for i, ei in enumerate(entry_inputs):
        key_counts.setdefault(ei.binding_key, []).append(i)

    for key, indices in key_counts.items():
        if len(indices) > 1:
            for idx in indices:
                ei = entry_inputs[idx]
                suffix = ei.original_filenames[0] if ei.original_filenames else ei.original_file_ids[0][:8]
                ei.binding_key = f"{ei.binding_key} ({suffix})"

    return entry_inputs
