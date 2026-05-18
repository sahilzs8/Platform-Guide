import os
import sys
from pathlib import Path
from dotenv import load_dotenv
from taskiq_redis import RedisAsyncResultBackend, RedisStreamBroker
from taskiq import SmartRetryMiddleware, TaskiqEvents

from app.services.logging_service import get_logger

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



