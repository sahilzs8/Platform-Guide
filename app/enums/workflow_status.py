from enum import Enum


class WorkflowStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"


class StepState(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"


class StepType(str, Enum):
    CONFIG = "config"
    SQL = "sql"
