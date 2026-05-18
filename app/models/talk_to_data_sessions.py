from sqlalchemy import Column, String, TIMESTAMP
from sqlalchemy.dialects.postgresql import JSONB
import sqlalchemy as sa
from app.core.database import Base


class TalkToDataSession(Base):
    __tablename__ = "talk_to_data_sessions"

    session_id = Column(String(255), primary_key=True, nullable=False, comment="Incremental mode session identifier")
    user_id = Column(String(128), nullable=False, comment="Owner of the incremental session")
    project_id = Column(String(128), sa.ForeignKey("projects.project_id", ondelete="SET NULL"), nullable=True)
    state = Column(JSONB, nullable=False, comment="Serialized TalkToDataState")
    status = Column(String(30), nullable=False, server_default=sa.text("'active'"), comment="active/completed/aborted")
    created_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"))
    updated_at = Column(TIMESTAMP(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), onupdate=sa.text("CURRENT_TIMESTAMP"))
