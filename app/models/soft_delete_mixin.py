from datetime import datetime
from sqlalchemy import Column, TIMESTAMP


class SoftDeleteMixin:
    """
    Simple mixin for soft delete functionality using deleted_at timestamp.
    NULL = active record, datetime = soft deleted
    """
    
    deleted_at = Column(
        TIMESTAMP(timezone=True), 
        nullable=True, 
        comment="Timestamp when record was soft deleted. NULL = active"
    )
    
    def soft_delete(self):
        """Mark record as soft deleted"""
        self.deleted_at = datetime.utcnow()
    
    @classmethod
    def active_filter(cls):
        """SQLAlchemy filter for active records"""
        return cls.deleted_at.is_(None) 