import os
import sys
from pathlib import Path
from dotenv import load_dotenv
from taskiq_redis import RedisAsyncResultBackend, RedisStreamBroker
from taskiq import SmartRetryMiddleware, TaskiqEvents

from app.agents.governance_agent.storage import close_governance_stores
from app.services.hindsight_service import HindsightService
from app.services.logging_service import get_logger
from app.services.memory_service import MemoryService

app_dir = Path(__file__).parent.parent
project_root = app_dir.parent

for path in [str(app_dir), str(project_root)]:
    if path not in sys.path:
        sys.path.insert(0, path)

load_dotenv()
logger = get_logger(__name__)

REDIS_HOST = os.environ.get("REDIS_HOST", "localhost")
REDIS_PORT = os.environ.get("REDIS_PORT", "6379")
REDIS_DB = os.environ.get("REDIS_DB", "0")
REDIS_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}"

result_backend = RedisAsyncResultBackend(
    redis_url=REDIS_URL,
)

taskiq_broker = RedisStreamBroker(REDIS_URL).with_result_backend(
    result_backend
).with_middlewares(
    SmartRetryMiddleware(
        default_retry_count=3,
        default_delay=10,
        use_jitter=True,
        use_delay_exponent=True,
        max_delay_exponent=30
    ),
)


@taskiq_broker.on_event(TaskiqEvents.WORKER_SHUTDOWN, TaskiqEvents.CLIENT_SHUTDOWN)
async def _close_hindsight_on_worker_shutdown(_state) -> None:
    """Close singleton Hindsight client when Taskiq worker/client shuts down."""
    try:
        await HindsightService().aclose()
    except Exception as e:
        logger.warning("[Taskiq] Failed to close Hindsight service during shutdown: %s", e)

    try:
        await close_governance_stores()
    except Exception as e:
        logger.warning("[Taskiq] Failed to close governance stores during shutdown: %s", e)

    try:
        MemoryService.close_all()
    except Exception as e:
        logger.warning("[Taskiq] Failed to close memory services during shutdown: %s", e)

try:
    import app.tasks.memory_storage_tasks
    import app.tasks.summary_generation_tasks
    import app.tasks.governance_tasks

    print("✅ Task modules imported successfully:")
    print("   - Memory storage tasks")
    print("   - Summary generation tasks")
    print("   - Governance processing tasks")

except ImportError as e:
    print(f"⚠️  Warning: Could not import task module: {e}")

