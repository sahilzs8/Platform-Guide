from enum import Enum


class WorkflowStatus(str, Enum):
    """Status of a workflow"""
    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class StepState(str, Enum):
    """State of a workflow step"""
    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class StepType(str, Enum):
    """Type of a workflow step"""
    CONFIG = "config"
    SQL = "sql"
    PYTHON = "python"
