from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.logging import get_logger
from finance.db.engine import get_session
from finance.modules.imports.schemas import ImportCreateResponse, ImportStatusResponse
from finance.modules.imports.service import ImportService

logger = get_logger(__name__)

router = APIRouter(prefix="/api/imports", tags=["imports"])


def get_import_service(session: AsyncSession = Depends(get_session)) -> ImportService:
    from finance.modules.accounts.repository import AccountRepository
    from finance.modules.imports.repository import ImportRepository

    return ImportService(ImportRepository(session), AccountRepository(session))


async def get_current_user_id() -> UUID:
    from uuid import uuid4

    return uuid4()


@router.post("", response_model=ImportCreateResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_import(
    file_path: str,
    account_id: UUID,
    mapping: dict,
    user_id: UUID = Depends(get_current_user_id),
    service: ImportService = Depends(get_import_service),
) -> ImportCreateResponse:
    job = await service.create_import_job(user_id, account_id, file_path, mapping)
    return ImportCreateResponse(import_id=str(job.id), status=job.status)


@router.get("", response_model=list[ImportStatusResponse])
async def list_imports(
    status: str | None = Query(None),
    user_id: UUID = Depends(get_current_user_id),
    service: ImportService = Depends(get_import_service),
) -> list[ImportStatusResponse]:
    jobs = await service.list_import_jobs(user_id, status)
    return [
        ImportStatusResponse(
            id=str(job.id),
            user_id=str(job.user_id),
            account_id=str(job.account_id),
            status=job.status,
            total=job.total,
            processed=job.processed,
            inserted=job.inserted,
            duplicates=job.duplicates,
            errors=job.errors,
            mapping=job.mapping,
            file_path=job.file_path,
            created_at=job.created_at.isoformat(),
            updated_at=job.updated_at.isoformat(),
        )
        for job in jobs
    ]


@router.get("/{job_id}", response_model=ImportStatusResponse)
async def get_import(
    job_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    service: ImportService = Depends(get_import_service),
) -> ImportStatusResponse:
    job = await service.get_import_job(job_id, user_id)
    return ImportStatusResponse(
        id=str(job.id),
        user_id=str(job.user_id),
        account_id=str(job.account_id),
        status=job.status,
        total=job.total,
        processed=job.processed,
        inserted=job.inserted,
        duplicates=job.duplicates,
        errors=job.errors,
        mapping=job.mapping,
        file_path=job.file_path,
        created_at=job.created_at.isoformat(),
        updated_at=job.updated_at.isoformat(),
    )
