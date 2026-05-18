from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from datetime import datetime, timezone
import uuid

from app.models.workflow import Workflow
from app.models.workflow_step import WorkflowStep
from app.repositories.workflow_repository import WorkflowRepository
from app.repositories.workflow_step_repository import WorkflowStepRepository
from app.enums import StepState, WorkflowStatus
from app.core.database import transaction, get_db
from app.services.logging_service import get_logger

logger = get_logger(__name__)


@dataclass
class ExecutionResult:
    """Result of executing a single step or a workflow."""

    success: bool
    workflow_id: str
    step_id: Optional[str] = None
    output_path: Optional[str] = None
    execution_state: Optional[Dict[str, Any]] = None
    message: str = ""
    error: Optional[str] = None


class WorkflowManager:
    """
    Manager class for workflow operations.

    Each instance is scoped to a specific workflow and user.
    Provides CRUD operations for workflows and steps only.
    Execution (and DAG resolution) is handled by the Workflow Engine.
    """

    def __init__(
        self,
        workflow: Workflow,
        user_id: str,
        workflow_repo: Optional[WorkflowRepository] = None,
        step_repo: Optional[WorkflowStepRepository] = None,
    ):
        """
        Initialize WorkflowManager for a specific workflow.

        Args:
            workflow: The Workflow record this manager operates on
            user_id: The user ID (must match workflow.owner_user_id)
            workflow_repo: Optional WorkflowRepository instance
            step_repo: Optional WorkflowStepRepository instance

        Raises:
            ValueError: If user_id doesn't match workflow.owner_user_id
        """
        if workflow.owner_user_id != user_id:
            raise ValueError(
                f"User {user_id} does not own workflow {workflow.workflow_id}. "
                f"Owner is {workflow.owner_user_id}"
            )

        self.workflow = workflow
        self.user_id = user_id
        self.workflow_repo = workflow_repo or WorkflowRepository()
        self.step_repo = step_repo or WorkflowStepRepository()

    @property
    def workflow_id(self) -> str:
        """Get the workflow ID as string"""
        return str(self.workflow.workflow_id)

    # === Workflow CRUD ===

    def get_workflow(self, workflow_id: str) -> Workflow:
        """
        Get the workflow this manager operates on (spec: get_workflow(workflow_id) -> Workflow).

        Args:
            workflow_id: Workflow ID (must match this manager's workflow; spec compliance).

        Returns:
            The Workflow record

        Raises:
            ValueError: If workflow_id does not match this manager's workflow
        """
        if str(self.workflow.workflow_id) != workflow_id:
            raise ValueError(
                f"workflow_id {workflow_id} does not match this manager's workflow {self.workflow_id}"
            )
        return self.workflow

    @transaction
    async def update_workflow(
        self,
        workflow_id: str,
        updates: Dict[str, Any],
        db=None,
    ) -> Workflow:
        """
        Update the workflow metadata.

        Args:
            workflow_id: Workflow ID (must match this manager's workflow; spec compliance)
            updates: Dictionary of fields to update (name, description, status, project_id)
            db: Database session

        Returns:
            Updated Workflow record

        Raises:
            ValueError: If workflow_id does not match this manager's workflow
        """
        if str(self.workflow.workflow_id) != workflow_id:
            raise ValueError(
                f"workflow_id {workflow_id} does not match this manager's workflow {self.workflow_id}"
            )
        allowed_fields = {"name", "description", "status", "project_id"}
        filtered_updates = {k: v for k, v in updates.items() if k in allowed_fields}

        if not filtered_updates:
            logger.warning(f"No valid fields to update for workflow {workflow_id}")
            return self.workflow

        filtered_updates["updated_at"] = datetime.now(timezone.utc)

        await self.workflow_repo.update(
            {
                "data": filtered_updates,
                "options": {"where": {"workflow_id": self.workflow.workflow_id}},
            },
            db=db,
        )

        for key, value in filtered_updates.items():
            if hasattr(self.workflow, key):
                setattr(self.workflow, key, value)

        logger.info(f"Updated workflow {workflow_id}: {list(filtered_updates.keys())}")
        return self.workflow

    # === Step CRUD ===

    @transaction
    async def add_step(
        self,
        workflow_id: str,
        step_spec: Dict[str, Any],
        active: bool = False,
        *,
        name: Optional[str] = None,
        step_type: Optional[str] = None,
        description: Optional[str] = None,
        input_bindings: Optional[Dict[str, Any]] = None,
        depends_on: Optional[List[str]] = None,
        output_spec: Optional[Dict[str, Any]] = None,
        db=None,
    ) -> WorkflowStep:
        """
        Add a new step to the workflow (spec: add_step(workflow_id, step_spec, active) -> Step).

        step_spec can contain: name, step_type, step_spec, description, input_bindings, depends_on, output_spec.
        Or pass name/step_type/etc. as keyword args; they override step_spec keys.

        Args:
            workflow_id: Workflow ID (must match this manager's workflow; spec compliance)
            step_spec: Step specification dict (name, step_type, step_spec, etc.)
            active: If True, create step as active; otherwise draft
            name: Step name (optional; can be in step_spec)
            step_type: Step type (optional; can be in step_spec)
            description: Optional step description
            input_bindings: Named inputs mapping
            depends_on: List of upstream step UUIDs
            output_spec: Output specification
            db: Database session

        Returns:
            Created WorkflowStep record

        Raises:
            ValueError: If workflow_id does not match this manager's workflow
        """
        if str(self.workflow.workflow_id) != workflow_id:
            raise ValueError(
                f"workflow_id {workflow_id} does not match this manager's workflow {self.workflow_id}"
            )
        spec = step_spec or {}
        name = name or spec.get("name")
        step_type = step_type or spec.get("step_type")
        if not name or not step_type:
            raise ValueError(
                "add_step requires name and step_type (in step_spec or as keyword args)"
            )
        description = description if description is not None else spec.get("description")
        input_bindings = (
            input_bindings if input_bindings is not None else spec.get("input_bindings")
        )
        depends_on = depends_on if depends_on is not None else spec.get("depends_on")
        output_spec = output_spec if output_spec is not None else spec.get("output_spec")
        step_spec_inner = (
            spec.get("step_spec")
            if isinstance(spec.get("step_spec"), dict)
            else {
                k: v
                for k, v in spec.items()
                if k
                not in (
                    "name",
                    "step_type",
                    "description",
                    "input_bindings",
                    "depends_on",
                    "output_spec",
                )
            }
        )

        step_index = await self.step_repo.get_next_step_index(
            str(self.workflow.workflow_id),
            db=db,
        )

        depends_on_uuids = None
        if depends_on:
            depends_on_uuids = []
            for dep_id in depends_on:
                try:
                    depends_on_uuids.append(uuid.UUID(str(dep_id)))
                except (ValueError, TypeError) as e:
                    logger.warning(
                        f"Skipping invalid depends_on id {dep_id!r}: {e}. "
                        "depends_on must be a list of step UUID strings."
                    )

        # Snapshot config data if config_id is provided (for reproducibility)
        step_spec_with_snapshot = await self._snapshot_config_data(
            step_type=step_type,
            step_spec=step_spec_inner,
            db=db
        )

        now = datetime.now(timezone.utc)
        step_data = {
            "step_id": uuid.uuid4(),
            "workflow_id": self.workflow.workflow_id,
            "name": name,
            "description": description,
            "step_index": step_index,
            "step_type": step_type,
            "step_state": StepState.ACTIVE.value if active else StepState.DRAFT.value,
            "step_spec": step_spec_with_snapshot,
            "input_bindings": input_bindings,
            "output_spec": output_spec,
            "depends_on": depends_on_uuids,
            "created_at": now,
            "updated_at": now,
        }

        step = await self.step_repo.create({"data": step_data}, db=db)

        logger.info(
            f"Added step '{name}' (type={step_type}, index={step_index}, "
            f"state={'active' if active else 'draft'}) to workflow {workflow_id}"
        )
        return step

    async def _snapshot_config_data(
        self,
        step_type: str,
        step_spec: Dict[str, Any],
        db
    ) -> Dict[str, Any]:
        """
        Snapshot config_data for config and sql step types.

        This ensures workflows are self-contained and reproducible by embedding
        the configuration data at step creation time, preventing config drift
        if the database configuration is later modified.

        For step_type="config":
            Input:  {"config_id": "uuid"}
            Output: {"config_id": "uuid", "config_data": {...}, "config_type": "..."}

        For step_type="sql":
            Input:  {"config_id": "uuid"} or {"query": "SELECT..."}
            Output: {"config_id": "uuid", "config_data": {...}, "config_type": "..."} or {"query": "SELECT..."}

        For other types: Pass through unchanged

        Args:
            step_type: The type of step (config, sql, python, etc.)
            step_spec: The step specification dict
            db: Database session

        Returns:
            step_spec with config_data added (if applicable)
        """
        # Only process config and sql types
        if step_type not in ["config", "sql"]:
            return step_spec

        # Check if config_id exists
        config_id = step_spec.get("config_id")
        if not config_id:
            # No config_id, return as-is (e.g., SQL with inline query)
            return step_spec

        # Load config from database
        from app.repositories.configurations_repository import ConfigurationsRepository

        repo = ConfigurationsRepository()
        config = await repo.find_one({
            "options": {"where": {"id": config_id}}
        }, db=db)

        # If not found in configurations table, try recon_configurations table
        if not config:
            from app.repositories.recon_configurations_repository import ReconConfigurationsRepository
            
            recon_repo = ReconConfigurationsRepository()
            recon_config = await recon_repo.find_one({
                "options": {"where": {"id": config_id}}
            }, db=db)
            
            if recon_config:
                # Found in recon_configurations - use recon_config format
                enhanced_spec = step_spec.copy()
                enhanced_spec["config_data"] = recon_config.config_data
                enhanced_spec["config_type"] = "recon_config"  # Mark as recon config
                
                logger.info(
                    f"Snapshotted recon config {config_id} into step_spec"
                )
                return enhanced_spec
            else:
                raise ValueError(f"Configuration {config_id} not found in database (checked both configurations and recon_configurations tables)")

        # Create new step_spec with both config_id and config_data
        enhanced_spec = step_spec.copy()
        enhanced_spec["config_data"] = config.config_data
        enhanced_spec["config_type"] = config.config_type  # Also helpful for executors

        logger.info(
            f"Snapshotted config {config_id} (type: {config.config_type}) "
            f"into step_spec"
        )

        return enhanced_spec

    @transaction
    async def update_step(
        self,
        workflow_id: str,
        step_id: str,
        updates: Dict[str, Any],
        active: bool = False,
        db=None,
    ) -> Optional[WorkflowStep]:
        """
        Update an existing step (spec: update_step(workflow_id, step_id, updates, active) -> Step).

        Args:
            workflow_id: Workflow ID (must match this manager's workflow; spec compliance)
            step_id: The step ID to update
            updates: Dictionary of fields to update
            active: If True, also activate the step after update
            db: Database session

        Returns:
            Updated WorkflowStep record or None if not found

        Raises:
            ValueError: If workflow_id does not match this manager's workflow
        """
        if str(self.workflow.workflow_id) != workflow_id:
            raise ValueError(
                f"workflow_id {workflow_id} does not match this manager's workflow {self.workflow_id}"
            )
        step = await self.step_repo.find_step_by_id_and_workflow(
            step_id,
            str(self.workflow.workflow_id),
            db=db,
        )

        if not step:
            logger.warning(f"Step {step_id} not found in workflow {workflow_id}")
            return None

        allowed_fields = {
            "name",
            "description",
            "step_spec",
            "input_bindings",
            "output_spec",
            "depends_on",
            "step_type",
        }
        filtered_updates = {k: v for k, v in updates.items() if k in allowed_fields}

        if "depends_on" in filtered_updates and filtered_updates["depends_on"]:
            depends_on_uuids = []
            for dep_id in filtered_updates["depends_on"]:
                try:
                    depends_on_uuids.append(uuid.UUID(str(dep_id)))
                except (ValueError, TypeError) as e:
                    logger.warning(
                        f"Skipping invalid depends_on id {dep_id!r}: {e}. "
                        "depends_on must be a list of step UUID strings."
                    )
            filtered_updates["depends_on"] = depends_on_uuids

        if active:
            filtered_updates["step_state"] = StepState.ACTIVE.value

        if not filtered_updates:
            logger.warning(f"No valid fields to update for step {step_id}")
            return step

        filtered_updates["updated_at"] = datetime.now(timezone.utc)

        await self.step_repo.update(
            {"data": filtered_updates, "options": {"where": {"step_id": step_id}}},
            db=db,
        )

        updated_step = await self.step_repo.find_step_by_id_and_workflow(
            step_id,
            str(self.workflow.workflow_id),
            db=db,
        )

        logger.info(f"Updated step {step_id}: {list(filtered_updates.keys())}")
        return updated_step

    @transaction
    async def activate_step(
        self,
        workflow_id: str,
        step_id: str,
        db=None,
    ) -> Optional[WorkflowStep]:
        """
        Activate a step (spec: activate_step(workflow_id, step_id) -> Step).
        Transition from draft to active.

        Args:
            workflow_id: Workflow ID (must match this manager's workflow; spec compliance)
            step_id: The step ID to activate
            db: Database session

        Returns:
            Activated WorkflowStep record or None if not found

        Raises:
            ValueError: If workflow_id does not match, or step is not in draft state
        """
        if str(self.workflow.workflow_id) != workflow_id:
            raise ValueError(
                f"workflow_id {workflow_id} does not match this manager's workflow {self.workflow_id}"
            )
        step = await self.step_repo.find_step_by_id_and_workflow(
            step_id,
            str(self.workflow.workflow_id),
            db=db,
        )

        if not step:
            logger.warning(f"Step {step_id} not found in workflow {workflow_id}")
            return None

        if step.step_state != StepState.DRAFT.value:
            raise ValueError(
                f"Cannot activate step {step_id}: current state is '{step.step_state}', "
                f"expected '{StepState.DRAFT.value}'"
            )

        await self.step_repo.update(
            {
                "data": {
                    "step_state": StepState.ACTIVE.value,
                    "updated_at": datetime.now(timezone.utc),
                },
                "options": {"where": {"step_id": step_id}},
            },
            db=db,
        )

        activated_step = await self.step_repo.find_step_by_id_and_workflow(
            step_id,
            workflow_id,
            db=db,
        )

        logger.info(f"Activated step {step_id} in workflow {workflow_id}")
        return activated_step

    @transaction
    async def delete_step(
        self,
        workflow_id: str,
        step_id: str,
        db=None,
    ) -> None:
        """
        Delete a step from the workflow (spec: delete_step(workflow_id, step_id) -> None).

        Note: This performs a hard delete. The step record is permanently removed.

        Args:
            workflow_id: Workflow ID (must match this manager's workflow; spec compliance)
            step_id: The step ID to delete
            db: Database session

        Returns:
            None

        Raises:
            ValueError: If workflow_id does not match this manager's workflow
        """
        if str(self.workflow.workflow_id) != workflow_id:
            raise ValueError(
                f"workflow_id {workflow_id} does not match this manager's workflow {self.workflow_id}"
            )
        step = await self.step_repo.find_step_by_id_and_workflow(
            step_id,
            str(self.workflow.workflow_id),
            db=db,
        )

        if not step:
            logger.warning(f"Step {step_id} not found in workflow {workflow_id}")
            return

        await self.step_repo.destroy(
            {"options": {"where": {"step_id": step_id}}},
            db=db,
        )

        logger.info(f"Deleted step {step_id} from workflow {workflow_id}")

    @transaction
    async def get_steps(self, db=None) -> List[WorkflowStep]:
        """
        Get all steps for this workflow.

        Args:
            db: Database session

        Returns:
            List of WorkflowStep records ordered by step_index
        """
        return await self.step_repo.find_by_workflow(
            str(self.workflow.workflow_id),
            db=db,
        )

    @transaction
    async def get_active_steps(self, db=None) -> List[WorkflowStep]:
        """
        Get all active steps for this workflow.

        Args:
            db: Database session

        Returns:
            List of active WorkflowStep records ordered by step_index
        """
        return await self.step_repo.find_active_by_workflow(
            str(self.workflow.workflow_id),
            db=db,
        )

    # === Helper Methods for Workflow Engine Integration ===

    async def _resolve_file_path(
        self,
        file_id: str,
        user_id: str,
        db=None
    ) -> str:
        """
        Resolve a file UUID to its actual file path.

        Args:
            file_id: File UUID
            user_id: User who owns the file
            db: Database session

        Returns:
            str: Absolute path to the file (local or S3)

        Raises:
            ValueError: If file not found or not accessible
        """
        from app.managers.file_manager.file_manager_registry import FileManagerRegistry

        registry = FileManagerRegistry()
        file_manager = await registry.get_file_manager(
            user_id=user_id,
            file_id=file_id,
            create_if_not_exists=True,
            db=db
        )

        if not file_manager:
            raise ValueError(f"Could not create file manager for file {file_id}")

        # Get the raw file path from file manager
        file_path = file_manager.raw_file_path

        if not file_path:
            raise ValueError(f"Could not resolve file path for file {file_id}")

        logger.info(f"Resolved file {file_id} to path: {file_path}")
        return file_path

    def _validate_file_column_match(
        self,
        step: Dict[str, Any],
        file_path: str
    ) -> tuple[bool, Optional[Dict[str, Any]]]:
        """
        Validate that a file's columns match the expected header config for a step.

        This catches incorrect file-to-step mappings early, providing clear error
        messages when the LLM maps files to the wrong workflow steps.

        Args:
            step: Serialized step dict with step_spec
            file_path: Path to the file being validated

        Returns:
            (is_valid, mismatch_info)
            - is_valid: True if columns match or validation cannot be performed
            - mismatch_info: Dict with expected/actual columns if mismatch, else None
        """
        step_spec = step.get("step_spec", {})
        config_type = step_spec.get("config_type")

        # Only validate file_read_config steps
        if config_type != "file_read_config":
            return True, None

        config_data = step_spec.get("config_data", {})
        # Handle nested structure (file_read_configuration wrapper)
        file_read_config = config_data.get("file_read_configuration", config_data)

        # Extract expected columns from config
        expected_columns = []
        for table in file_read_config.get("table_data", []):
            for h in table.get("header", []):
                col_name = h.get("name") if isinstance(h, dict) else h
                if col_name:
                    expected_columns.append(col_name)

        if not expected_columns:
            return True, None  # No columns to validate against

        # Read actual columns from file (just headers, no data)
        import pandas as pd
        try:
            df = pd.read_csv(file_path, nrows=0)
            actual_columns = list(df.columns)
        except Exception as e:
            logger.warning(f"Could not read columns from {file_path}: {e}")
            return True, None  # Can't validate, proceed anyway

        # Check for column overlap (case-insensitive)
        expected_set = set(c.lower().strip() for c in expected_columns)
        actual_set = set(c.lower().strip() for c in actual_columns)

        overlap = expected_set.intersection(actual_set)
        if not overlap:
            # No overlap - likely wrong file mapped to this step
            return False, {
                "expected": expected_columns[:5],
                "actual": actual_columns[:5],
                "step_name": step.get("step_name", step.get("name", "Unknown")),
                "file_path": file_path,
            }

        return True, None

    async def _prepare_steps_for_engine(
        self,
        steps: List[WorkflowStep],
        user_id: str,
        db=None
    ) -> tuple[List[Dict[str, Any]], Dict[str, Dict[str, str]]]:
        """
        Prepare steps and initial_inputs for engine execution.

        Transforms:
        1. Step format: Serializes steps and renames 'name' to 'step_name'
        2. File UUIDs → file paths (resolves file bindings to actual paths)
        3. Keeps binding types as-is (file, workflow_step) for engine

        Args:
            steps: List of WorkflowStep model instances
            user_id: User ID for file resolution
            db: Database session

        Returns:
            (transformed_steps, initial_inputs)
            - transformed_steps: List of step dicts ready for engine
            - initial_inputs: Dict[step_id, Dict[label, filepath]] for engine
        """
        from app.agents.tools.workflow_manager_tool import serialize_step

        transformed_steps = []
        initial_inputs = {}

        for step in steps:
            # Serialize the step
            step_dict = serialize_step(step)
            step_id = step_dict["step_id"]

            # Engine expects 'step_name' not 'name'
            step_dict["step_name"] = step_dict.pop("name")

            bindings = step_dict.get("input_bindings") or {}
            step_initial_inputs = {}

            for label, binding in bindings.items():
                # Normalize malformed bindings from LLM
                if isinstance(binding, str):
                    binding = {"type": "file", "id": binding}
                elif isinstance(binding, list):
                    binding = {"type": "file", "ids": binding}

                binding_type = binding.get("type")

                if binding_type == "file":
                    # Resolve file UUID to path and store in initial_inputs
                    if "id" in binding:
                        # Single file
                        file_id = binding["id"]
                        file_path = await self._resolve_file_path(file_id, user_id, db)
                        step_initial_inputs[label] = file_path

                    elif "ids" in binding:
                        # Multi-file - for now, use first file
                        file_ids = binding["ids"]
                        file_paths = [
                            await self._resolve_file_path(fid, user_id, db)
                            for fid in file_ids
                        ]
                        step_initial_inputs[label] = file_paths[0] if len(file_paths) == 1 else file_paths

                elif binding_type == "workflow_step":
                    # Keep workflow_step bindings as-is - engine handles these
                    # No file path resolution needed for step dependencies
                    pass

            # Keep original bindings (types unchanged: file, workflow_step)
            # Engine now handles both types consistently
            transformed_steps.append(step_dict)

            # Store initial inputs (resolved file paths) for this step
            if step_initial_inputs:
                initial_inputs[step_id] = step_initial_inputs

        return transformed_steps, initial_inputs

    # === Execution (delegated to Workflow Engine) ===

    @transaction
    async def run_step(
        self,
        workflow_id: str,
        step_id: str,
        input_bindings: Optional[Dict[str, Any]] = None,
        db=None,
    ) -> ExecutionResult:
        """
        Execute a single step using the Workflow Engine.

        Args:
            workflow_id: Workflow ID (must match this manager's workflow)
            step_id: Step ID to execute
            input_bindings: Optional input bindings to override step's stored bindings.
                           Format: {"binding_name": {"type": "file", "id": "uuid"}, ...}
            db: Database session

        Returns:
            ExecutionResult with step output

        Raises:
            ValueError: If workflow_id doesn't match or step not found
            RuntimeError: If engine execution fails
        """
        if str(self.workflow.workflow_id) != workflow_id:
            raise ValueError(
                f"workflow_id {workflow_id} does not match this manager's workflow {self.workflow_id}"
            )

        step = await self.step_repo.find_step_by_id_and_workflow(
            step_id,
            str(self.workflow.workflow_id),
            db=db,
        )
        if not step:
            raise ValueError(
                f"Step {step_id} not found in workflow {workflow_id}"
            )

        if input_bindings is not None:
            logger.info(f"run_step called with override input_bindings for step {step_id}")
            # Temporarily update step's input_bindings for execution
            step.input_bindings = input_bindings

        # Prepare step for engine
        transformed_steps, initial_inputs = await self._prepare_steps_for_engine(
            [step],
            user_id=self.workflow.owner_user_id,
            db=db
        )

        if not transformed_steps:
            raise ValueError(f"Failed to prepare step {step_id} for execution")

        step_dict = transformed_steps[0]
        resolved_inputs = initial_inputs.get(step_id, {})

        # Instantiate and call engine
        from app.etl_engine.workflow_engine.workflow_execution_engine import WorkflowExecutionEngine

        engine = WorkflowExecutionEngine(
            output_root=f"./tmp/workflow_outputs/{workflow_id}"
        )

        try:
            output_path = await engine.execute_step(
                step=step_dict,
                resolved_inputs=resolved_inputs
            )

            logger.info(f"Step {step_id} executed successfully. Output: {output_path}")

            return ExecutionResult(
                success=True,
                workflow_id=workflow_id,
                step_id=step_id,
                output_path=output_path,
                message="Step executed successfully"
            )

        except Exception as e:
            logger.error(f"Step execution failed: {str(e)}")
            raise RuntimeError(f"Step execution failed: {str(e)}") from e

    @transaction
    async def run_workflow(
        self,
        workflow_id: str,
        input_bindings: Optional[Dict[str, Any]] = None,
        db=None
    ) -> ExecutionResult:
        """
        Execute the workflow using the Workflow Engine.

        Args:
            workflow_id: Workflow ID (must match this manager's workflow)
            input_bindings: Input bindings for workflow entry points.
                           Format: {"step_id": {"binding_name": {"type": "file", "id": "uuid"}}, ...}
                           Required for re-running workflows with new files.
            db: Database session

        Returns:
            ExecutionResult with execution details

        Raises:
            ValueError: If validation fails
            RuntimeError: If engine execution fails
        """
        if str(self.workflow.workflow_id) != workflow_id:
            raise ValueError(
                f"workflow_id {workflow_id} does not match this manager's workflow {self.workflow_id}"
            )

        # Get all ACTIVE steps
        steps = await self.get_steps(db=db)
        from app.enums import StepState
        active_steps = [s for s in steps if s.step_state == StepState.ACTIVE.value]

        if not active_steps:
            raise ValueError(f"Workflow {workflow_id} has no active steps to execute")

        # Fallback: derive input_bindings from stored step bindings (first-run path)
        if not input_bindings:
            input_bindings = {}
            for step in active_steps:
                step_id = str(step.step_id)
                if step.input_bindings:
                    input_bindings[step_id] = step.input_bindings
            if not input_bindings:
                raise ValueError(
                    "No input_bindings provided and active steps have no stored bindings."
                )

        # TODO: Persist execution state to DB for run history (GAP 5 - deferred, needs migration)

        logger.info(
            f"run_workflow called for workflow {workflow_id} with input bindings for "
            f"{len(input_bindings)} steps"
        )

        # Apply new input_bindings to steps (from prepare_rerun)
        # input_bindings format: {"step_id": {"label": {"type": "file", "id": "uuid"}}}
        for step in active_steps:
            step_id = str(step.step_id)
            if step_id in input_bindings:
                # Override the step's stored input_bindings
                step.input_bindings = input_bindings[step_id]
                logger.info(f"Applied new input_bindings to step {step_id}")

        # Prepare steps for engine (serialize, transform bindings, resolve file paths)
        transformed_steps, initial_inputs = await self._prepare_steps_for_engine(
            active_steps,
            user_id=self.workflow.owner_user_id,
            db=db
        )

        # Validate file-to-step mappings before execution
        # This catches incorrect LLM mappings early with clear error messages
        for step in transformed_steps:
            step_id = step.get("step_id")
            if step_id in initial_inputs and step.get("step_type") == "config":
                for label, file_path in initial_inputs[step_id].items():
                    if isinstance(file_path, str):  # Single file
                        valid, mismatch = self._validate_file_column_match(step, file_path)
                        if not valid:
                            raise ValueError(
                                f"File columns don't match step '{mismatch['step_name']}'. "
                                f"Expected: {mismatch['expected']}. Got: {mismatch['actual']}. "
                                f"Check if files are mapped to correct workflow steps."
                            )

        # Instantiate and call Workflow Engine
        from app.etl_engine.workflow_engine.workflow_execution_engine import WorkflowExecutionEngine

        engine = WorkflowExecutionEngine(
            output_root=f"./tmp/workflow_outputs/{workflow_id}"
        )

        try:
            execution_state = await engine.execute_workflow(
                steps=transformed_steps,
                initial_inputs=initial_inputs
            )

            logger.info(
                f"Workflow {workflow_id} executed successfully. "
                f"Outputs: {len(execution_state)} steps"
            )

            # Persist execution outputs and promote workflow status.
            # Use a fresh DB session — the original session may be invalid after
            # long-running engine execution (Foundry calls, etc.).
            try:
                async with get_db() as fresh_db:
                    for step in active_steps:
                        step_id = str(step.step_id)
                        if step_id in execution_state:
                            await self.step_repo.update(
                                {
                                    "data": {
                                        "output_spec": execution_state[step_id],
                                        "updated_at": datetime.now(timezone.utc),
                                    },
                                    "options": {"where": {"step_id": step_id}},
                                },
                                db=fresh_db,
                            )

                    if self.workflow.status == WorkflowStatus.DRAFT.value:
                        await self.workflow_repo.update(
                            {
                                "data": {
                                    "status": WorkflowStatus.ACTIVE.value,
                                    "updated_at": datetime.now(timezone.utc),
                                },
                                "options": {"where": {"workflow_id": str(self.workflow.workflow_id)}},
                            },
                            db=fresh_db,
                        )
                        self.workflow.status = WorkflowStatus.ACTIVE.value

                    await fresh_db.commit()
            except Exception as persist_err:
                logger.warning(
                    f"Post-execution persistence failed (non-fatal): {persist_err}"
                )

            return ExecutionResult(
                success=True,
                workflow_id=workflow_id,
                execution_state=execution_state,
                message=f"Workflow executed successfully. {len(execution_state)} steps completed."
            )

        except Exception as e:
            logger.error(f"Workflow execution failed: {str(e)}")
            raise RuntimeError(f"Workflow execution failed: {str(e)}") from e
