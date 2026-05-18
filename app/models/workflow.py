from sqlalchemy import Column, String, Text, TIMESTAMP, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship, validates
from app.core.database import Base
from app.models.soft_delete_mixin import SoftDeleteMixin
from app.enums import WorkflowStatus


class Workflow(Base, SoftDeleteMixin):
    """
    Workflow model representing a logical DAG of steps for data/analytics pipelines.
    """
    __tablename__ = "workflows"
    
    workflow_id = Column(
        UUID(as_uuid=True), 
        primary_key=True, 
        nullable=False,
        comment="Unique identifier for the workflow"
    )
    name = Column(String(255), nullable=False, comment="Workflow name")
    description = Column(Text, nullable=True, comment="Optional workflow description")
    owner_user_id = Column(String(128), nullable=False, comment="User who owns this workflow")
    project_id = Column(
        String(128), 
        ForeignKey("projects.project_id", ondelete="SET NULL"), 
        nullable=True,
        comment="Associated project ID"
    )
    status = Column(
        String(50), 
        nullable=False, 
        server_default=WorkflowStatus.DRAFT.value,
        comment="Workflow status: draft, active, archived"
    )
    created_at = Column(TIMESTAMP(timezone=True), nullable=False)
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False)
    
    # Relationships
    steps = relationship("WorkflowStep", back_populates="workflow", cascade="all, delete-orphan")
    project = relationship("Project", backref="workflows")
    
    @validates('status')
    def validate_status(self, key, status):
        """Validate that status is a valid WorkflowStatus enum value"""
        if isinstance(status, WorkflowStatus):
            return status.value
        elif isinstance(status, str):
            valid_values = [e.value for e in WorkflowStatus]
            if status not in valid_values:
                raise ValueError(f"Invalid status: {status}. Must be one of: {valid_values}")
            return status
        else:
            raise ValueError(f"Status must be WorkflowStatus enum or string, got {type(status)}")
    
    @property
    def status_enum(self) -> WorkflowStatus:
        """Get status as WorkflowStatus enum"""
        return WorkflowStatus(self.status)
    
    @status_enum.setter
    def status_enum(self, value: WorkflowStatus):
        """Set status using WorkflowStatus enum"""
        self.status = value.value
