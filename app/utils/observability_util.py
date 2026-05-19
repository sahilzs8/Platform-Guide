# https://www.comet.com/docs/opik/integrations/adk/
import logging
import os

from opik import configure
from app.utils.opik_anthropic_adapter import AnthropicAwareOpikTracer
from dotenv import load_dotenv

load_dotenv()

LOGGER = logging.getLogger(__name__)
DEFAULT_OPIK_URL = "http://localhost:5173"

opik_url = os.getenv("OPIK_URL", DEFAULT_OPIK_URL).rstrip("/")
if "OPIK_URL" in os.environ:
    LOGGER.info("Configuring Opik SDK using OPIK_URL=%s", opik_url)
else:
    LOGGER.warning(
        "Configuring Opik SDK without OPIK_URL; defaulting to %s", opik_url
    )

try:
    configure(use_local=True, url=opik_url)
except Exception as _opik_cfg_err:
    LOGGER.warning("Opik configuration failed (tracing disabled): %s", _opik_cfg_err)

hybrid_tracer_user_buddy = AnthropicAwareOpikTracer(
    name="user-buddy-trace",
    tags=["user_buddy", "trace"],
    metadata={
        "framework": "google-adk",
    },
)
