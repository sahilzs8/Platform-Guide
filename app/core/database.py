import gc
import os
from contextlib import asynccontextmanager
from functools import wraps
from urllib.parse import quote
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from dotenv import load_dotenv 
from google.adk.sessions import DatabaseSessionService 

# Load environment variables from .env file if present
load_dotenv()

DATABASE_HOST = os.environ.get("DATABASE_HOST", "localhost")
DATABASE_PORT = os.environ.get("DATABASE_PORT", "5432")
DATABASE_NAME = os.environ.get("DATABASE", "mydb")
DATABASE_USER = os.environ.get("DATABASE_USER_NAME", "user")
DATABASE_PASSWORD = os.environ.get("DATABASE_PASSWORD", "password")
DATABASE_LOGGING = os.environ.get("DATABASE_LOGGING", "false").lower() == "true"

POOL_MAX = int(os.environ.get("DATABASE_CONNECTION_POOL_MAX", 10))
POOL_IDLE = int(os.environ.get("DATABASE_CONNECTION_POOL_IDLE_TIMEOUT", 60))
POOL_OVERFLOW = int(os.environ.get("DATABASE_CONNECTION_POOL_OVERFLOW", 0))

engine = None
SessionLocal = None
Base = declarative_base()

# Singleton instance for agent session service
_agent_session_service = None


def get_postgres_url():
    """Build PostgreSQL connection URL with proper URL encoding"""
    username = quote(DATABASE_USER)
    password = quote(DATABASE_PASSWORD)
    host = quote(DATABASE_HOST)
    port = quote(str(DATABASE_PORT))
    database = quote(DATABASE_NAME)
    
    if not password or password == "":
        return f"postgresql+psycopg2://{username}@{host}:{port}/{database}"
    return f"postgresql+psycopg2://{username}:{password}@{host}:{port}/{database}"


def get_postgres_url_async():
    """Build async PostgreSQL connection URL with proper URL encoding"""
    username = quote(DATABASE_USER)
    password = quote(DATABASE_PASSWORD)
    host = quote(DATABASE_HOST)
    port = quote(str(DATABASE_PORT))
    database = quote(DATABASE_NAME)
    
    if not password or password == "":
        return f"postgresql+asyncpg://{username}@{host}:{port}/{database}"
    return f"postgresql+asyncpg://{username}:{password}@{host}:{port}/{database}"


def initialize_postgres_engine():
    """Initialize the async PostgreSQL engine"""
    global engine
    engine = create_async_engine(
        url=get_postgres_url_async(),
        echo=DATABASE_LOGGING,
        pool_pre_ping=True,
        pool_size=POOL_MAX,
        max_overflow=POOL_OVERFLOW,  # Configurable overflow connections
        pool_recycle=POOL_IDLE,
        pool_use_lifo=True,
    )
    return engine


def initialize_postgres_session(postgres_engine):
    """Initialize the async session maker"""
    global SessionLocal
    SessionLocal = sessionmaker(
        autocommit=False, 
        autoflush=False, 
        bind=postgres_engine, 
        class_=AsyncSession
    )
    return SessionLocal


async def cleanup_postgres_session():
    """Clean up database connections and sessions"""
    global SessionLocal, Base, engine, _agent_session_service
    if SessionLocal is not None:
        SessionLocal.close_all()
        SessionLocal = None
    if engine is not None:
        await engine.dispose()
        engine = None
    if Base is not None:
        Base = None
    # Reset singleton instance
    _agent_session_service = None
    gc.collect()


@asynccontextmanager
async def get_db():
    """Async context manager for database sessions"""
    async with SessionLocal() as session:
        yield session


def transaction(func):
    """Decorator for easy transaction handling"""
    @wraps(func)
    async def wrapper(*args, db=None, **kwargs):
        if db is None:
            async with get_db() as db:
                try:
                    return await func(*args, db=db, **kwargs)
                except Exception as e:
                    await db.rollback()
                    raise e
        else:
            # Check if db is already in positional arguments to avoid conflicts
            import inspect
            sig = inspect.signature(func)
            param_names = list(sig.parameters.keys())
            
            # If db is already a positional argument, don't add it as keyword
            if 'db' in param_names and len(args) > param_names.index('db'):
                return await func(*args, **kwargs)
            else:
                return await func(*args, db=db, **kwargs)
    
    return wrapper


def get_agent_session_service():
    """
    Get or create a singleton instance of DatabaseSessionService for agents.
    This ensures all agents share the same session service instance.
    """
    global _agent_session_service
    
    if _agent_session_service is None:
        db_url = get_postgres_url_async()
        print(f"Creating singleton agent session service: {db_url}")
        _agent_session_service = DatabaseSessionService(db_url=db_url)
    
    return _agent_session_service
    
# Initialize engine and session on module import
initialize_postgres_engine()
initialize_postgres_session(engine)