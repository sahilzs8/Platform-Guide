from types import SimpleNamespace

import pytest

import app.agents.user_buddy.main as user_buddy_main_module
from app.agents.user_buddy.main import UserBuddyRunner


@pytest.mark.asyncio
async def test_user_buddy_runner_overrides_model_analysis_result_with_scoped_sql_state(monkeypatch):
    monkeypatch.setattr(user_buddy_main_module, "get_user_buddy_agent", lambda: object())

    runner = UserBuddyRunner(user_id="user-1", project_id="project-1")

    async def fake_run_agent(input_data, session_id):
        assert session_id == "project-1"
        return (
            '{"message_to_user":"Analysis complete","status":"success",'
            '"analysis_result":{"sql_result":{"sql_query":"SELECT wrong"}}}'
        )

    scoped_sql_result = {
        "status": "success",
        "sql_result": {
            "sql_query": "SELECT correct",
            "result_path": "/tmp/correct.csv",
            "sql_outputs": [],
        },
    }
    session_state = {
        "request_message_id": "req-1",
        "_last_sql_result_by_request": {"req-1": scoped_sql_result},
    }

    async def fake_get_or_create_session(user_id, session_id):
        assert user_id == "user-1"
        assert session_id == "project-1"
        return SimpleNamespace(state=session_state)

    monkeypatch.setattr(runner, "run_agent", fake_run_agent)
    monkeypatch.setattr(runner, "get_or_create_session", fake_get_or_create_session)

    response = await runner.user_buddy({"user_request": "analyze"}, "ignored")

    assert response is not None
    assert response.agent_response.message_to_user == "Analysis complete"
    assert response.agent_response.analysis_result["sql_result"]["sql_query"] == "SELECT correct"
    assert response.agent_response.analysis_result["sql_result"]["result_path"] == "/tmp/correct.csv"


@pytest.mark.asyncio
async def test_user_buddy_runner_parse_failure_uses_clean_fallback_and_attaches_sql_state(monkeypatch):
    monkeypatch.setattr(user_buddy_main_module, "get_user_buddy_agent", lambda: object())

    runner = UserBuddyRunner(user_id="user-2", project_id="project-2")

    async def fake_run_agent(input_data, session_id):
        assert session_id == "project-2"
        return (
            '{"message_to_user":"Comprehensive Financial Analysis Complete","status":"success",'
            '"analysis_result":{"sql_result":{"sql_query":"SELECT * FROM huge_payload"'
        )

    scoped_sql_result = {
        "status": "success",
        "sql_result": {
            "sql_query": "SELECT correct",
            "result_path": "/tmp/final.csv",
            "sql_outputs": [],
        },
    }
    session_state = {
        "request_message_id": "req-2",
        "_last_sql_result_by_request": {"req-2": scoped_sql_result},
    }

    async def fake_get_or_create_session(user_id, session_id):
        assert user_id == "user-2"
        assert session_id == "project-2"
        return SimpleNamespace(state=session_state)

    monkeypatch.setattr(runner, "run_agent", fake_run_agent)
    monkeypatch.setattr(runner, "get_or_create_session", fake_get_or_create_session)

    response = await runner.user_buddy({"user_request": "analyze"}, "ignored")

    assert response is not None
    assert response.agent_response.message_to_user == (
        "I completed the work, but had trouble formatting the response. "
        "The structured result is attached below."
    )
    assert response.agent_response.analysis_result["sql_result"]["sql_query"] == "SELECT correct"
    assert "huge_payload" not in response.agent_response.message_to_user
