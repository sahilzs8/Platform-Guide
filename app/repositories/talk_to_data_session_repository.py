from typing import Optional
from sqlalchemy import select, update
from app.repositories.base_repository import BaseRepository
from app.models.talk_to_data_sessions import TalkToDataSession
from app.core.database import transaction


class TalkToDataSessionRepository(BaseRepository[TalkToDataSession]):
    def __init__(self):
        super().__init__(TalkToDataSession)

    async def find_by_session_scoped(
        self,
        *,
        session_id: str,
        user_id: str,
        project_id: Optional[str],
        db
    ) -> Optional[TalkToDataSession]:
        """Fetch a session scoped to user/project."""
        where = {"session_id": session_id, "user_id": user_id}
        if project_id:
            where["project_id"] = project_id
        return await self.find_one({"options": {"where": where}}, db)

    async def find_latest_for_user_project(
        self,
        *,
        user_id: str,
        project_id: Optional[str],
        db
    ) -> Optional[TalkToDataSession]:
        """
        Fetch the most recently updated session for a user/project.
        Falls back to user-only scope if project_id is None.
        """
        stmt = select(self.model)
        stmt = self._apply_soft_delete_filter(stmt)

        stmt = stmt.where(self.model.user_id == user_id)
        if project_id:
            stmt = stmt.where(self.model.project_id == project_id)

        stmt = stmt.order_by(self.model.updated_at.desc()).limit(1)
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    @transaction
    async def upsert_state(
        self,
        *,
        session_id: str,
        user_id: str,
        project_id: Optional[str],
        state: dict,
        status: str = "active",
        db
    ) -> TalkToDataSession:
        """Create or update a talk_to_data session record."""
        existing = await self.find_by_session_scoped(
            session_id=session_id,
            user_id=user_id,
            project_id=project_id,
            db=db,
        )

        if existing:
            await db.execute(
                update(self.model)
                .where(self.model.session_id == session_id, self.model.user_id == user_id)
                .values(state=state, status=status)
            )
            await db.commit()
            await db.refresh(existing)
            return existing

        data = {
            "session_id": session_id,
            "user_id": user_id,
            "project_id": project_id,
            "state": state,
            "status": status,
        }
        return await self.create({"data": data}, db=db)
