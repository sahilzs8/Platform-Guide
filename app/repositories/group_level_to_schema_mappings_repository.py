from datetime import datetime
from typing import Any, Dict, List, Optional

from app.models.group_level_to_schema_mappings import GroupLevelToSchemaMapping
from .base_repository import BaseRepository


class GroupLevelToSchemaMappingsRepository(BaseRepository[GroupLevelToSchemaMapping]):
    def __init__(self) -> None:
        super().__init__(GroupLevelToSchemaMapping)

    async def create_mapping(
        self, data: Dict[str, Any], db
    ) -> GroupLevelToSchemaMapping:
        return await self.create({"data": data}, db=db)

    async def find_by_id(
        self, mapping_id: int, db
    ) -> Optional[GroupLevelToSchemaMapping]:
        return await self.find_one(
            {"options": {"where": {"id": mapping_id}}},
            db=db,
        )

    async def find_by_metabase_db_id(
        self, metabase_db_id: int, db
    ) -> Optional[GroupLevelToSchemaMapping]:
        return await self.find_one(
            {"options": {"where": {"metabase_db_id": metabase_db_id}}},
            db=db,
        )

    async def list_by_group_level_id(
        self, group_level_id: int, db, is_active: Optional[bool] = None
    ) -> List[GroupLevelToSchemaMapping]:
        filters: Dict[str, Any] = {"group_level_id": group_level_id}
        if is_active is not None:
            filters["is_active"] = is_active

        return await self.find_all(
            {
                "options": {
                    "where": filters,
                    "limit": 1000,
                    "order_by": [{"field": "id", "direction": "asc"}],
                }
            },
            db=db,
        )

    async def update_by_id(self, mapping_id: int, data: Dict[str, Any], db) -> bool:
        updated_count = await self.update(
            {
                "data": data,
                "options": {"where": {"id": mapping_id}},
            },
            db=db,
        )
        return updated_count > 0

    async def soft_delete_by_id(self, mapping_id: int, db) -> bool:
        deleted_count = await self.update(
            {
                "data": {"is_active": False, "deleted_at": datetime.utcnow()},
                "options": {"where": {"id": mapping_id}},
            },
            db=db,
        )
        return deleted_count > 0

    async def hard_delete_by_id(self, mapping_id: int, db) -> bool:
        deleted_count = await self.destroy(
            {"options": {"where": {"id": mapping_id}}},
            db=db,
        )
        return deleted_count > 0

    async def find_by_group_level_id_and_schema_name(
        self, group_level_id: int, schema_name: str, db
    ) -> Optional[GroupLevelToSchemaMapping]:
        return await self.find_one(
            {
                "options": {
                    "where": {
                        "group_level_id": group_level_id,
                        "schema_name": schema_name,
                    }
                }
            },
            db=db,
        )
