# https://www.comet.com/docs/opik/integrations/adk/
import logging
import os

from opik import configure
from opik.integrations.adk import OpikTracer
from app.utils.opik_anthropic_adapter import AnthropicAwareOpikTracer
from app.utils.opik_openai_adapter import OpenAIAwareOpikTracer
from dotenv import load_dotenv

load_dotenv()

# Use the experimental recursive tracking feature to instrument all agents at once
# from opik.integrations.adk import track_adk_agent_recursive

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
        # "environment": "development",
        # "model": "gpt-4o",
        "framework": "google-adk",
        # "example": "basic",
    },
    # project_name="adk-basic-demo",
)


hybrid_tracer_header_identifier = OpenAIAwareOpikTracer(
    name="header-identifier-trace",
    tags=["header-identifier", "trace"],
    metadata={
        "framework": "google-adk",
    },
)

hybrid_tracer_derived_column_agent = OpenAIAwareOpikTracer(
    name="derived-column-trace",
    tags=["derived-column", "trace"],
    metadata={
        "framework": "google-adk",
    },
)

hybrid_tracer_recon_agent = OpenAIAwareOpikTracer(
    name="recon-trace",
    tags=["recon", "trace"],
    metadata={
        "framework": "google-adk",
    },
)

hybrid_tracer_sql_agent = AnthropicAwareOpikTracer(
    name="sql-trace",
    tags=["sql", "trace"],
    metadata={
        "framework": "google-adk",
    },
)

hybrid_tracer_schema_identifier = OpenAIAwareOpikTracer(
    name="schema-identifier-trace",
    tags=["schema-identifier", "trace"],
    metadata={
        "framework": "google-adk",
    },
)

hybrid_tracer_governance = OpenAIAwareOpikTracer(
    name="governance-trace",
    tags=["governance", "trace"],
    metadata={
        "framework": "google-adk",
        "agent": "governance",
    },
)