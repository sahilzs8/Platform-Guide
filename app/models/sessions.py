from sqlalchemy import Column, String, JSON, TIMESTAMP
from app.core.database import Base

class Session(Base):
    __tablename__ = "sessions"
    app_name = Column(String(128), primary_key=True)
    user_id = Column(String(128), primary_key=True)
    id = Column(String(128), primary_key=True)
    state = Column(JSON)
    create_time = Column(TIMESTAMP(timezone=True))
    update_time = Column(TIMESTAMP(timezone=True))
