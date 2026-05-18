from sqlalchemy import Column, String, Text, TIMESTAMP, BigInteger, Integer, Boolean
from app.core.database import Base
import sqlalchemy as sa


class GroupLevelToSchemaMapping(Base):
    __tablename__ = "group_level_to_schema_mappings"

    id = Column(BigInteger, primary_key=True, autoincrement=True, nullable=False)
    metabase_db_id = Column(Integer, nullable=False, unique=True)
    group_level_id = Column(Integer, nullable=False, index=True)
    schema_name = Column(String, nullable=False)
    is_active = Column(Boolean, nullable=False, server_default=sa.text("true"))
    created_at = Column(TIMESTAMP(timezone=True), nullable=True)
    deleted_at = Column(TIMESTAMP(timezone=True), nullable=True, server_default=sa.text("NULL"))
    metadata_text = Column("metadata", Text, nullable=True)
