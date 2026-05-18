from typing import Dict, Any, List, Optional, Union
from app.etl_engine.workflow_engine.step_executors.base_executor import BaseStepExecutor
from app.services.logging_service import get_logger

logger = get_logger(__name__)


class PythonStepExecutor(BaseStepExecutor):
    """Executor for Python workflow steps."""

    async def execute(
        self,
        step_id: str,
        step_name: str,
        step_spec: Dict[str, Any],
        inputs: Dict[str, Union[str, List[str]]],
    ) -> Optional[str]:
        raise NotImplementedError("PythonStepExecutor is not available in this installation.")
