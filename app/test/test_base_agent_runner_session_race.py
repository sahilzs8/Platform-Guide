from types import SimpleNamespace

import pytest

from app.agents.base.base_agent_runner import BaseAgentRunner


class DummyRunner(BaseAgentRunner):
    @property
    def agent(self):
        return object()

    async def prepare_user_input(self, input_data):
        return []


class RaceySessionService:
    def __init__(self):
        self.created = False

    async def get_session(self, app_name, user_id, session_id):
        if self.created:
            return SimpleNamespace(id=session_id, app_name=app_name, user_id=user_id)
        return None

    async def create_session(self, app_name, user_id, session_id):
        self.created = True
        raise RuntimeError("duplicate key value violates unique constraint \"sessions_pkey\"")


@pytest.mark.asyncio
async def test_get_or_create_session_recovers_from_concurrent_create_race():
    runner = DummyRunner(app_name="SQL Agent", user_id="user-1", enable_tool_rate_limiting=False)
    runner._session_service = RaceySessionService()

    session = await runner.get_or_create_session("user-1", "project-1")

    assert session is not None
    assert session.id == "project-1"
    assert session.user_id == "user-1"
