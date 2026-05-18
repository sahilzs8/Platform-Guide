from pathlib import Path

import pandas as pd

from app.managers.file_manager.sql_artifact_manager import SQLArtifactManager


class DummyS3Service:
    def __init__(self) -> None:
        self.uploads = []

    def upload_file(self, local_path: str, s3_key: str) -> bool:
        self.uploads.append((local_path, s3_key))
        return True


def test_sql_artifact_manager_promotes_candidate_to_final():
    s3_service = DummyS3Service()
    manager = SQLArtifactManager(
        user_id="user-1",
        project_id="project-1",
        request_message_id="request-1",
        s3_service=s3_service,
    )

    artifact = manager.write_query_result(
        query_id="query_1",
        purpose=manager.CANDIDATE_PURPOSE,
        sql_query="select 1 as value",
        result_df=pd.DataFrame({"value": [1]}),
    )

    assert Path(artifact.local_path).exists()
    assert manager.list_final_outputs() == []

    promoted = manager.promote_candidate_to_final(artifact_id=artifact.artifact_id)

    assert promoted is not None
    assert promoted.purpose == manager.FINAL_PURPOSE
    assert promoted.s3_key is not None
    assert len(s3_service.uploads) == 1

    final_outputs = manager.list_final_outputs()
    assert len(final_outputs) == 1
    assert final_outputs[0]["query_id"] == "query_1"
    assert final_outputs[0]["sql_query"] == "select 1 as value"

    manager.close()
    assert Path(artifact.local_path).exists()
