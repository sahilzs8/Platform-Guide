"""
Workflow Manager Tool for Agent Workflow Building

This module provides a unified tool for agents to manage workflows following
the "Draft freely -> Activate when confident -> Execute" mental model.

Supported Actions:
- create_workflow: Create new workflow in DRAFT status
- list_workflows: List all workflows scoped to owner_user_id and project_id
- add_step: Add step to workflow (DRAFT by default)
- update_step: Update existing step specification
- activate_step: Transition step from DRAFT to ACTIVE
- update_workflow: Update workflow metadata (name, description, status)
- run_step: Execute single entry step (requires Workflow Engine)
- run_workflow: Execute full workflow (requires Workflow Engine; no payload needed for first run)
- get_workflow: Get workflow with all steps
- get_workflow_entry_inputs: Discover entry inputs (files needed) for a workflow
- prepare_rerun: Validate and prepare workflow for re-execution with new file mappings

Agent Mental Model:
    "Draft freely -> Activate when confident -> Execute"

Recommended Agent Flow:
    1. Create workflow
    2. Add step in draft
    3. Activate step
    4. Execute step or workflow

Re-Run Flow:
    1. get_workflow_entry_inputs -> discover required files + auto-mapping suggestions
    2. Confirm mappings with user
    3. prepare_rerun -> validate and build new input bindings
    4. run_workflow -> execute (pending engine integration)
"""

from typing import Dict, Any, List, Optional
from google.adk.tools import ToolContext

from app.managers.workflow_manager import WorkflowManagerRegistry
from app.managers.file_manager.file_manager_registry import FileManagerRegistry
from app.models.workflow import Workflow
from app.models.workflow_step import WorkflowStep
from app.enums import StepState
from app.core.database import get_db
from app.services.logging_service import get_logger
from app.schemas.step_spec import validate_step_spec, validate_input_bindings
from app.utils.workflow_rerun_utils import (
    AvailableFile,
    extract_entry_inputs_from_steps,
)

logger = get_logger(__name__)

# Singleton registry instance
_registry: Optional[WorkflowManagerRegistry] = None


def _get_registry() -> WorkflowManagerRegistry:
    """Get or create the WorkflowManagerRegistry singleton."""
    global _registry
    if _registry is None:
        _registry = WorkflowManagerRegistry()
    return _registry




# ============================================================================
# Serialization Helpers
# ============================================================================


def serialize_workflow(workflow: Workflow) -> Dict[str, Any]:
    """
    Serialize a Workflow model to a dictionary for JSON response.
    
    Args:
        workflow: The Workflow model instance
        
    Returns:
        Dictionary representation of the workflow
    """
    return {
        "workflow_id": str(workflow.workflow_id),
        "name": workflow.name,
        "description": workflow.description,
        "status": workflow.status,
        "owner_user_id": workflow.owner_user_id,
        "project_id": workflow.project_id,
        "created_at": workflow.created_at.isoformat() if workflow.created_at else None,
        "updated_at": workflow.updated_at.isoformat() if workflow.updated_at else None,
    }


def serialize_step(step: WorkflowStep) -> Dict[str, Any]:
    """
    Serialize a WorkflowStep model to a dictionary for JSON response.
    
    Args:
        step: The WorkflowStep model instance
        
    Returns:
        Dictionary representation of the step
    """
    return {
        "step_id": str(step.step_id),
        "workflow_id": str(step.workflow_id),
        "name": step.name,
        "description": step.description,
        "step_index": step.step_index,
        "step_type": step.step_type,
        "step_state": step.step_state,
        "step_spec": step.step_spec,
        "input_bindings": step.input_bindings,
        "output_spec": step.output_spec,
        "depends_on": [str(d) for d in step.depends_on] if step.depends_on else [],
        "created_at": step.created_at.isoformat() if step.created_at else None,
        "updated_at": step.updated_at.isoformat() if step.updated_at else None,
    }


def _normalize_file_information(
    file_information: Optional[Dict[str, Any]]
) -> Dict[str, Dict[str, Any]]:
    """Normalize file information into a file_id -> info mapping."""
    if not file_information:
        return {}

    if isinstance(file_information, dict) and isinstance(file_information.get("files"), list):
        normalized: Dict[str, Dict[str, Any]] = {}
        for file_entry in file_information["files"]:
            if not isinstance(file_entry, dict):
                continue
            file_id = file_entry.get("file_id") or file_entry.get("id")
            if not file_id:
                continue
            normalized[file_id] = {
                "filename": file_entry.get("filename")
                or file_entry.get("original_filename")
                or "",
                "status": file_entry.get("status", ""),
                "columns": file_entry.get("columns"),
            }
        return normalized

    if isinstance(file_information, dict):
        return {
            fid: info
            for fid, info in file_information.items()
            if isinstance(info, dict)
        }

    return {}


