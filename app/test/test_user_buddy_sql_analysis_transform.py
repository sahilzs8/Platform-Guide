from app.agents.user_buddy.user_buddy_master_tool import (
    _transform_sql_result_to_analysis_format,
)


def test_transform_sql_result_to_analysis_format_preserves_multiple_outputs():
    raw_response = {
        "status": "success",
        "message": "SQL execution completed",
        "sql_result": {
            "sql_query": "SELECT SUM(amount) AS total_amount FROM txns",
            "result_path": "/tmp/overall_summary.csv",
            "primary_result_path": "/tmp/overall_summary.csv",
            "result_summary": {
                "row_count": 1,
                "column_count": 2,
                "columns": ["metric", "value"],
                "sample_rows": '[{"metric": "total_amount", "value": 120.0}]',
            },
            "s3_key": "sql/final/overall_summary.csv",
            "comment_to_user": "Computed the requested financial summary.",
            "explanation": "Overall totals and transaction-type breakdown were generated.",
            "queries_executed": [
                {
                    "sub_question": "Overall financial summary",
                    "sql_query": "SELECT SUM(amount) AS total_amount FROM txns",
                    "query_id": "q1",
                    "insight": "Activation, reload, redemption, expired value, and net liability were aggregated.",
                },
                {
                    "sub_question": "Breakdown by transaction type",
                    "sql_query": "SELECT transaction_type, SUM(amount) FROM txns GROUP BY 1",
                    "query_id": "q2",
                    "insight": "Each transaction type was summarized separately.",
                },
            ],
            "sql_outputs": [
                {
                    "query_id": "q1",
                    "sql_query": "SELECT SUM(amount) AS total_amount FROM txns",
                    "local_path": "/tmp/overall_summary.csv",
                    "s3_key": "sql/final/overall_summary.csv",
                    "filename": "overall_summary.csv",
                    "row_count": 1,
                    "column_count": 2,
                    "columns": ["metric", "value"],
                    "purpose": "final",
                },
                {
                    "query_id": "q2",
                    "sql_query": "SELECT transaction_type, SUM(amount) FROM txns GROUP BY 1",
                    "local_path": "/tmp/by_transaction_type.csv",
                    "s3_key": "sql/final/by_transaction_type.csv",
                    "filename": "by_transaction_type.csv",
                    "row_count": 5,
                    "column_count": 2,
                    "columns": ["transaction_type", "amount"],
                    "purpose": "final",
                },
            ],
        },
        "output_files": [
            {"query_id": "q1", "filename": "overall_summary.csv"},
            {"query_id": "q2", "filename": "by_transaction_type.csv"},
        ],
    }

    transformed = _transform_sql_result_to_analysis_format(
        raw_response,
        visualization={"chart_type": "bar"},
    )

    assert transformed["status"] == "completed"
    assert transformed["sql_result_path"] == "/tmp/overall_summary.csv"
    assert transformed["primary_result_path"] == "/tmp/overall_summary.csv"
    assert transformed["sample_data"] == [{"metric": "total_amount", "value": 120.0}]
    assert len(transformed["sql_outputs"]) == 2
    assert len(transformed["queries_executed"]) == 2
    assert len(transformed["result_tables"]) == 2
    assert transformed["queries_executed"][0]["result_path"] == "/tmp/overall_summary.csv"
    assert transformed["queries_executed"][1]["result_path"] == "/tmp/by_transaction_type.csv"
    assert transformed["queries_executed"][1]["s3_key"] == "sql/final/by_transaction_type.csv"
    assert transformed["output_files"] == raw_response["output_files"]
    assert transformed["visualization"] == {"chart_type": "bar"}


def test_transform_sql_result_to_analysis_format_unwraps_full_payload():
    raw_response = {
        "full": {
            "status": "needs_clarification",
            "message": "Need a date range.",
            "sql_result": {
                "comment_to_user": "Please specify the date range.",
                "sql_outputs": [],
                "queries_executed": [],
            },
        }
    }

    transformed = _transform_sql_result_to_analysis_format(raw_response)

    assert transformed["status"] == "awaiting_user_input"
    assert transformed["summary"] == "Please specify the date range."
    assert transformed["queries_executed"] == []
    assert transformed["sql_outputs"] == []
