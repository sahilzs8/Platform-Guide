from sqlalchemy import Column, String, Text, TIMESTAMP
from sqlalchemy.orm import relationship
from app.core.database import Base

class Project(Base):
    __tablename__ = "projects"
    project_id = Column(String(128), primary_key=True)
    user_id = Column(String(128), nullable=False)
    project_name = Column(String(255), nullable=False)
    description = Column(Text)
    status = Column(String(50), nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False)
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False)

    files = relationship("File", back_populates="project")
