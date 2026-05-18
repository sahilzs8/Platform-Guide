"""Evals model for shared beta recon (and other) test cases."""

from sqlalchemy import Column, String, Text, Boolean, TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID, JSONB
import sqlalchemy as sa

from app.core.database import Base


class Eval(Base):
    __tablename__ = "evals"

    eval_id = Column(String(64), primary_key=True, nullable=False)
    file_name = Column(String(256), nullable=True)
    project_id = Column(String(128), nullable=False)
    user_id = Column(String(128), nullable=False)
    file_id_1 = Column(UUID(as_uuid=True), nullable=False)
    file_id_2 = Column(UUID(as_uuid=True), nullable=False)
    user_msg = Column(Text(), nullable=False)
    expected_output = Column(Text(), nullable=True)
    metrics = Column(JSONB, nullable=True)  # list of strings
    context = Column(JSONB, nullable=True)  # list of strings
    ground_truth_sql = Column(Text(), nullable=True)
    ground_truth_schema_config_file_1 = Column(Text(), nullable=True)
    ground_truth_schema_config_file_2 = Column(Text(), nullable=True)
    is_active = Column(Boolean(), server_default=sa.true(), nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"))
    updated_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"))
