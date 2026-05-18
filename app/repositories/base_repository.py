from typing import Generic, TypeVar, Type, List, Optional, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession, AsyncAttrs
from sqlalchemy import select, update, delete, func
from sqlalchemy.orm import DeclarativeBase
from app.core.database import transaction
from app.models.soft_delete_mixin import SoftDeleteMixin
from datetime import datetime

# Generic type for SQLAlchemy models
ModelType = TypeVar("ModelType", bound=DeclarativeBase)

# Tables to exclude from soft delete filtering (managed by Google ADK)
EXCLUDED_TABLES = {"app_states", "events", "sessions", "user_states"}

class BaseRepository(AsyncAttrs, Generic[ModelType]):
    def __init__(self, model: Type[ModelType]):
        self.model = model
    
    def _should_apply_soft_delete_filter(self) -> bool:
        """Check if soft delete filter should be applied to this model"""
        return (
            issubclass(self.model, SoftDeleteMixin) and
            getattr(self.model, '__tablename__', None) not in EXCLUDED_TABLES
        )
    
    def _apply_soft_delete_filter(self, stmt):
        """Apply soft delete filter to query if applicable"""
        if self._should_apply_soft_delete_filter():
            stmt = stmt.where(self.model.active_filter())
        return stmt

    @transaction
    async def create(self, opts: Dict[str, Any], db: AsyncSession) -> ModelType:
        """Create a new record"""
        data = opts.get("data", {})
        db_obj = self.model(**data)
        db.add(db_obj)
        await db.commit()
        await db.refresh(db_obj)
        return db_obj

    @transaction
    async def bulk_create(self, opts: Dict[str, Any], db: AsyncSession) -> List[ModelType]:
        """Create multiple records"""
        data_list = opts.get("data", [])
        db_objs = [self.model(**data) for data in data_list]
        db.add_all(db_objs)
        await db.commit()
        for obj in db_objs:
            await db.refresh(obj)
        return db_objs

    async def find_one(self, opts: Dict[str, Any], db: AsyncSession) -> Optional[ModelType]:
        """Find single record by options (excludes soft deleted)"""
        options = opts.get("options", {})
        
        stmt = select(self.model)
        
        # Apply soft delete filter
        stmt = self._apply_soft_delete_filter(stmt)
        
        # Apply filters
        filters = options.get("where", {})
        for key, value in filters.items():
            if hasattr(self.model, key):
                field = getattr(self.model, key)
                if isinstance(value, dict):
                    # Handle operators like "in"
                    for operator, operator_value in value.items():
                        if operator == "in":
                            stmt = stmt.where(field.in_(operator_value))
                        elif operator == "not_in":
                            stmt = stmt.where(~field.in_(operator_value))
                        elif operator == "like":
                            stmt = stmt.where(field.like(operator_value))
                        elif operator == "ilike":
                            stmt = stmt.where(field.ilike(operator_value))
                        elif operator == "gt":
                            stmt = stmt.where(field > operator_value)
                        elif operator == "gte":
                            stmt = stmt.where(field >= operator_value)
                        elif operator == "lt":
                            stmt = stmt.where(field < operator_value)
                        elif operator == "lte":
                            stmt = stmt.where(field <= operator_value)
                        elif operator == "ne":
                            stmt = stmt.where(field != operator_value)
                else:
                    # Direct equality comparison
                    stmt = stmt.where(field == value)
        
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    async def find_all(self, opts: Dict[str, Any], db: AsyncSession) -> List[ModelType]:
        """Find all records with optional filters and pagination (excludes soft deleted)"""
        options = opts.get("options", {})
        
        stmt = select(self.model)
        
        # Apply soft delete filter
        stmt = self._apply_soft_delete_filter(stmt)
        
        # Apply filters
        filters = options.get("where", {})
        for key, value in filters.items():
            if hasattr(self.model, key):
                field = getattr(self.model, key)
                if isinstance(value, dict):
                    # Handle operators like "in"
                    for operator, operator_value in value.items():
                        if operator == "in":
                            stmt = stmt.where(field.in_(operator_value))
                        elif operator == "not_in":
                            stmt = stmt.where(~field.in_(operator_value))
                        elif operator == "like":
                            stmt = stmt.where(field.like(operator_value))
                        elif operator == "ilike":
                            stmt = stmt.where(field.ilike(operator_value))
                        elif operator == "gt":
                            stmt = stmt.where(field > operator_value)
                        elif operator == "gte":
                            stmt = stmt.where(field >= operator_value)
                        elif operator == "lt":
                            stmt = stmt.where(field < operator_value)
                        elif operator == "lte":
                            stmt = stmt.where(field <= operator_value)
                        elif operator == "ne":
                            stmt = stmt.where(field != operator_value)
                else:
                    # Direct equality comparison
                    stmt = stmt.where(field == value)
        
        # Apply pagination
        offset = options.get("offset", 0)
        limit = options.get("limit", 100)
        stmt = stmt.offset(offset).limit(limit)
        
        # Apply ordering
        order_by = options.get("order_by")
        if order_by:
            for order in order_by:
                if hasattr(self.model, order["field"]):
                    field = getattr(self.model, order["field"])
                    if order.get("direction", "asc").lower() == "desc":
                        stmt = stmt.order_by(field.desc())
                    else:
                        stmt = stmt.order_by(field)
        
        result = await db.execute(stmt)
        return result.scalars().all()

    @transaction
    async def update(self, opts: Dict[str, Any], db: AsyncSession) -> int:
        """Update multiple records"""
        data = opts.get("data", {})
        options = opts.get("options", {})
        filters = options.get("where", {})
        
        # Automatically set updated_at if the model has this column and it's not explicitly provided
        if hasattr(self.model, 'updated_at') and 'updated_at' not in data:
            data['updated_at'] = datetime.utcnow()
        
        stmt = update(self.model).values(**data)
        
        # Apply filters
        for key, value in filters.items():
            if hasattr(self.model, key):
                stmt = stmt.where(getattr(self.model, key) == value)
        
        result = await db.execute(stmt)
        await db.commit()
        return result.rowcount

    @transaction
    async def destroy(self, opts: Dict[str, Any], db: AsyncSession) -> int:
        """Delete multiple records (soft delete for models with SoftDeleteMixin)"""
        options = opts.get("options", {})
        filters = options.get("where", {})
        
        if self._should_apply_soft_delete_filter():
            # Soft delete: Update deleted_at timestamp
            stmt = update(self.model).values(deleted_at=datetime.utcnow())
            
            # Only update active records
            stmt = stmt.where(self.model.active_filter())
        else:
            # Hard delete for models without SoftDeleteMixin
            stmt = delete(self.model)
        
        # Apply filters
        for key, value in filters.items():
            if hasattr(self.model, key):
                stmt = stmt.where(getattr(self.model, key) == value)
        
        result = await db.execute(stmt)
        await db.commit()
        return result.rowcount

    async def count(self, opts: Dict[str, Any], db: AsyncSession) -> int:
        """Count records with optional filters (excludes soft deleted)"""
        options = opts.get("options", {})
        
        stmt = select(func.count()).select_from(self.model)
        
        # Apply soft delete filter
        if self._should_apply_soft_delete_filter():
            stmt = stmt.where(self.model.active_filter())
        
        # Apply filters
        filters = options.get("where", {})
        for key, value in filters.items():
            if hasattr(self.model, key):
                field = getattr(self.model, key)
                if isinstance(value, dict):
                    # Handle operators like "in"
                    for operator, operator_value in value.items():
                        if operator == "in":
                            stmt = stmt.where(field.in_(operator_value))
                        elif operator == "not_in":
                            stmt = stmt.where(~field.in_(operator_value))
                        elif operator == "like":
                            stmt = stmt.where(field.like(operator_value))
                        elif operator == "ilike":
                            stmt = stmt.where(field.ilike(operator_value))
                        elif operator == "gt":
                            stmt = stmt.where(field > operator_value)
                        elif operator == "gte":
                            stmt = stmt.where(field >= operator_value)
                        elif operator == "lt":
                            stmt = stmt.where(field < operator_value)
                        elif operator == "lte":
                            stmt = stmt.where(field <= operator_value)
                        elif operator == "ne":
                            stmt = stmt.where(field != operator_value)
                else:
                    # Direct equality comparison
                    stmt = stmt.where(field == value)
        
        result = await db.execute(stmt)
        return result.scalar()

    @transaction
    async def exists(self, opts: Dict[str, Any], db: AsyncSession) -> bool:
        """Check if record exists (excludes soft deleted)"""
        count = await self.count(opts, db)
        return count > 0

 