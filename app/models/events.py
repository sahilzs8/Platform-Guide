from sqlalchemy import Column, String, JSON, TIMESTAMP, Boolean, Text, LargeBinary
from app.core.database import Base

class Event(Base):
    __tablename__ = "events"
    id = Column(String(128), primary_key=True)
    app_name = Column(String(128))
    user_id = Column(String(128))
    session_id = Column(String(128))
    invocation_id = Column(String(256))
    author = Column(String(256))
    branch = Column(String(256))
    timestamp = Column(TIMESTAMP(timezone=True))
    content = Column(JSON)
    actions = Column(LargeBinary)
    long_running_tool_ids_json = Column(Text)
    grounding_metadata = Column(JSON)
    partial = Column(Boolean)
    turn_complete = Column(Boolean)
    error_code = Column(String(256))
    error_message = Column(String(1024))
    interrupted = Column(Boolean)
