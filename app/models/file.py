from sqlalchemy import Column, String, TIMESTAMP, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import validates, relationship
from app.core.database import Base
from app.models.soft_delete_mixin import SoftDeleteMixin
import sqlalchemy as sa
from app.enums import FileStatus

class File(Base, SoftDeleteMixin):
    __tablename__ = "files"
    id = Column(UUID(as_uuid=True), primary_key=True, nullable=False, comment="Unique identifier for the file")
    user_id = Column(String(128), nullable=False)
    project_id = Column(String(128), ForeignKey("projects.project_id", ondelete="SET NULL"), nullable=True)
    group_id = Column(String(128), nullable=False) 
    group_level_id = Column(String(128), nullable=False)
    original_filename = Column(String(255), nullable=False)
    storage_path = Column(String(2048), nullable=False, comment="S3 path to the raw, original uploaded file")
    sampled_data_path = Column(String(2048), comment="S3 path to the processed, clean DataFrame (e.g., in Parquet format)")
    file_metadata = Column(JSONB, nullable=True, comment="Additional metadata about the file (file size, type, processing info, etc.)")
    file_label = Column(String(100), comment="User-defined alias for the file")
    status = Column(String(50), nullable=False, server_default=FileStatus.UPLOAD_INITIATED.value)
    created_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"))
    updated_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"))

    # Relationships
    configurations = relationship("Configuration", back_populates="file")
    project = relationship("Project", back_populates="files")

    @validates('status')
    def validate_status(self, key, status):
        """Validate that status is a valid FileStatus enum value"""
        if isinstance(status, FileStatus):
            return status.value
        elif isinstance(status, str):
            # Validate that the string is a valid enum value
            valid_values = [e.value for e in FileStatus]
            if status not in valid_values:
                raise ValueError(f"Invalid status: {status}. Must be one of: {valid_values}")
            return status
        else:
            raise ValueError(f"Status must be FileStatus enum or string, got {type(status)}")

    @property
    def status_enum(self) -> FileStatus:
        """Get status as FileStatus enum"""
        return FileStatus(self.status)

    @status_enum.setter
    def status_enum(self, value: FileStatus):
        """Set status using FileStatus enum"""
        self.status = value.value