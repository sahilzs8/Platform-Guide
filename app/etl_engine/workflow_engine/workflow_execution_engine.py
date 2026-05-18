import asyncio
from typing import List, Dict, Any, Optional
from collections import deque
from app.services.logging_service import get_logger
from app.etl_engine.workflow_engine.step_executors.sql_executor import SQLStepExecutor
from app.etl_engine.workflow_engine.step_executors.config_executor import ConfigStepExecutor
from app.etl_engine.workflow_engine.step_executors.python_executor import PythonStepExecutor
import os
import uuid

logger = get_logger(__name__)

class WorkflowExecutionEngine:
    """
    Engine to execute DAG-based workflows.
    """
    
    def __init__(self, output_root: Optional[str] = None):
        self.output_root = output_root or os.path.join(os.getcwd(), "tmp", "workflow_outputs")
        os.makedirs(self.output_root, exist_ok=True)
        
        # Initialize executors
        self.executors = {
            "sql": SQLStepExecutor(self.output_root),
            "config": ConfigStepExecutor(self.output_root),
            "python": PythonStepExecutor(self.output_root)
        }
        
    async def execute_workflow(self, steps: List[Dict[str, Any]], initial_inputs: Dict[str, Dict[str, str]]) -> Dict[str, Any]:
        """
        Execute an entire workflow based on step dependencies.
        
        Args:
            steps: List of workflow step definitions
            initial_inputs: Step-specific initial inputs {step_id: {label: path}}
            
        Returns:
            Dict: Execution state {step_id: {'inputs': resolved_inputs, 'output': path}}
        """
        logger.info(f"Starting workflow execution with {len(steps)} steps")
        
        # 1. Build dependency graph and perform topological sort
        sorted_steps = self._topological_sort(steps)
        
        execution_state = {}
        
        # 2. Execute steps in order
        for step in sorted_steps:
            step_id = str(step["step_id"])
            step_name = step["step_name"]
            
            try:
                # Resolve inputs for this step
                resolved_inputs = self._resolve_inputs(step, initial_inputs, execution_state)
                
                # Execute the step
                output_path = await self.execute_step(step, resolved_inputs)
                
                # Update state
                execution_state[step_id] = {
                    "inputs": resolved_inputs,
                    "output": output_path
                }
                logger.info(f"Step {step_name} ({step_id}) completed successfully")
                
            except Exception as e:
                logger.error(f"Error executing step {step_name} ({step_id}): {e}")
                # We stop execution if a step fails and others depend on it
                # For simplified logic, we stop the whole workflow here
                # In more advanced versions, we could continue independent branches
                raise RuntimeError(f"Workflow execution failed at step {step_name}: {e}")
                
        return execution_state

    async def execute_step(self, step: Dict[str, Any], resolved_inputs: Dict[str, str]) -> str:
        """
        Execute a single step using the appropriate executor.
        """
        step_type = step["step_type"].lower()
        step_id = str(step["step_id"])
        step_name = step["step_name"]
        step_spec = step["step_spec"]
        
        if step_type not in self.executors:
            raise ValueError(f"Unsupported step type: {step_type}")
            
        executor = self.executors[step_type]
        return await executor.execute(step_id, step_name, step_spec, resolved_inputs)

    def _topological_sort(self, steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Sort steps based on dependencies defined in input_bindings.
        """
        adj = {}
        in_degree = {}
        step_map = {}
        
        for step in steps:
            s_id = str(step["step_id"])
            step_map[s_id] = step
            if s_id not in adj:
                adj[s_id] = []
            if s_id not in in_degree:
                in_degree[s_id] = 0
                
            # Check input_bindings for dependencies
            bindings = step.get("input_bindings", {})
            for label, binding in bindings.items():
                if binding.get("type") == "workflow_step":
                    # Handle both single "id" and multiple "ids"
                    if "id" in binding:
                        dep_ids = [str(binding["id"])]
                    elif "ids" in binding:
                        dep_ids = [str(d) for d in binding["ids"]]
                    else:
                        continue  # No dependencies

                    for dep_id in dep_ids:
                        if dep_id not in adj:
                            adj[dep_id] = []
                        adj[dep_id].append(s_id)
                        in_degree[s_id] = in_degree.get(s_id, 0) + 1

            # Also incorporate explicit depends_on field
            depends_on = step.get("depends_on", [])
            for dep_id in depends_on:
                dep_id = str(dep_id)
                if dep_id not in adj:
                    adj[dep_id] = []
                if s_id not in adj[dep_id]:  # avoid duplicates from input_bindings
                    adj[dep_id].append(s_id)
                    in_degree[s_id] = in_degree.get(s_id, 0) + 1

        # Kahn's algorithm
        queue = deque([s_id for s_id, degree in in_degree.items() if degree == 0])
        result = []
        
        while queue:
            u = queue.popleft()
            if u in step_map:
                result.append(step_map[u])
            else:
                # Dependency might refer to a step not in the current list
                # This could happen if we are running a sub-workflow or similar
                logger.warning(f"Dependency {u} not found in step list")
                continue
                
            for v in adj.get(u, []):
                in_degree[v] -= 1
                if in_degree[v] == 0:
                    queue.append(v)
                    
        if len(result) < len(steps):
            # Detect cycles or missing dependencies
            missing = set(step_map.keys()) - set(str(s["step_id"]) for s in result)
            raise ValueError(f"Circular dependency detected or missing steps in DAG. Missing steps: {missing}")
            
        return result

    def _resolve_inputs(self, step: Dict[str, Any], initial_inputs: Dict[str, Dict[str, str]], execution_state: Dict[str, Any]) -> Dict[str, str]:
        """
        Resolve input bindings to file paths.
        """
        step_id = str(step["step_id"])
        bindings = step.get("input_bindings", {})
        resolved = {}

        for label, binding in bindings.items():
            b_type = binding.get("type")

            if b_type == "file":
                # Look up in initial_inputs[step_id][label]
                step_initial = initial_inputs.get(step_id, {})
                path = step_initial.get(label)
                if not path:
                    raise ValueError(f"Initial input '{label}' for step '{step_id}' not provided")
                resolved[label] = path

            elif b_type == "workflow_step":
                # Handle both single "id" and multiple "ids"
                if "id" in binding:
                    dep_ids = [str(binding["id"])]
                elif "ids" in binding:
                    dep_ids = [str(d) for d in binding["ids"]]
                else:
                    raise ValueError(f"workflow_step binding for '{label}' missing 'id' or 'ids'")

                paths = []
                for dep_id in dep_ids:
                    if dep_id not in execution_state:
                        raise ValueError(f"Dependency step '{dep_id}' for step '{step_id}' has not been executed yet")
                    path = execution_state[dep_id].get("output")
                    if not path:
                        raise ValueError(f"Dependency step '{dep_id}' did not produce an output")
                    paths.append(path)

                # Return single path if one dependency, list if multiple
                resolved[label] = paths[0] if len(paths) == 1 else paths

            else:
                raise ValueError(f"Unknown binding type: {b_type}")

        return resolved
