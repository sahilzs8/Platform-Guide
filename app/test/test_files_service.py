from unittest.mock import AsyncMock

import pytest

from app.services.files_service import FilesService


class DummyS3Service:
    def __init__(self):
        self.default_bucket = "dummy"

    def generate_presigned_url(self, *args, **kwargs):
        return {"url": "https://example.com", "fields": {}}


@pytest.mark.asyncio
async def test_initiate_file_upload_persists_project_id(monkeypatch):
    files_repo = AsyncMock()
    files_repo.create = AsyncMock(return_value=None)
    files_repo.count = AsyncMock(return_value=0)

    s3_service = DummyS3Service()
    header_identifier = AsyncMock()
    configurations_service = AsyncMock()

    service = FilesService(
        files_repo=files_repo,
        s3_service=s3_service,
        header_identifier=header_identifier,
        configurations_service=configurations_service,
    )

    # Avoid calling real S3 helper
    monkeypatch.setattr(
        service, "_generate_s3_upload_url", lambda *args, **kwargs: {"upload_url": "u", "upload_fields": {}}
    )

    result, error = await service.initiate_file_upload(
        user_id="user-1",
        project_id="proj-1",
        group_name="group",
        group_id="group-id",
        group_level_id="group-level-id",
        group_level_name="group-level",
        filename="file.csv",
        db="db-session",
    )

    assert error is None
    assert result["upload_url"] == "u"
    files_repo.create.assert_awaited_once()
    create_payload = files_repo.create.call_args.args[0]["data"]
    assert create_payload["project_id"] == "proj-1"
    assert create_payload["user_id"] == "user-1"


@pytest.mark.asyncio
async def test_initiate_file_upload_requires_project_id():
    files_repo = AsyncMock()
    files_repo.create = AsyncMock()
    files_repo.count = AsyncMock(return_value=0)

    s3_service = DummyS3Service()
    header_identifier = AsyncMock()
    configurations_service = AsyncMock()

    service = FilesService(
        files_repo=files_repo,
        s3_service=s3_service,
        header_identifier=header_identifier,
        configurations_service=configurations_service,
    )

    result, error = await service.initiate_file_upload(
        user_id="user-1",
        project_id="",
        group_name="group",
        group_id="group-id",
        group_level_id="group-level-id",
        group_level_name="group-level",
        filename="file.csv",
        db="db-session",
    )

    assert result is None
    assert error == "Project ID must be provided for file uploads"
    files_repo.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_initiate_file_upload_enforces_project_limit():
    files_repo = AsyncMock()
    files_repo.count = AsyncMock(return_value=2)
    files_repo.create = AsyncMock()

    s3_service = DummyS3Service()
    header_identifier = AsyncMock()
    configurations_service = AsyncMock()

    service = FilesService(
        files_repo=files_repo,
        s3_service=s3_service,
        header_identifier=header_identifier,
        configurations_service=configurations_service,
    )

    result, error = await service.initiate_file_upload(
        user_id="user-1",
        project_id="proj-1",
        group_name="group",
        group_id="group-id",
        group_level_id="group-level-id",
        group_level_name="group-level",
        filename="file.csv",
        db="db-session",
    )

    assert result is None
    assert error == "Maximum number of files has already been uploaded for this project"
    files_repo.create.assert_not_awaited()

