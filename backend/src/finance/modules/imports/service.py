from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.errors import NotFound
from finance.core.logging import get_logger
from finance.modules.accounts.service import AccountLookupProtocol
from finance.modules.imports.models import ImportJob

logger = get_logger(__name__)


class ImportRepositoryProtocol(Protocol):
    """Repository contract required by ImportService."""

    session: AsyncSession

    async def create(
        self,
        user_id: UUID,
        account_id: UUID,
        file_path: str,
        mapping: dict,
    ) -> ImportJob: ...

    async def get_by_id(self, job_id: UUID, user_id: UUID) -> ImportJob | None: ...

    async def list_by_user(self, user_id: UUID, status: str | None = None) -> list[ImportJob]: ...


class ImportService:
    def __init__(
        self,
        repository: ImportRepositoryProtocol,
        account_repository: AccountLookupProtocol,
    ) -> None:
        self.repository = repository
        self.account_repository = account_repository

    async def create_import_job(
        self,
        user_id: UUID,
        account_id: UUID,
        file_path: str,
        mapping: dict,
    ):
        # Validate account belongs to user
        account = await self.account_repository.get_by_id(account_id, user_id)
        if not account:
            raise NotFound("Account not found")

        job = await self.repository.create(user_id, account_id, file_path, mapping)
        logger.info("import_job_created", job_id=str(job.id), user_id=str(user_id))
        return job

    async def get_import_job(self, job_id: UUID, user_id: UUID):
        job = await self.repository.get_by_id(job_id, user_id)
        if not job:
            raise NotFound("Import job not found")
        return job

    async def list_import_jobs(self, user_id: UUID, status: str | None = None):
        return await self.repository.list_by_user(user_id, status)
