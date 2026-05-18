from typing import Any, Dict, List, Optional, Tuple

from app.models.group_level_to_schema_mappings import GroupLevelToSchemaMapping
from app.repositories.group_level_to_schema_mappings_repository import (
    GroupLevelToSchemaMappingsRepository,
)


class GroupLevelToSchemaMappingsService:
    def __init__(
        self, repository: Optional[GroupLevelToSchemaMappingsRepository] = None
    ) -> None:
        self.repository = repository or GroupLevelToSchemaMappingsRepository()

    async def validate_schema_for_group_level(
        self, group_level_id: int, schema_name: str, db
    ) -> Tuple[Optional[GroupLevelToSchemaMapping], Optional[str]]:
        mapping = await self.repository.find_by_group_level_id_and_schema_name(
            group_level_id=group_level_id, schema_name=schema_name, db=db
        )

        if not mapping:
            return (
                None,
                f"Schema '{schema_name}' does not exist for group_level_id '{group_level_id}'",
            )

        return mapping, None
