from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db as get_db_context, transaction


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Async database session dependency for FastAPI"""
    async with get_db_context() as session:
        yield session


# Export the transaction decorator for easy use
__all__ = ["get_db", "transaction"]