def _normalize_input_bindings(input_bindings: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize binding values that the LLM may pass in shorthand form.

    Handles:
    - Plain string (file_id) → {"type": "file", "id": "<string>"}
    - List of strings (file_ids) → {"type": "file", "ids": [<strings>]}
    - Dict → passed through unchanged
    """
    normalized = {}
    for step_id, step_bindings in input_bindings.items():
        if not isinstance(step_bindings, dict):
            continue
        norm_step = {}
        for label, binding in step_bindings.items():
            if isinstance(binding, str):
                norm_step[label] = {"type": "file", "id": binding}
            elif isinstance(binding, list):
                norm_step[label] = {"type": "file", "ids": binding}
            else:
                norm_step[label] = binding
        normalized[step_id] = norm_step
    return normalized


def _build_execution_plan(
    serialized_steps: List[Dict[str, Any]],
    input_mappings: Dict[str, Any],
    file_information: Dict[str, Any],
) -> tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Build a rerun execution plan from input mappings.

    Returns (plan_data, error_message).
    """
    entry_inputs = extract_entry_inputs_from_steps(serialized_steps, file_information)

    missing_mappings = [ei.binding_key for ei in entry_inputs if ei.binding_key not in input_mappings]
    if missing_mappings:
        return None, (
            f"Missing input mappings for: {missing_mappings}. "
            f"Provide a mapping for every entry input."
        )

    invalid_file_ids: List[str] = []
    for _binding_key, new_file_ref in input_mappings.items():
        if isinstance(new_file_ref, list):
            for fid in new_file_ref:
                if fid not in file_information:
                    invalid_file_ids.append(fid)
        else:
            if new_file_ref not in file_information:
                invalid_file_ids.append(new_file_ref)

    if invalid_file_ids:
        return None, (
            f"File IDs not found in current session: {invalid_file_ids}. "
            f"Ensure all mapped files are uploaded."
        )

    single_id_replacements: Dict[str, str] = {}
    multi_ids_replacements: Dict[frozenset, List[str]] = {}

    for ei in entry_inputs:
        new_ref = input_mappings[ei.binding_key]
        if ei.input_type == "single_file":
            old_id = ei.original_file_ids[0]
            single_id_replacements[old_id] = new_ref if isinstance(new_ref, str) else new_ref[0]
        else:
            old_ids_key = frozenset(ei.original_file_ids)
            new_ids = new_ref if isinstance(new_ref, list) else [new_ref]
            multi_ids_replacements[old_ids_key] = new_ids

    steps_plan: List[Dict[str, Any]] = []
    mappings_applied: Dict[str, Dict[str, Any]] = {}

    for step_data in serialized_steps:
        original_bindings = step_data.get("input_bindings") or {}
        new_bindings = {}

        for bkey, bval in original_bindings.items():
            if not isinstance(bval, dict):
                new_bindings[bkey] = bval
                continue

            btype = bval.get("type", "")

            if btype == "file" and "id" in bval:
                old_id = bval["id"]
                if old_id in single_id_replacements:
                    new_id = single_id_replacements[old_id]
                    new_bindings[bkey] = {"type": "file", "id": new_id}

                    old_info = file_information.get(old_id, {})
                    new_info = file_information.get(new_id, {})
                    mappings_applied[bkey] = {
                        "old_file_id": old_id,
                        "new_file_id": new_id,
                        "old_filename": old_info.get("filename", "") if isinstance(old_info, dict) else "",
                        "new_filename": new_info.get("filename", "") if isinstance(new_info, dict) else "",
                    }
                else:
                    new_bindings[bkey] = bval

            elif btype == "file" and "ids" in bval:
                old_ids = bval["ids"]
                old_key = frozenset(old_ids)
                if old_key in multi_ids_replacements:
                    new_ids = multi_ids_replacements[old_key]
                    new_bindings[bkey] = {"type": "file", "ids": new_ids}

                    mappings_applied[bkey] = {
                        "old_file_ids": list(old_ids),
                        "new_file_ids": new_ids,
                        "old_filenames": [
                            (
                                file_information.get(fid, {}).get("filename", "")
                                if isinstance(file_information.get(fid, {}), dict)
                                else ""
                            )
                            for fid in old_ids
                        ],
                        "new_filenames": [
                            (
                                file_information.get(fid, {}).get("filename", "")
                                if isinstance(file_information.get(fid, {}), dict)
                                else ""
                            )
                            for fid in new_ids
                        ],
                    }
                else:
                    new_bindings[bkey] = bval

            else:
                new_bindings[bkey] = bval

        steps_plan.append({
            "step_id": step_data.get("step_id"),
            "step_name": step_data.get("name"),
            "step_type": step_data.get("step_type"),
            "step_index": step_data.get("step_index"),
            "original_input_bindings": original_bindings,
            "new_input_bindings": new_bindings,
        })

    input_bindings = {
        step["step_id"]: step["new_input_bindings"]
        for step in steps_plan
        if step.get("step_id")
    }

    return {
        "steps": steps_plan,
        "input_bindings": input_bindings,
        "input_mappings_applied": mappings_applied,
    }, None


# ============================================================================
# Action Handlers
# ============================================================================


async def _handle_create_workflow(
    user_id: str,
    project_id: Optional[str],
    payload: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Handle create_workflow action.
    
    Creates a new workflow in DRAFT status.
    
    Args:
        user_id: The user ID from tool context
        project_id: The project ID from tool context
        payload: Optional payload with name, description, project_id
        
    Returns:
        Success response with workflow data or error response
    """
    payload = payload or {}
    name = payload.get("name", "Untitled Workflow")
    description = payload.get("description")
    # Allow payload to override project_id from context
    workflow_project_id = payload.get("project_id", project_id)
    
    registry = _get_registry()
    
    async with get_db() as db:
        manager, workflow_id = await registry.get_workflow_manager(
            user_id=user_id,
            workflow_id=None,
            new_workflow=True,
            name=name,
            description=description,
            project_id=workflow_project_id,
            db=db,
        )
        
        if not manager or not workflow_id:
            return {
                "success": False,
                "action": "create_workflow",
                "error": "Failed to create workflow",
            }
        
        workflow_data = serialize_workflow(manager.workflow)
        
        logger.info(
            f"[Workflow Manager Tool] Created workflow {workflow_id} "
            f"for user {user_id}"
        )
        
        return {
            "success": True,
            "action": "create_workflow",
            "workflow_id": workflow_id,
            "data": workflow_data,
            "message": f"Workflow '{name}' created successfully in DRAFT status",
        }


async def _handle_add_step(
    user_id: str,
    workflow_id: str,
    payload: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Handle add_step action.
    
    Adds a new step to the workflow. Steps are created in DRAFT state by default.
    
    Args:
        user_id: The user ID from tool context
        workflow_id: The workflow ID to add step to
        payload: Step specification (name, step_type, step_spec, etc.)
        
    format of writing step_spec and input_bindings: 
        - name (str, required): Step name
            - step_type (str, required): Must be one of: "config", "python", or "sql"
            - step_spec (dict, required): Step configuration - format depends on step_type:
              
              For step_type="config" (header, schema, derived column operations):
                {"config_id": "<UUID>"}
                Use header_config_id, schema_config_id, or transformation_config_id from agent response
              
              For step_type="python" (beta_recon and code-based operations):
                {"code_location": "<S3 path>"}
                Use code_location from beta_recon_agent_tool response
              
              For step_type="sql" (SQL queries/analysis):
                {"config_id": "<UUID>"}
                
            - input_bindings (dict, optional): Dictionary with named input bindings. Use these keys: header_file1, header_file2 (header steps), schema_file1, schema_file2 (schema steps), recon_files (recon; use type "workflow_step" with "ids"). Format:
              {
                "<workflow_step_name_file1>": {
                  "type": "file/workflow_step",
                  "id": "<UUID>"           # For single file
                }
                # OR
                "<workflow_step_name_file1>": {
                  "type": "file",
                  "ids": ["<UUID>", ...]   # For multiple files (e.g., recon)
                }
              }
              When to use which type:
              - type="file" with "id": First step in workflow (e.g., header detection) or steps needing one raw file
              - type="workflow_step": Steps depending on previous step output (e.g., schema depends on header, derived column depends on schema etc)
              - type="file" with "ids": Steps needing multiple files (e.g., beta_recon with 2 files)
              
    Returns:
        Success response with step data or error response
    """
    if not workflow_id:
        return {
            "success": False,
            "action": "add_step",
            "error": "workflow_id is required for add_step action",
        }
    
    payload = payload or {}
    name = payload.get("name")
    step_type = payload.get("step_type")
    
    if not name:
        return {
            "success": False,
            "action": "add_step",
            "workflow_id": workflow_id,
            "error": "Step name is required in payload",
        }
    
    if not step_type:
        return {
            "success": False,
            "action": "add_step",
            "workflow_id": workflow_id,
            "error": "Step type is required in payload (config, sql, or python)",
        }
    
    registry = _get_registry()
    
    async with get_db() as db:
        manager, _ = await registry.get_workflow_manager(
            user_id=user_id,
            workflow_id=workflow_id,
            db=db,
        )
        
        if not manager:
            return {
                "success": False,
                "action": "add_step",
                "workflow_id": workflow_id,
                "error": f"Workflow {workflow_id} not found or not owned by user",
            }
        
        # Extract step configuration from payload
        active = payload.get("active", False)
        step_spec = payload.get("step_spec", {})
        description = payload.get("description")
        input_bindings = payload.get("input_bindings")
        depends_on = payload.get("depends_on")
        output_spec = payload.get("output_spec")
        
        # Validate step_spec against schema before storing
        if step_spec is not None:
            try:
                validate_step_spec(step_type, step_spec)
            except ValueError as e:
                return {
                    "success": False,
                    "action": "add_step",
                    "workflow_id": workflow_id,
                    "error": f"Invalid step_spec for step_type '{step_type}': {str(e)}",
                }
            except Exception as e:
                return {
                    "success": False,
                    "action": "add_step",
                    "workflow_id": workflow_id,
                    "error": f"step_spec validation failed: {str(e)}",
                }
        
        # Validate input_bindings against schema before storing
        if input_bindings is not None:
            try:
                validate_input_bindings(input_bindings)
            except ValueError as e:
                return {
                    "success": False,
                    "action": "add_step",
                    "workflow_id": workflow_id,
                    "error": f"Invalid input_bindings: {str(e)}",
                }
            except Exception as e:
                return {
                    "success": False,
                    "action": "add_step",
                    "workflow_id": workflow_id,
                    "error": f"input_bindings validation failed: {str(e)}",
                }
        
        step = await manager.add_step(
            workflow_id=workflow_id,
            step_spec=step_spec,
            active=active,
            name=name,
            step_type=step_type,
            description=description,
            input_bindings=input_bindings,
            depends_on=depends_on,
            output_spec=output_spec,
            db=db,
        )
        
        step_data = serialize_step(step)
        state_msg = "ACTIVE" if active else "DRAFT"
        
        logger.info(
            f"[Workflow Manager Tool] Added step '{name}' to workflow {workflow_id} "
            f"in {state_msg} state"
        )
        
        return {
            "success": True,
            "action": "add_step",
            "workflow_id": workflow_id,
            "step_id": str(step.step_id),
            "data": step_data,
            "message": f"Step '{name}' added successfully in {state_msg} state",
        }


async def _handle_update_step(
    user_id: str,
    workflow_id: str,
    step_id: str,
    payload: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Handle update_step action.
    
    Updates an existing step's specification.
    
    Args:
        user_id: The user ID from tool context
        workflow_id: The workflow ID
        step_id: The step ID to update
        payload: Fields to update (name, step_spec, input_bindings, etc.)
        
    Returns:
        Success response with updated step data or error response
    """
    if not workflow_id:
        return {
            "success": False,
            "action": "update_step",
            "error": "workflow_id is required for update_step action",
        }
    
    if not step_id:
        return {
            "success": False,
            "action": "update_step",
            "workflow_id": workflow_id,
            "error": "step_id is required for update_step action",
        }
    
    payload = payload or {}
    if not payload:
        return {
            "success": False,
            "action": "update_step",
            "workflow_id": workflow_id,
            "step_id": step_id,
            "error": "No updates provided in payload",
        }
    
    registry = _get_registry()
    
    async with get_db() as db:
        manager, _ = await registry.get_workflow_manager(
            user_id=user_id,
            workflow_id=workflow_id,
            db=db,
        )
        
        if not manager:
            return {
                "success": False,
                "action": "update_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "error": f"Workflow {workflow_id} not found or not owned by user",
            }
        
        # Extract update fields
        updates = {}
        for key in ["name", "description", "step_spec", "input_bindings", 
                    "output_spec", "depends_on", "step_type"]:
            if key in payload:
                updates[key] = payload[key]
        
        # Validate step_spec if it's being updated
        if "step_spec" in updates and updates["step_spec"]:
            # Get step_type from updates or fetch from existing step
            step_type_for_validation = updates.get("step_type")
            if not step_type_for_validation:
                # Fetch existing step to get its step_type
                existing_steps = await manager.get_steps(db=db)
                existing_step = next(
                    (s for s in existing_steps if str(s.step_id) == step_id), None
                )
                if existing_step:
                    step_type_for_validation = existing_step.step_type
            
            if step_type_for_validation:
                try:
                    validate_step_spec(step_type_for_validation, updates["step_spec"])
                except ValueError as e:
                    return {
                        "success": False,
                        "action": "update_step",
                        "workflow_id": workflow_id,
                        "step_id": step_id,
                        "error": f"Invalid step_spec for step_type '{step_type_for_validation}': {str(e)}",
                    }
                except Exception as e:
                    return {
                        "success": False,
                        "action": "update_step",
                        "workflow_id": workflow_id,
                        "step_id": step_id,
                        "error": f"step_spec validation failed: {str(e)}",
                    }
        
        # Validate input_bindings if it's being updated
        if "input_bindings" in updates and updates["input_bindings"]:
            try:
                validate_input_bindings(updates["input_bindings"])
            except ValueError as e:
                return {
                    "success": False,
                    "action": "update_step",
                    "workflow_id": workflow_id,
                    "step_id": step_id,
                    "error": f"Invalid input_bindings: {str(e)}",
                }
            except Exception as e:
                return {
                    "success": False,
                    "action": "update_step",
                    "workflow_id": workflow_id,
                    "step_id": step_id,
                    "error": f"input_bindings validation failed: {str(e)}",
                }
        
        active = payload.get("active", False)
        
        step = await manager.update_step(
            workflow_id=workflow_id,
            step_id=step_id,
            updates=updates,
            active=active,
            db=db,
        )
        
        if not step:
            return {
                "success": False,
                "action": "update_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "error": f"Step {step_id} not found in workflow {workflow_id}",
            }
        
        step_data = serialize_step(step)
        
        logger.info(
            f"[Workflow Manager Tool] Updated step {step_id} in workflow {workflow_id}"
        )
        
        return {
            "success": True,
            "action": "update_step",
            "workflow_id": workflow_id,
            "step_id": step_id,
            "data": step_data,
            "message": f"Step '{step.name}' updated successfully",
        }


async def _handle_activate_step(
    user_id: str,
    workflow_id: str,
    step_id: str,
) -> Dict[str, Any]:
    """
    Handle activate_step action.
    
    Transitions a step from DRAFT to ACTIVE state.
    
    Args:
        user_id: The user ID from tool context
        workflow_id: The workflow ID
        step_id: The step ID to activate
        
    Returns:
        Success response with activated step data or error response
    """
    if not workflow_id:
        return {
            "success": False,
            "action": "activate_step",
            "error": "workflow_id is required for activate_step action",
        }
    
    if not step_id:
        return {
            "success": False,
            "action": "activate_step",
            "workflow_id": workflow_id,
            "error": "step_id is required for activate_step action",
        }
    
    registry = _get_registry()
    
    async with get_db() as db:
        manager, _ = await registry.get_workflow_manager(
            user_id=user_id,
            workflow_id=workflow_id,
            db=db,
        )
        
        if not manager:
            return {
                "success": False,
                "action": "activate_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "error": f"Workflow {workflow_id} not found or not owned by user",
            }
        
        try:
            step = await manager.activate_step(
                workflow_id=workflow_id,
                step_id=step_id,
                db=db,
            )
            
            if not step:
                return {
                    "success": False,
                    "action": "activate_step",
                    "workflow_id": workflow_id,
                    "step_id": step_id,
                    "error": f"Step {step_id} not found in workflow {workflow_id}",
                }
            
            step_data = serialize_step(step)
            
            logger.info(
                f"[Workflow Manager Tool] Activated step {step_id} in workflow {workflow_id}"
            )
            
            return {
                "success": True,
                "action": "activate_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "data": step_data,
                "message": f"Step '{step.name}' activated successfully (DRAFT -> ACTIVE)",
            }
            
        except ValueError as e:
            # Step is not in DRAFT state
            return {
                "success": False,
                "action": "activate_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "error": str(e),
            }


async def _handle_run_step(
    user_id: str,
    workflow_id: str,
    step_id: str,
) -> Dict[str, Any]:
    """
    Handle run_step action.
    
    Executes a single step. Currently returns a pending message as the
    Workflow Engine is not yet implemented.
    
    Args:
        user_id: The user ID from tool context
        workflow_id: The workflow ID
        step_id: The step ID to execute
        
    Returns:
        Response indicating execution status or pending engine
    """
    if not workflow_id:
        return {
            "success": False,
            "action": "run_step",
            "error": "workflow_id is required for run_step action",
        }
    
    if not step_id:
        return {
            "success": False,
            "action": "run_step",
            "workflow_id": workflow_id,
            "error": "step_id is required for run_step action",
        }
    
    registry = _get_registry()
    
    async with get_db() as db:
        manager, _ = await registry.get_workflow_manager(
            user_id=user_id,
            workflow_id=workflow_id,
            db=db,
        )
        
        if not manager:
            return {
                "success": False,
                "action": "run_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "error": f"Workflow {workflow_id} not found or not owned by user",
            }
        
        # Verify step exists and check its state
        steps = await manager.get_steps(db=db)
        step = next((s for s in steps if str(s.step_id) == step_id), None)
        
        if not step:
            return {
                "success": False,
                "action": "run_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "error": f"Step {step_id} not found in workflow {workflow_id}",
            }
        
        # Check if step is active
        if step.step_state != StepState.ACTIVE.value:
            return {
                "success": False,
                "action": "run_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "error": f"Step must be ACTIVE to execute. Current state: {step.step_state}. "
                        f"Use activate_step first.",
            }
        
        # Check dependencies
        if step.depends_on:
            depends_on_ids = [str(d) for d in step.depends_on]
            for dep_id in depends_on_ids:
                dep_step = next((s for s in steps if str(s.step_id) == dep_id), None)
                if dep_step and dep_step.step_state != StepState.ACTIVE.value:
                    return {
                        "success": False,
                        "action": "run_step",
                        "workflow_id": workflow_id,
                        "step_id": step_id,
                        "error": f"Dependency step {dep_id} must be ACTIVE or already executed. "
                                f"Current state: {dep_step.step_state}",
                    }
        
        # Reject run_step for steps with upstream workflow_step dependencies
        # These steps need resolved outputs from prior steps and must use run_workflow instead
        if step.input_bindings:
            for label, binding in step.input_bindings.items():
                if isinstance(binding, dict) and binding.get("type") == "workflow_step":
                    return {
                        "success": False,
                        "action": "run_step",
                        "workflow_id": workflow_id,
                        "step_id": step_id,
                        "error": (
                            f"Step '{step.name}' has upstream dependency (input '{label}' "
                            f"references another workflow step). "
                            f"run_step only works for entry steps with file inputs. "
                            f"Use run_workflow to execute the full workflow instead."
                        ),
                    }

        step_data = serialize_step(step)

        logger.info(
            f"[Workflow Manager Tool] run_step called for step {step_id} - executing via manager"
        )

        # Execute step via manager
        try:
            result = await manager.run_step(
                workflow_id=workflow_id,
                step_id=step_id,
                input_bindings=None,  # Use default bindings from step definition
                db=db
            )

            return {
                "success": True,
                "action": "run_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "data": {
                    "step": step_data,
                    "output_path": result.output_path,
                },
                "message": result.message
            }

        except ValueError as e:
            return {
                "success": False,
                "action": "run_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "error": str(e),
                "message": f"Validation failed: {str(e)}"
            }
        except RuntimeError as e:
            return {
                "success": False,
                "action": "run_step",
                "workflow_id": workflow_id,
                "step_id": step_id,
                "error": str(e),
                "message": f"Execution failed: {str(e)}"
            }


async def _handle_run_workflow(
    user_id: str,
    workflow_id: str,
    payload: Optional[Dict[str, Any]] = None,
    file_information: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Handle run_workflow action.

    Executes the full workflow using the Workflow Engine.

    Args:
        user_id: The user ID from tool context
        workflow_id: The workflow ID to execute
        payload: Optional payload containing input_bindings, execution_plan, or input_mappings
        file_information: Optional file metadata for validating input mappings

    Returns:
        Response indicating execution status
    """
    if not workflow_id:
        return {
            "success": False,
            "action": "run_workflow",
            "error": "workflow_id is required for run_workflow action",
        }

    payload = payload or {}
    input_bindings_raw = payload.get("input_bindings")
    execution_plan = payload.get("execution_plan")
    input_mappings = payload.get("input_mappings")
    file_information = _normalize_file_information(file_information)

    # Normalize input_bindings early so malformed entries are stripped
    # BEFORE precedence checks. This prevents a malformed input_bindings
    # from blocking input_mappings from being used.
    if input_bindings_raw:
        input_bindings = _normalize_input_bindings(input_bindings_raw)
        if not input_bindings and input_bindings_raw:
            logger.warning(
                f"[run_workflow] input_bindings was provided but normalized to empty. "
                f"Raw keys: {list(input_bindings_raw.keys()) if isinstance(input_bindings_raw, dict) else type(input_bindings_raw).__name__}. "
                f"Falling through to input_mappings/execution_plan."
            )
    else:
        input_bindings = None

    registry = _get_registry()

    async with get_db() as db:
        manager, _ = await registry.get_workflow_manager(
            user_id=user_id,
            workflow_id=workflow_id,
            db=db,
        )

        if not manager:
            return {
                "success": False,
                "action": "run_workflow",
                "workflow_id": workflow_id,
                "error": f"Workflow {workflow_id} not found or not owned by user",
            }

        workflow = manager.workflow
        workflow_data = serialize_workflow(workflow)

        # Get all steps
        steps = await manager.get_steps(db=db)
        active_steps = [s for s in steps if s.step_state == StepState.ACTIVE.value]
        draft_steps = [s for s in steps if s.step_state == StepState.DRAFT.value]

        # Validate workflow has active steps
        if not active_steps:
            return {
                "success": False,
                "action": "run_workflow",
                "workflow_id": workflow_id,
                "data": workflow_data,
                "error": f"Workflow has no ACTIVE steps. Found {len(draft_steps)} DRAFT steps. "
                        f"Use activate_step to activate steps before execution.",
            }

        # Warn about draft steps
        warning = None
        if draft_steps:
            draft_names = [s.name for s in draft_steps]
            warning = f"Workflow has {len(draft_steps)} DRAFT steps that will be skipped: {draft_names}"

        # Derive input_bindings from sources in priority order:
        # 1. input_bindings (direct, already normalized)
        # 2. execution_plan (from prepare_rerun)
        # 3. input_mappings (binding_key -> new_file_id, builds plan)
        # 4. Stored step bindings (first-run fallback)

        if not input_bindings and execution_plan:
            plan_steps = (
                execution_plan.get("steps_to_execute")
                or execution_plan.get("steps")
                or []
            )
            if isinstance(plan_steps, list):
                input_bindings = {
                    step.get("step_id"): step.get("new_input_bindings")
                    for step in plan_steps
                    if step.get("step_id") and step.get("new_input_bindings") is not None
                }

        if not input_bindings and input_mappings:
            serialized_steps = [serialize_step(s) for s in active_steps]
            logger.info(
                f"[run_workflow] Building execution plan from input_mappings: "
                f"{list(input_mappings.keys())} -> {list(input_mappings.values())}"
            )
            plan_data, error = _build_execution_plan(
                serialized_steps, input_mappings, file_information
            )
            if error:
                return {
                    "success": False,
                    "action": "run_workflow",
                    "workflow_id": workflow_id,
                    "error": error,
                    "message": f"Validation failed: {error}",
                }
            input_bindings = plan_data["input_bindings"]
            logger.info(
                f"[run_workflow] Execution plan built. "
                f"Replacements applied: {plan_data.get('input_mappings_applied', {})}"
            )

        # Fallback: derive input_bindings from stored step bindings (first-run path)
        if not input_bindings:
            input_bindings = {}
            for step in active_steps:
                step_id = str(step.step_id)
                if step.input_bindings:
                    input_bindings[step_id] = step.input_bindings
            if not input_bindings:
                return {
                    "success": False,
                    "action": "run_workflow",
                    "workflow_id": workflow_id,
                    "error": (
                        "No input_bindings provided and active steps have no stored bindings. "
                        "Provide input_bindings, execution_plan, or input_mappings."
                    ),
                    "message": (
                        "Validation failed: no input bindings available. "
                        "Provide input_bindings, execution_plan, or input_mappings."
                    ),
                }

        # Early validation: config steps cannot have multi-file inputs
        for step in active_steps:
            if step.step_type == "config":
                step_id = str(step.step_id)
                step_bindings = input_bindings.get(step_id, {})
                for label, binding in step_bindings.items():
                    if isinstance(binding, dict) and "ids" in binding:
                        return {
                            "success": False,
                            "action": "run_workflow",
                            "workflow_id": workflow_id,
                            "error": (
                                f"Config step '{step.name}' has multi-file input '{label}'. "
                                f"Config steps only support single-file inputs. "
                                f"Use a SQL step to union/join multiple files first."
                            ),
                        }

        # Log the actual file IDs being sent to the manager for traceability
        _binding_summary = {}
        for _sid, _sbinds in input_bindings.items():
            if isinstance(_sbinds, dict):
                for _lbl, _bv in _sbinds.items():
                    if isinstance(_bv, dict):
                        _fid = _bv.get("id") or _bv.get("ids")
                        _binding_summary[f"{_sid[:8]}:{_lbl}"] = _fid
        logger.info(
            f"[run_workflow] Sending to manager: workflow={workflow_id}, "
            f"steps={len(input_bindings)}, file_ids={_binding_summary}"
        )

        # Execute workflow via manager
        # Note: manager.run_workflow also fetches active_steps internally for engine prep.
        # This duplication is accepted to keep tool-level validation separate from manager logic.
        try:
            result = await manager.run_workflow(
                workflow_id=workflow_id,
                input_bindings=input_bindings,
                db=db
            )

            return {
                "success": True,
                "action": "run_workflow",
                "workflow_id": workflow_id,
                "data": {
                    "workflow": workflow_data,
                    "execution_state": result.execution_state,
                    "output_count": len(result.execution_state) if result.execution_state else 0,
                },
                "warning": warning,
                "message": result.message
            }

        except ValueError as e:
            return {
                "success": False,
                "action": "run_workflow",
                "workflow_id": workflow_id,
                "error": str(e),
                "message": f"Validation failed: {str(e)}"
            }
        except RuntimeError as e:
            return {
                "success": False,
                "action": "run_workflow",
                "workflow_id": workflow_id,
                "error": str(e),
                "message": f"Execution failed: {str(e)}"
            }


async def _handle_update_workflow(
    user_id: str,
    workflow_id: str,
    payload: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Handle update_workflow action.

    Updates workflow metadata (name, description, status).

    Args:
        user_id: The user ID from tool context
        workflow_id: The workflow ID to update
        payload: Dict with fields to update: name, description, status

    Returns:
        Response with updated workflow data or error
    """
    if not workflow_id:
        return {
            "success": False,
            "action": "update_workflow",
            "error": "workflow_id is required for update_workflow action",
        }

    payload = payload or {}

    # Validate status if provided
    valid_statuses = {"draft", "active", "archived"}
    if "status" in payload and payload["status"] not in valid_statuses:
        return {
            "success": False,
            "action": "update_workflow",
            "workflow_id": workflow_id,
            "error": f"Invalid status '{payload['status']}'. Must be one of: {sorted(valid_statuses)}",
        }

    updates = {k: v for k, v in payload.items() if k in {"name", "description", "status"}}
    if not updates:
        return {
            "success": False,
            "action": "update_workflow",
            "workflow_id": workflow_id,
            "error": "No valid fields to update. Accepted fields: name, description, status",
        }

    registry = _get_registry()

    async with get_db() as db:
        manager, _ = await registry.get_workflow_manager(
            user_id=user_id,
            workflow_id=workflow_id,
            db=db,
        )

        if not manager:
            return {
                "success": False,
                "action": "update_workflow",
                "workflow_id": workflow_id,
                "error": f"Workflow {workflow_id} not found or not owned by user",
            }

        try:
            updated_workflow = await manager.update_workflow(
                workflow_id=workflow_id,
                updates=updates,
                db=db,
            )

            return {
                "success": True,
                "action": "update_workflow",
                "workflow_id": workflow_id,
                "data": {"workflow": serialize_workflow(updated_workflow)},
                "message": f"Workflow updated successfully. Changed: {list(updates.keys())}",
            }

        except ValueError as e:
            return {
                "success": False,
                "action": "update_workflow",
                "workflow_id": workflow_id,
                "error": str(e),
                "message": f"Validation failed: {str(e)}",
            }


async def _handle_list_workflows(
    user_id: str,
    project_id: Optional[str],
) -> Dict[str, Any]:
    """
    Handle list_workflows action.

    Retrieves all workflows scoped to owner_user_id and project_id.

    Args:
        user_id: The user ID from tool context (owner)
        project_id: The project ID from tool context (optional; if provided, scopes to project)

    Returns:
        Success response with list of workflow summaries or error response
    """
    registry = _get_registry()

    async with get_db() as db:
        workflows = await registry.list_workflows(
            owner_user_id=user_id,
            project_id=project_id,
            db=db,
        )

    workflows_data = [serialize_workflow(w) for w in workflows]

    logger.info(
        f"[Workflow Manager Tool] Listed {len(workflows_data)} workflows "
        f"for user {user_id}, project_id={project_id}"
    )

    return {
        "success": True,
        "action": "list_workflows",
        "data": {
            "workflows": workflows_data,
            "count": len(workflows_data),
        },
        "message": f"Found {len(workflows_data)} workflow(s) for this user/project",
    }


async def _handle_get_workflow(
    user_id: str,
    workflow_id: str,
) -> Dict[str, Any]:
    """
    Handle get_workflow action.

    Returns the workflow with all its steps.

    Args:
        user_id: The user ID from tool context
        workflow_id: The workflow ID to retrieve

    Returns:
        Success response with workflow and steps data or error response
    """
    if not workflow_id:
        return {
            "success": False,
            "action": "get_workflow",
            "error": "workflow_id is required for get_workflow action",
        }
    
    registry = _get_registry()
    
    async with get_db() as db:
        manager, _ = await registry.get_workflow_manager(
            user_id=user_id,
            workflow_id=workflow_id,
            db=db,
        )
        
        if not manager:
            return {
                "success": False,
                "action": "get_workflow",
                "workflow_id": workflow_id,
                "error": f"Workflow {workflow_id} not found or not owned by user",
            }
        
        workflow = manager.workflow
        workflow_data = serialize_workflow(workflow)
        
        # Get all steps
        steps = await manager.get_steps(db=db)
        steps_data = [serialize_step(s) for s in steps]
        
        # Count by state
        state_counts = {
            "draft": sum(1 for s in steps if s.step_state == StepState.DRAFT.value),
            "active": sum(1 for s in steps if s.step_state == StepState.ACTIVE.value),
            "archived": sum(1 for s in steps if s.step_state == StepState.ARCHIVED.value),
        }
        
        logger.info(
            f"[Workflow Manager Tool] Retrieved workflow {workflow_id} "
            f"with {len(steps)} steps"
        )
        
        return {
            "success": True,
            "action": "get_workflow",
            "workflow_id": workflow_id,
            "data": {
                "workflow": workflow_data,
                "steps": steps_data,
                "step_count": len(steps),
                "step_state_counts": state_counts,
            },
            "message": f"Workflow '{workflow.name}' retrieved with {len(steps)} steps",
        }


# ============================================================================
# Re-Run Action Handlers
# ============================================================================


async def _handle_get_workflow_entry_inputs(
    user_id: str,
    workflow_id: str,
    file_information: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Handle get_workflow_entry_inputs action.

    Discovers entry inputs (user-provided files) required by a workflow by
    scanning ACTIVE steps for type: "file" input bindings.

    Also runs the auto-mapping algorithm if file_information contains
    available files to suggest which current files map to which entry inputs.

    Args:
        user_id: The user ID from tool context
        workflow_id: The workflow ID to inspect
        file_information: Dict of file_id -> {filename, status, ...} from session

    Returns:
        Success response with entry inputs and optional mapping suggestions
    """
    if not workflow_id:
        return {
            "success": False,
            "action": "get_workflow_entry_inputs",
            "error": "workflow_id is required for get_workflow_entry_inputs action",
        }

    registry = _get_registry()
    file_information = _normalize_file_information(file_information)

    async with get_db() as db:
        manager, _ = await registry.get_workflow_manager(
            user_id=user_id,
            workflow_id=workflow_id,
            db=db,
        )

        if not manager:
            return {
                "success": False,
                "action": "get_workflow_entry_inputs",
                "workflow_id": workflow_id,
                "error": f"Workflow {workflow_id} not found or not owned by user",
            }

        workflow = manager.workflow
        steps = await manager.get_steps(db=db)

    # Filter to ACTIVE steps only
    active_steps = [s for s in steps if s.step_state == StepState.ACTIVE.value]

    if not active_steps:
        return {
            "success": False,
            "action": "get_workflow_entry_inputs",
            "workflow_id": workflow_id,
            "error": "Workflow has no ACTIVE steps. Activate steps before discovering entry inputs.",
        }

    # Serialize steps for the utility function
    serialized_steps = [serialize_step(s) for s in active_steps]

    # Extract entry inputs
    entry_inputs = extract_entry_inputs_from_steps(serialized_steps, file_information)

    # Enrich entry inputs with expected columns from step config
    # This helps the LLM match files by column structure, not just filename
    step_by_id = {s.get("step_id"): s for s in serialized_steps}
    for ei in entry_inputs:
        if ei.used_by_steps:
            # Get the first step that uses this entry input
            step_id = ei.used_by_steps[0].get("step_id")
            step = step_by_id.get(step_id, {})
            step_spec = step.get("step_spec", {})
            config_data = step_spec.get("config_data", {})

            # Extract expected columns from file_read_configuration
            file_read_config = config_data.get("file_read_configuration", config_data)
            expected_cols = []
            for table in file_read_config.get("table_data", []):
                for h in table.get("header", []):
                    col_name = h.get("name") if isinstance(h, dict) else h
                    if col_name:
                        expected_cols.append(col_name)

            if expected_cols:
                ei.expected_columns = expected_cols

    # Build response data
    entry_inputs_data = [
        {
            "binding_key": ei.binding_key,
            "input_type": ei.input_type,
            "original_file_ids": ei.original_file_ids,
            "original_filenames": ei.original_filenames,
            "expected_columns": ei.expected_columns,
            "used_by_steps": ei.used_by_steps,
        }
        for ei in entry_inputs
    ]

    response_data: Dict[str, Any] = {
        "entry_inputs": entry_inputs_data,
        "entry_input_count": len(entry_inputs),
        "workflow_name": workflow.name,
        "workflow_status": workflow.status,
    }

    # Auto-mapping suggestions if available files exist
    if file_information and entry_inputs:
        available_files = [
            AvailableFile(
                file_id=fid,
                filename=info.get("filename", ""),
                status=info.get("status", ""),
                columns=info.get("columns"),
            )
            for fid, info in file_information.items()
            if isinstance(info, dict)
        ]

        # Add available files to response for LLM to decide mapping
        response_data["available_files"] = [
            {
                "file_id": af.file_id,
                "filename": af.filename,
                "status": af.status,
                "columns": af.columns,
            }
            for af in available_files
        ]

    logger.info(
        f"[Workflow Manager Tool] get_workflow_entry_inputs for workflow {workflow_id} - "
        f"found {len(entry_inputs)} entry inputs"
    )

    return {
        "success": True,
        "action": "get_workflow_entry_inputs",
        "workflow_id": workflow_id,
        "data": response_data,
        "message": f"Found {len(entry_inputs)} entry input(s) for workflow '{workflow.name}'",
    }


async def _handle_prepare_rerun(
    user_id: str,
    workflow_id: str,
    payload: Optional[Dict[str, Any]] = None,
    file_information: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Handle prepare_rerun action.

    Validates a workflow for re-execution and constructs new input bindings
    by replacing original file IDs with user-provided new file IDs.

    Args:
        user_id: The user ID from tool context
        workflow_id: The workflow ID to prepare for re-run
        payload: Must contain "input_mappings" dict:
            {binding_key: new_file_id_or_list}
        file_information: Dict of file_id -> {filename, status, ...} from session

    Returns:
        Success response with execution plan or error
    """
    if not workflow_id:
        return {
            "success": False,
            "action": "prepare_rerun",
            "error": "workflow_id is required for prepare_rerun action",
        }

    payload = payload or {}
    input_mappings = payload.get("input_mappings")
    if not input_mappings or not isinstance(input_mappings, dict):
        return {
            "success": False,
            "action": "prepare_rerun",
            "workflow_id": workflow_id,
            "error": "payload must contain 'input_mappings' dict mapping binding_key to new file id(s)",
        }

    file_information = _normalize_file_information(file_information)

    registry = _get_registry()

    async with get_db() as db:
        manager, _ = await registry.get_workflow_manager(
            user_id=user_id,
            workflow_id=workflow_id,
            db=db,
        )

        if not manager:
            return {
                "success": False,
                "action": "prepare_rerun",
                "workflow_id": workflow_id,
                "error": f"Workflow {workflow_id} not found or not owned by user",
            }

        workflow = manager.workflow

        # Validate workflow is in a runnable state (active or draft with active steps)
        if workflow.status not in ("active", "draft"):
            return {
                "success": False,
                "action": "prepare_rerun",
                "workflow_id": workflow_id,
                "error": (
                    f"Workflow must be in 'active' or 'draft' status for re-execution. "
                    f"Current status: '{workflow.status}'."
                ),
            }

        steps = await manager.get_steps(db=db)

    # Check for draft steps
    draft_steps = [s for s in steps if s.step_state == StepState.DRAFT.value]
    if draft_steps:
        draft_names = [s.name for s in draft_steps]
        return {
            "success": False,
            "action": "prepare_rerun",
            "workflow_id": workflow_id,
            "error": (
                f"Workflow has {len(draft_steps)} DRAFT step(s) that must be "
                f"activated before re-execution: {draft_names}"
            ),
        }

    active_steps = [s for s in steps if s.step_state == StepState.ACTIVE.value]
    if not active_steps:
        return {
            "success": False,
            "action": "prepare_rerun",
            "workflow_id": workflow_id,
            "error": "Workflow has no ACTIVE steps.",
        }

    serialized_steps = [serialize_step(s) for s in active_steps]

    plan_data, error = _build_execution_plan(
        serialized_steps, input_mappings, file_information
    )
    if error:
        return {
            "success": False,
            "action": "prepare_rerun",
            "workflow_id": workflow_id,
            "error": error,
        }

    steps_plan = plan_data["steps"]
    input_bindings = plan_data["input_bindings"]
    mappings_applied = plan_data["input_mappings_applied"]

    logger.info(
        f"[Workflow Manager Tool] prepare_rerun for workflow {workflow_id} - "
        f"{len(steps_plan)} steps prepared"
    )

    execution_plan = {
        "workflow_id": workflow_id,
        "workflow_name": workflow.name,
        "total_steps": len(steps_plan),
        "steps_to_execute": steps_plan,
        "input_bindings": input_bindings,
    }

    return {
        "success": True,
        "action": "prepare_rerun",
        "workflow_id": workflow_id,
        "data": {
            "workflow_name": workflow.name,
            "status": "ready_for_execution",
            "steps": steps_plan,
            "execution_plan": execution_plan,
            "input_mappings_applied": mappings_applied,
        },
        "ready_for_execution": True,
        "message": (
            f"Workflow '{workflow.name}' prepared for re-execution with new files. "
            f"Workflow Engine integration pending."
        ),
    }


async def _handle_get_workflow_results(
    user_id: str,
    workflow_id: str,
) -> Dict[str, Any]:
    """
    Handle get_workflow_results action.

    Returns execution results (output paths) from the last workflow run,
    stored in each step's output_spec field.
    """
    if not workflow_id:
        return {
            "success": False,
            "action": "get_workflow_results",
            "error": "workflow_id is required for get_workflow_results action",
        }

    registry = _get_registry()
    async with get_db() as db:
        manager, _ = await registry.get_workflow_manager(
            user_id=user_id, workflow_id=workflow_id, db=db
        )
        workflow = manager.workflow

        steps = await manager.get_steps(db=db)
        steps_with_results = []
        for step in steps:
            if step.output_spec:
                steps_with_results.append({
                    "step_id": str(step.step_id),
                    "name": step.name,
                    "step_type": step.step_type,
                    "step_index": step.step_index,
                    "input_bindings": step.input_bindings,
                    "output_spec": step.output_spec,
                })

        if not steps_with_results:
            return {
                "success": False,
                "action": "get_workflow_results",
                "workflow_id": workflow_id,
                "error": (
                    "No execution results found. The workflow may not have been "
                    "executed yet. Use run_workflow to execute it first."
                ),
            }

        return {
            "success": True,
            "action": "get_workflow_results",
            "workflow_id": workflow_id,
            "data": {
                "workflow_name": workflow.name,
                "workflow_status": workflow.status,
                "steps_with_results": steps_with_results,
                "total_steps_executed": len(steps_with_results),
            },
            "message": (
                f"Retrieved results for {len(steps_with_results)} executed steps "
                f"from workflow '{workflow.name}'."
            ),
        }


# ============================================================================
# Main Tool Function
# ============================================================================


async def workflow_manager_tool(
    action: str,
    tool_context: ToolContext,
    workflow_id: Optional[str] = None,
    step_id: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Unified tool for managing workflows.

    Supports the "Draft freely -> Activate when confident -> Execute" mental model.

    Args:
        action: The action to perform. One of:
            - create_workflow: Create new workflow in DRAFT status
            - list_workflows: List all workflows scoped to owner_user_id and project_id
            - add_step: Add step to workflow (DRAFT by default)
            - update_step: Update existing step specification
            - activate_step: Transition step from DRAFT to ACTIVE
            - run_step: Execute single step (requires Workflow Engine)
            - run_workflow: Execute full workflow (requires Workflow Engine)
            - get_workflow: Get workflow with all steps
            - get_workflow_entry_inputs: Discover entry inputs (files needed) for a workflow
            - prepare_rerun: Validate and prepare workflow for re-execution with new file mappings
            - get_workflow_results: Retrieve execution results (output paths) from the last workflow run
        tool_context: Tool context containing user_id and project_id
        workflow_id: The workflow ID (required for all actions except create_workflow)
        step_id: The step ID (required for update_step, activate_step, run_step)
        payload: Action-specific payload data (see Payload Fields below)

    Payload Fields by Action:
        create_workflow:
            - name (str, required): Workflow name
            - description (str, optional): Workflow description
            - project_id (str, optional): Project ID

        update_step:
            - Any add_step fields to update

        run_workflow:
            - input_bindings (dict, optional): Step_id -> new input bindings
            - execution_plan (dict, optional): Output from prepare_rerun
            - input_mappings (dict, optional): Entry binding_key -> new file id(s)

        prepare_rerun:
            - input_mappings (dict, required): Maps binding_key to new file id(s).
              Single file: {"header_file1": "new-file-uuid"}
              Multi file: {"recon_files": ["uuid-1", "uuid-2"]}

    Returns:
        Dictionary containing:
            - success: Boolean indicating if action succeeded
            - action: The action that was performed
            - workflow_id: The workflow ID (when applicable)
            - step_id: The step ID (for step actions - use this UUID for depends_on)
            - data: Action-specific result data
            - message: Human-readable success message
            - error: Error message if action failed

    """
    # Validate action
    valid_actions = {
        "create_workflow",
        "list_workflows",
        "add_step",
        "update_step",
        "activate_step",
        "run_step",
        "run_workflow",
        "get_workflow",
        "get_workflow_entry_inputs",
        "prepare_rerun",
        "update_workflow",
        "get_workflow_results",
    }
    
    if action not in valid_actions:
        return {
            "success": False,
            "action": action,
            "error": f"Invalid action '{action}'. Valid actions: {sorted(valid_actions)}",
        }
    
    try:
        # Extract user_id and project_id from tool context
        user_id = tool_context.state.get("user_id")
        project_id = tool_context.state.get("project_id")
        
        logger.info(
            f"[Workflow Manager Tool] {action} - "
            f"user: {user_id}, workflow: {workflow_id}, step: {step_id}"
        )
        
        # Validate required context
        if not user_id:
            return {
                "success": False,
                "action": action,
                "error": "user_id not found in tool context state",
            }
        
        # Dispatch to action handlers
        if action == "create_workflow":
            return await _handle_create_workflow(user_id, project_id, payload)

        elif action == "list_workflows":
            return await _handle_list_workflows(user_id, project_id)

        elif action == "add_step":
            return await _handle_add_step(user_id, workflow_id, payload)
        
        elif action == "update_step":
            return await _handle_update_step(user_id, workflow_id, step_id, payload)
        
        elif action == "activate_step":
            return await _handle_activate_step(user_id, workflow_id, step_id)

        elif action == "update_workflow":
            return await _handle_update_workflow(user_id, workflow_id, payload)

        elif action == "run_step":
            return await _handle_run_step(user_id, workflow_id, step_id)
        
        elif action == "run_workflow":
            file_information = tool_context.state.get("file_information") or {}
            return await _handle_run_workflow(
                user_id, workflow_id, payload, file_information
            )
        
        elif action == "get_workflow":
            return await _handle_get_workflow(user_id, workflow_id)

        elif action == "get_workflow_entry_inputs":
            file_information = tool_context.state.get("file_information") or {}
            return await _handle_get_workflow_entry_inputs(
                user_id, workflow_id, file_information
            )

        elif action == "prepare_rerun":
            file_information = tool_context.state.get("file_information") or {}
            return await _handle_prepare_rerun(
                user_id, workflow_id, payload, file_information
            )

        elif action == "get_workflow_results":
            return await _handle_get_workflow_results(user_id, workflow_id)

        else:
            # Should never reach here due to validation above
            return {
                "success": False,
                "action": action,
                "error": f"Action '{action}' is not implemented",
            }
    
    except Exception as e:
        error_msg = f"Workflow manager tool failed: {str(e)}"
        logger.error(
            f"[Workflow Manager Tool] {action} failed - {error_msg}",
            exc_info=True
        )
        
        return {
            "success": False,
            "action": action,
            "workflow_id": workflow_id,
            "step_id": step_id,
            "error": error_msg,
        }
