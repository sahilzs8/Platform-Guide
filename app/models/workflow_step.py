from sqlalchemy import Column, String, Text, Integer, TIMESTAMP, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB, ARRAY
from sqlalchemy.orm import relationship, validates
from app.core.database import Base
from app.models.soft_delete_mixin import SoftDeleteMixin
from app.enums import StepState, StepType


class WorkflowStep(Base, SoftDeleteMixin):
    """
    WorkflowStep model representing a single step in a workflow pipeline.
    Each step can be of type: config, sql, or python.
    """
    __tablename__ = "workflow_steps"
    
    step_id = Column(
        UUID(as_uuid=True), 
        primary_key=True, 
        nullable=False,
        comment="Unique identifier for the step"
    )
    workflow_id = Column(
        UUID(as_uuid=True), 
        ForeignKey("workflows.workflow_id", ondelete="CASCADE"),
        nullable=False,
        comment="Parent workflow ID"
    )
    name = Column(String(255), nullable=False, comment="Step name")
    description = Column(Text, nullable=True, comment="Optional step description")
    step_index = Column(
        Integer, 
        nullable=False,
        comment="Order index within the workflow (auto-incremented)"
    )
    step_type = Column(
        String(50), 
        nullable=False,
        comment="Step type: config, sql, python"
    )
    step_state = Column(
        String(50), 
        nullable=False, 
        server_default=StepState.DRAFT.value,
        comment="Step state: draft, active, archived"
    )
    step_spec = Column(
        JSONB, 
        nullable=True,
        comment="Step-specific configuration (SQL query, Python code location, config ID)"
    )
    input_bindings = Column(
        JSONB, 
        nullable=True,
        comment="Named inputs mapping: {name: {type: workflow_step|file, id: UUID}}"
    )
    output_spec = Column(
        JSONB, 
        nullable=True,
        comment="Output specification/metadata"
    )
    depends_on = Column(
        ARRAY(UUID(as_uuid=True)), 
        nullable=True,
        comment="Array of upstream step UUIDs this step depends on"
    )
    created_at = Column(
        TIMESTAMP(timezone=True),
        nullable=False,
        comment="Creation timestamp (app-managed, no server default)",
    )
    updated_at = Column(
        TIMESTAMP(timezone=True),
        nullable=False,
        comment="Last update timestamp (app-managed, no server default)",
    )
    
    # Relationships
    workflow = relationship("Workflow", back_populates="steps")
    
    @validates('step_state')
    def validate_step_state(self, key, state):
        """Validate that step_state is a valid StepState enum value"""
        if isinstance(state, StepState):
            return state.value
        elif isinstance(state, str):
            valid_values = [e.value for e in StepState]
            if state not in valid_values:
                raise ValueError(f"Invalid step_state: {state}. Must be one of: {valid_values}")
            return state
        else:
            raise ValueError(f"step_state must be StepState enum or string, got {type(state)}")
    
    @validates('step_type')
    def validate_step_type(self, key, step_type):
        """Validate that step_type is a valid StepType enum value"""
        if isinstance(step_type, StepType):
            return step_type.value
        elif isinstance(step_type, str):
            valid_values = [e.value for e in StepType]
            if step_type not in valid_values:
                raise ValueError(f"Invalid step_type: {step_type}. Must be one of: {valid_values}")
            return step_type
        else:
            raise ValueError(f"step_type must be StepType enum or string, got {type(step_type)}")
    
    @property
    def step_state_enum(self) -> StepState:
        """Get step_state as StepState enum"""
        return StepState(self.step_state)
    
    @step_state_enum.setter
    def step_state_enum(self, value: StepState):
        """Set step_state using StepState enum"""
        self.step_state = value.value
    
    @property
    def step_type_enum(self) -> StepType:
        """Get step_type as StepType enum"""
        return StepType(self.step_type)
    
    @step_type_enum.setter
    def step_type_enum(self, value: StepType):
        """Set step_type using StepType enum"""
        self.step_type = value.value
