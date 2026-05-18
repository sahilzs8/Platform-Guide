from sqlalchemy import Column, String, TIMESTAMP, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.models.soft_delete_mixin import SoftDeleteMixin
import sqlalchemy as sa


class Configuration(Base, SoftDeleteMixin):
    __tablename__ = "configurations"
    
    id = Column(UUID(as_uuid=True), primary_key=True, nullable=False, comment="Unique identifier for the configuration")
    file_id = Column(UUID(as_uuid=True), ForeignKey("files.id"), nullable=False, comment="Reference to the file this configuration belongs to")
    config_type = Column(String(50), nullable=False, comment="Type of configuration stored, e.g., schema_detection, transformation_rules, column_mappings")
    config_data = Column(JSONB, nullable=False, comment="Stores configuration data for the specific type, e.g., transformation rules or mapping logic")
    created_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"))
    updated_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"))
    
    # Relationship to File model
    file = relationship("File", back_populates="configurations") 