from sqlalchemy import Column, String, JSON, TIMESTAMP
from app.core.database import Base

class UserState(Base):
    __tablename__ = "user_states"
    app_name = Column(String(128), primary_key=True)
    user_id = Column(String(128), primary_key=True)
    state = Column(JSON)
    update_time = Column(TIMESTAMP(timezone=True))
