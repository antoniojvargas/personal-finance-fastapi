import asyncio
import json
import uuid
from pathlib import Path
from uuid import UUID

import aiofiles
import chardet
from arq import create_pool
from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.config import get_settings
from finance.core.errors import ValidationError
from finance.core.logging import get_logger
from finance.db.engine import get_session
from finance.modules.auth.models import User
from finance.modules.auth.router import get_current_user
from finance.modules.imports.schemas import ImportCreateResponse, ImportStatusResponse
from finance.modules.imports.service import ImportService
from finance.worker.settings import get_redis_settings

logger = get_logger(__name__)

router = APIRouter(prefix="/api/imports", tags=["imports"])


def get_import_service(session: AsyncSession = Depends(get_session)) -> ImportService:
    from finance.modules.accounts.repository import AccountRepository
    from finance.modules.imports.repository import ImportRepository

    return ImportService(ImportRepository(session), AccountRepository(session))


def detect_encoding_and_delimiter(content: bytes) -> tuple[str, str]:
    """Detect file encoding and CSV delimiter."""
    # Detect encoding
    detected = chardet.detect(content)
    encoding = detected.get("encoding") or "utf-8"

    # Normalize encoding name
    encoding = encoding.lower()
    if encoding in ("ascii", "utf-8", "utf8"):
        encoding = "utf-8"
    elif encoding in ("latin-1", "iso-8859-1", "iso8859-1"):
        encoding = "latin-1"
    elif encoding in ("cp1252", "windows-1252"):
        encoding = "cp1252"

    # Decode sample for delimiter detection
    try:
        sample = content[:10000].decode(encoding, errors="replace")
    except Exception:
        sample = content[:10000].decode("utf-8", errors="replace")
        encoding = "utf-8"

    # Detect delimiter (common: comma, semicolon, tab)
    delimiters = [",", ";", "\t", "|"]
    delimiter_counts: dict[str, int] = {d: sample.count(d) for d in delimiters}
    delimiter = max(delimiter_counts, key=lambda k: delimiter_counts[k])

    # If no clear delimiter found, default to comma
    if delimiter_counts[delimiter] == 0:
        delimiter = ","

    return encoding, delimiter


def _ensure_upload_dir(upload_dir: Path) -> None:
    """Ensure upload directory exists (sync helper for threadpool)."""
    upload_dir.mkdir(parents=True, exist_ok=True)


@router.post("", response_model=ImportCreateResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_import(
    file: UploadFile = File(...),
    account_id: UUID = Form(...),
    mapping: str = Form(...),  # JSON string
    user: User = Depends(get_current_user),
    service: ImportService = Depends(get_import_service),
) -> ImportCreateResponse:
    settings = get_settings()

    # Validate file size
    content = await file.read()
    if len(content) > settings.import_max_file_size_mb * 1024 * 1024:
        raise ValidationError(
            f"File size exceeds {settings.import_max_file_size_mb} MiB limit"
        )

    if not content:
        raise ValidationError("Empty file")

    # Detect encoding and delimiter
    encoding, delimiter = detect_encoding_and_delimiter(content)

    # Parse mapping JSON
    try:
        mapping_dict = json.loads(mapping)
    except json.JSONDecodeError as e:
        raise ValidationError("Invalid mapping JSON") from e

    # Save file to shared volume with random name
    upload_dir = Path(settings.import_upload_dir)
    await asyncio.to_thread(_ensure_upload_dir, upload_dir)

    random_name = f"{uuid.uuid4().hex}.csv"
    file_path = upload_dir / random_name

    async with aiofiles.open(file_path, "wb") as f:
        await f.write(content)

    # Create ImportJob
    job = await service.create_import_job(
        user.id, account_id, str(file_path), mapping_dict
    )

    # Enqueue job in arq
    redis = await create_pool(get_redis_settings())
    await redis.enqueue_job("process_csv_import", job_id=str(job.id))
    await redis.close()

    logger.info(
        "import_job_created_and_enqueued",
        job_id=str(job.id),
        user_id=str(user.id),
        file_path=str(file_path),
        encoding=encoding,
        delimiter=delimiter,
    )

    return ImportCreateResponse(import_id=str(job.id), status=job.status)


@router.get("", response_model=list[ImportStatusResponse])
async def list_imports(
    status: str | None = Query(None),
    user: User = Depends(get_current_user),
    service: ImportService = Depends(get_import_service),
) -> list[ImportStatusResponse]:
    jobs = await service.list_import_jobs(user.id, status)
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
    user: User = Depends(get_current_user),
    service: ImportService = Depends(get_import_service),
) -> ImportStatusResponse:
    job = await service.get_import_job(job_id, user.id)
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