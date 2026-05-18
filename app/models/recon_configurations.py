from sqlalchemy import Column, String, TIMESTAMP, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.models.soft_delete_mixin import SoftDeleteMixin
import sqlalchemy as sa


class ReconConfiguration(Base, SoftDeleteMixin):
    __tablename__ = "recon_configurations"

    id = Column(UUID(as_uuid=True), primary_key=True, nullable=False)
    config_name = Column(String(255), nullable=False, comment="User-friendly name for this configuration")
    config_data = Column(JSONB, nullable=False, comment="Complete configuration as JSON")
    sample_file_id_1 = Column(UUID(as_uuid=True), ForeignKey("files.id"), nullable=False, comment="Reference to the first file used to create this config")
    sample_file_id_2 = Column(UUID(as_uuid=True), ForeignKey("files.id"), nullable=False, comment="Reference to the second file used to create this config")
    status = Column(String(30), nullable=False, server_default=sa.text("'draft'"), comment="draft, finalized, under_review, rejected")
    created_by = Column(String(255), comment="User who created this configuration")
    created_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"))
    updated_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), onupdate=sa.text("CURRENT_TIMESTAMP"))
    deleted_at = Column(TIMESTAMP(timezone=True), comment="Soft delete timestamp, null if not deleted")

    # Relationships
    sample_file1 = relationship("File", foreign_keys=[sample_file_id_1], backref="recon_configs_as_sample_file1")
    sample_file2 = relationship("File", foreign_keys=[sample_file_id_2], backref="recon_configs_as_sample_file2")
    reconciliation_jobs = relationship("ReconciliationJob", back_populates="recon_configuration") 