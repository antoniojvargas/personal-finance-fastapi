from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from finance.modules.imports.models import ImportJob, ImportStatus


class ImportRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        user_id: UUID,
        account_id: UUID,
        file_path: str,
        mapping: dict,
    ) -> ImportJob:
        job = ImportJob(
            user_id=user_id,
            account_id=account_id,
            status=ImportStatus.PENDING,
            file_path=file_path,
            mapping=mapping,
        )
        self.session.add(job)
        await self.session.flush()
        return job

    async def get_by_id(self, job_id: UUID, user_id: UUID) -> ImportJob | None:
        stmt = select(ImportJob).where(ImportJob.id == job_id, ImportJob.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def update_status(
        self,
        job_id: UUID,
        status: str,
        total: int | None = None,
        processed: int | None = None,
        inserted: int | None = None,
        duplicates: int | None = None,
        errors: dict | None = None,
    ) -> ImportJob | None:
        values = {"status": status}
        if total is not None:
            values["total"] = total
        if processed is not None:
            values["processed"] = processed
        if inserted is not None:
            values["inserted"] = inserted
        if duplicates is not None:
            values["duplicates"] = duplicates
        if errors is not None:
            values["errors"] = errors

        stmt = (
            update(ImportJob)
            .where(ImportJob.id == job_id)
            .values(**values)
            .returning(ImportJob)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_user(self, user_id: UUID, status: str | None = None) -> list[ImportJob]:
        stmt = select(ImportJob).where(ImportJob.user_id == user_id)
        if status:
            stmt = stmt.where(ImportJob.status == status)
        stmt = stmt.order_by(ImportJob.created_at.desc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())