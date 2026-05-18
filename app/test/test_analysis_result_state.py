from app.agents.user_buddy.analysis_result_state import (
    get_last_sql_result_for_request,
    get_sql_outputs_for_request,
    store_last_sql_result_for_request,
)


def _build_sql_result(query_id: str, artifact_id: str, path: str, s3_key: str) -> dict:
    return {
        "status": "success",
        "sql_result": {
            "sql_query": f"select * from {query_id}",
            "result_path": path,
            "s3_key": s3_key,
            "sql_outputs": [
                {
                    "artifact_id": artifact_id,
                    "query_id": query_id,
                    "purpose": "final",
                    "filename": path.rsplit("/", 1)[-1],
                    "local_path": path,
                    "s3_key": s3_key,
                    "content_type": "text/csv",
                }
            ],
        },
        "output_files": [],
    }


def test_store_last_sql_result_aggregates_outputs_per_request():
    state = {}

    store_last_sql_result_for_request(
        state,
        "req-1",
        _build_sql_result("query_1", "artifact_1", "/tmp/query_1.csv", "s3/query_1.csv"),
    )
    store_last_sql_result_for_request(
        state,
        "req-1",
        _build_sql_result("query_2", "artifact_2", "/tmp/query_2.csv", "s3/query_2.csv"),
    )

    sql_outputs = get_sql_outputs_for_request(state, "req-1")
    assert len(sql_outputs) == 2
    assert [item["query_id"] for item in sql_outputs] == ["query_1", "query_2"]

    last_result = get_last_sql_result_for_request(state, "req-1")
    assert last_result is not None
    assert len(last_result["sql_result"]["sql_outputs"]) == 2
    assert len(last_result["output_files"]) == 2


def test_store_last_sql_result_falls_back_to_single_result_path():
    state = {}

    store_last_sql_result_for_request(
        state,
        "req-2",
        {
            "status": "success",
            "sql_result": {
                "sql_query": "select 1",
                "result_path": "/tmp/fallback.csv",
                "s3_key": "s3/fallback.csv",
                "result_summary": {
                    "row_count": 1,
                    "column_count": 1,
                    "columns": ["value"],
                },
            },
            "output_files": [],
        },
    )

    sql_outputs = get_sql_outputs_for_request(state, "req-2")
    assert len(sql_outputs) == 1
    assert sql_outputs[0]["filename"] == "fallback.csv"
    assert sql_outputs[0]["s3_key"] == "s3/fallback.csv"
