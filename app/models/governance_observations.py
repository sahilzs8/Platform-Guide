"""SQLAlchemy model for governance observations.

Persists governance observations for analysis, reporting,
and audit trail purposes.
"""

from sqlalchemy import Column, String, Integer, JSON, TIMESTAMP, Boolean, Index
from app.core.database import Base


class GovernanceObservationModel(Base):
    """Database model for governance observations."""
    
    __tablename__ = "governance_observations"
    
    id = Column(String(128), primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    chat_id = Column(Integer, nullable=False, index=True)
    session_id = Column(String(128), index=True)
    agent_name = Column(String(128), nullable=False)
    
    # JSON columns for flexible storage
    detected_labels = Column(JSON, nullable=False, default=list)
    source_messages = Column(JSON, default=list)
    
    # User notification fields (preserved from existing functionality)
    should_notify_user = Column(Boolean, default=False)
    user_notification = Column(String(2048), nullable=True)
    
    created_at = Column(TIMESTAMP(timezone=True), nullable=False)
    
    __table_args__ = (
        Index("ix_gov_obs_user_chat", "user_id", "chat_id"),
        Index("ix_gov_obs_session", "session_id"),
        Index("ix_gov_obs_created", "created_at"),
    )
