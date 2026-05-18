"""
Step specification and input binding schemas for workflow steps.

These schemas define the structure of:
- step_spec: JSONB field storing the configuration reference needed to replay a step
- input_bindings: JSONB field storing named inputs for each step
"""
from pydantic import BaseModel, Field
from typing import Union, Optional, Dict, List, Literal
from enum import Enum


class StepSpecType(str, Enum):
    """Type of step specification."""
    CONFIG = "config"
    PYTHON = "python"
    SQL = "sql"


class ConfigStepSpec(BaseModel):
    """
    Step specification for config-type steps (header, schema, derived column).
    
    Used when step_type is "config". The config_id references a saved
    configuration in the configurations table.
    
    Examples:
        - Header identification: config_id from header_config_id
        - Schema detection: config_id from schema_config_id
        - Derived column: config_id from transformation_config_id
    """
    config_id: str = Field(
        ...,
        description="UUID of the configuration (header_config_id, schema_config_id, or transformation_config_id)"
    )


class PythonStepSpec(BaseModel):
    """
    Step specification for python-type steps (beta_recon, custom code).
    
    Used when step_type is "python". The code_location points to the
    S3 path where the Python code is stored.
    
    Examples:
        - Beta reconciliation: code_location from beta_recon_agent_tool response
          Format: "beta_recon/{recon_id}/{user_id}/{project_id}/recon_code.py"
    """
    code_location: str = Field(
        ...,
        description="S3 path to the Python code file"
    )


class SQLStepSpec(BaseModel):
    """
    Step specification for sql-type steps (data queries, analysis).
    
    Used when step_type is "sql". References a saved SQL configuration
    that can be re-executed.
    """
    config_id: str = Field(
        ...,
        description="UUID of the SQL configuration"
    )
    query: Optional[str] = Field(
        None,
        description="Optional: the actual SQL query (for reference/debugging)"
    )


# Union type for any valid step spec
StepSpec = Union[ConfigStepSpec, PythonStepSpec, SQLStepSpec]


def validate_step_spec(step_type: str, step_spec: dict) -> Union[ConfigStepSpec, PythonStepSpec, SQLStepSpec]:
    """
    Validate step_spec based on step_type.
    
    Args:
        step_type: The type of step ("config", "python", "sql")
        step_spec: The step specification dictionary
        
    Returns:
        Validated step spec model
        
    Raises:
        ValueError: If step_type is invalid or step_spec doesn't match expected schema
    """
    if step_type == StepSpecType.CONFIG.value:
        return ConfigStepSpec(**step_spec)
    elif step_type == StepSpecType.PYTHON.value:
        return PythonStepSpec(**step_spec)
    elif step_type == StepSpecType.SQL.value:
        return SQLStepSpec(**step_spec)
    else:
        raise ValueError(f"Invalid step_type: {step_type}. Must be one of: config, python, sql")


# =============================================================================
# Input Binding Schemas
# =============================================================================


class InputBindingType(str, Enum):
    """Type of input binding source."""
    WORKFLOW_STEP = "workflow_step"
    FILE = "file"


class WorkflowStepInputBinding(BaseModel):
    """
    Input binding referencing a single workflow step's output.

    Use this when the step depends on the output of one previous workflow step.
    Example: Schema detection depends on header detection output.
    """
    type: Literal["workflow_step"]
    id: str = Field(
        ...,
        description="UUID of the upstream workflow step"
    )
    workflow_id: Optional[str] = Field(
        None,
        description="UUID of the workflow containing the upstream step. "
                   "Will be required in future versions."
    )


class MultiWorkflowStepInputBinding(BaseModel):
    """
    Input binding referencing multiple workflow steps' outputs.

    Use this when the step depends on the output of multiple previous workflow steps.
    Example: Reconciliation depends on two schema detection step outputs.
    """
    type: Literal["workflow_step"]
    ids: List[str] = Field(
        ...,
        description="List of upstream workflow step UUIDs",
        min_length=1
    )
    workflow_id: Optional[str] = Field(
        None,
        description="UUID of the workflow containing the upstream steps. "
                   "Will be required in future versions."
    )


