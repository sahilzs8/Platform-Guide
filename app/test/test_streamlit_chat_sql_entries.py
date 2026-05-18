from streamlit_app.components.chat import (
    _collect_sql_result_entries,
    _normalize_analysis_result,
)


def test_collect_sql_result_entries_prefers_multi_output_fields():
    analysis_result = _normalize_analysis_result(
        {
            "sql_query": "SELECT 1",
            "sql_result_path": "/tmp/primary.csv",
            "queries_executed": [
                {
                    "query_id": "q1",
                    "sub_question": "Overall summary",
                    "sql_query": "SELECT 1",
                    "result_path": "/tmp/overall.csv",
                    "row_count": 1,
                    "column_count": 2,
                },
                {
                    "query_id": "q2",
                    "sub_question": "Breakdown",
                    "sql_query": "SELECT 2",
                    "result_path": "/tmp/breakdown.csv",
                    "row_count": 5,
                    "column_count": 3,
                },
            ],
            "sql_outputs": [
                {
                    "query_id": "q1",
                    "filename": "overall.csv",
                    "local_path": "/tmp/overall.csv",
                },
                {
                    "query_id": "q2",
                    "filename": "breakdown.csv",
                    "local_path": "/tmp/breakdown.csv",
                },
            ],
        }
    )

    entries = _collect_sql_result_entries(analysis_result)

    assert len(entries) == 2
    assert entries[0]["query_id"] == "q1"
    assert entries[0]["result_path"] == "/tmp/overall.csv"
    assert entries[1]["query_id"] == "q2"
    assert entries[1]["result_path"] == "/tmp/breakdown.csv"


def test_collect_sql_result_entries_falls_back_to_legacy_single_result():
    analysis_result = _normalize_analysis_result(
        {
            "sql_query": "SELECT total FROM summary",
            "sql_result_path": "/tmp/summary.csv",
            "sql_result_summary": {
                "row_count": 1,
                "column_count": 1,
                "columns": ["total"],
            },
        }
    )

    entries = _collect_sql_result_entries(analysis_result)

    assert len(entries) == 1
    assert entries[0]["sql_query"] == "SELECT total FROM summary"
    assert entries[0]["result_path"] == "/tmp/summary.csv"
    assert entries[0]["row_count"] == 1
