from sqlalchemy import Column, String, TIMESTAMP, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship,validates
from app.core.database import Base
from app.models.soft_delete_mixin import SoftDeleteMixin
from app.enums.recon_status import ReconStatus
import sqlalchemy as sa


class ReconciliationJob(Base, SoftDeleteMixin):
    __tablename__ = "reconciliation_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, nullable=False)
    job_name = Column(String(255), nullable=False, comment="A user-defined name for this reconciliation run")
    recon_config_id = Column(UUID(as_uuid=True), ForeignKey("recon_configurations.id"), nullable=False, comment="Reference to the immutable configuration")
    file_id_1 = Column(UUID(as_uuid=True), ForeignKey("files.id"), nullable=False, comment="Reference to the first file for comparison")
    file_id_2 = Column(UUID(as_uuid=True), ForeignKey("files.id"), nullable=False, comment="Reference to the second file for comparison")
    status = Column(String(30), nullable=False, server_default=sa.text("'recon_pending'"), comment="recon_pending, recon_intiated, recon_inprogress, recon_failed, recon_completed, recon_aborted")
    detailed_report_path = Column(String(2048), comment="Path to detailed reconciliation report")
    summary_report_path = Column(String(2048), comment="Path to summary reconciliation report")
    summary_metrics = Column(JSONB, comment="JSON containing reconciliation metrics like match_count, mismatch_count, etc.")
    error_message = Column(String, comment="Error details if reconciliation failed")
    user_id = Column(String(128), nullable=False)
    group_level_id = Column(String(128), nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"))
    updated_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), onupdate=sa.text("CURRENT_TIMESTAMP"))
    deleted_at = Column(TIMESTAMP(timezone=True), comment="Soft delete timestamp, null if not deleted")

    # Relationships
    recon_configuration = relationship("ReconConfiguration", back_populates="reconciliation_jobs")
    file1 = relationship("File", foreign_keys=[file_id_1], backref="reconciliation_jobs_as_file1")
    file2 = relationship("File", foreign_keys=[file_id_2], backref="reconciliation_jobs_as_file2")

    @validates('status')
    def validate_status(self, key, status):
        """Validate that status is a valid ReconStatus enum value"""
        if isinstance(status, ReconStatus):
            return status.value
        elif isinstance(status, str):
            # Validate that the string is a valid enum value
            valid_values = [e.value for e in ReconStatus]
            if status not in valid_values:
                raise ValueError(f"Invalid status: {status}. Must be one of: {valid_values}")
            return status
        else:
            raise ValueError(f"Status must be ReconStatus enum or string, got {type(status)}")

    @property
    def status_enum(self) -> ReconStatus:
        """Get status as ReconStatus enum"""
        return ReconStatus(self.status)

    @status_enum.setter
    def status_enum(self, value: ReconStatus):
        """Set status using ReconStatus enum"""
        self.status = value.value