class SingleFileInputBinding(BaseModel):
    """
    Input binding for a single file.
    
    Use this for steps that operate on a single raw file.
    Example: Header detection operates on the uploaded file.
    """
    type: Literal["file"]
    id: str = Field(
        ...,
        description="UUID of the file"
    )


class MultiFileInputBinding(BaseModel):
    """
    Input binding for multiple files.
    
    Use this for steps that need multiple files as input.
    Example: Beta reconciliation needs 2 files to compare.
    """
    type: Literal["file"]
    ids: List[str] = Field(
        ...,
        description="List of file UUIDs",
        min_length=1
    )


# Union type for any valid input binding
InputBinding = Union[
    WorkflowStepInputBinding,
    MultiWorkflowStepInputBinding,
    SingleFileInputBinding,
    MultiFileInputBinding,
]


def validate_single_input_binding(name: str, binding: dict) -> InputBinding:
    """
    Validate a single input binding.
    
    Args:
        name: The name of the input binding (for error messages)
        binding: The input binding dictionary
        
    Returns:
        Validated input binding model
        
    Raises:
        ValueError: If binding is invalid
    """
    if not isinstance(binding, dict):
        raise ValueError(f"Input binding '{name}' must be a dictionary")
    
    binding_type = binding.get("type")
    if not binding_type:
        raise ValueError(f"Input binding '{name}' must have a 'type' field")
    
    if binding_type == InputBindingType.WORKFLOW_STEP.value:
        has_id = "id" in binding
        has_ids = "ids" in binding
        has_workflow_id = "workflow_id" in binding

        # Backward compatibility: warn if workflow_id is missing
        if not has_workflow_id:
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(
                f"Input binding '{name}' of type='workflow_step' is missing 'workflow_id' field. "
                f"This will be required in future versions. Please update the binding to include workflow_id."
            )

        if has_id and has_ids:
            raise ValueError(
                f"Input binding '{name}' with type='workflow_step' cannot have both 'id' and 'ids'. "
                "Use 'id' for single step, 'ids' for multiple steps."
            )
        if not has_id and not has_ids:
            raise ValueError(
                f"Input binding '{name}' with type='workflow_step' must have either 'id' (single step) "
                "or 'ids' (multiple steps)"
            )
        if has_id:
            return WorkflowStepInputBinding(**binding)
        return MultiWorkflowStepInputBinding(**binding)

    elif binding_type == InputBindingType.FILE.value:
        has_id = "id" in binding
        has_ids = "ids" in binding
        
        if has_id and has_ids:
            raise ValueError(
                f"Input binding '{name}' with type='file' cannot have both 'id' and 'ids'. "
                "Use 'id' for single file, 'ids' for multiple files."
            )
        
        if not has_id and not has_ids:
            raise ValueError(
                f"Input binding '{name}' with type='file' must have either 'id' (single file) "
                "or 'ids' (multiple files)"
            )
        
        if has_id:
            return SingleFileInputBinding(**binding)
        else:
            return MultiFileInputBinding(**binding)
    
    else:
        raise ValueError(
            f"Input binding '{name}' has invalid type '{binding_type}'. "
            "Must be 'workflow_step' or 'file'."
        )


def validate_input_bindings(input_bindings: dict) -> Dict[str, InputBinding]:
    """
    Validate all input bindings.
    
    Args:
        input_bindings: Dictionary of named input bindings
        
    Returns:
        Dictionary of validated input binding models
        
    Raises:
        ValueError: If any input binding is invalid
    """
    if not isinstance(input_bindings, dict):
        raise ValueError("input_bindings must be a dictionary")
    
    validated = {}
    errors = []
    
    for name, binding in input_bindings.items():
        try:
            validated[name] = validate_single_input_binding(name, binding)
        except ValueError as e:
            errors.append(str(e))
    
    if errors:
        raise ValueError("Invalid input_bindings: " + "; ".join(errors))
    
    return validated
