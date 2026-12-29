import asyncio
import json
import uuid
from pathlib import Path
from uuid import UUID

import aiofiles
import chardet
from arq import create_pool
from fastapi import APIRouter, File, Form, Query, UploadFile, status
from opentelemetry.trace import SpanKind

from finance.core.deps import ArqPoolDep, CurrentUser, ImportServiceDep, SettingsDep
from finance.core.errors import ValidationError
from finance.core.events import enqueue_after_commit
from finance.core.logging import get_logger
from finance.core.openapi import generate_unique_operation_id
from finance.core.telemetry import get_tracer, inject_trace_context
from finance.modules.imports.schemas import (
    ImportCreateResponse,
    ImportPreviewResponse,
    ImportStatusResponse,
)
from finance.worker.settings import get_redis_settings

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/imports",
    tags=["imports"],
    generate_unique_id_function=generate_unique_operation_id,
)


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


def _find_column(
    header_lower: dict[str, str], keywords: list[str], exclude: list[str] | None = None
) -> str | None:
    """Find first column matching any keyword, optionally excluding some."""
    for kw in keywords:
        for hl, original in header_lower.items():
            if kw in hl:
                if exclude and any(ex in hl for ex in exclude):
                    continue
                return original
    return None


def _find_column_pair(
    header_lower: dict[str, str], debit_keywords: list[str], credit_keywords: list[str]
) -> tuple[str | None, str | None]:
    """Find debit and credit column pair."""
    debit_col = _find_column(header_lower, debit_keywords)
    credit_col = _find_column(header_lower, credit_keywords)
    return debit_col, credit_col


def _suggest_mapping(headers: list[str]) -> dict[str, str]:
    """Suggest column mapping based on header names."""
    header_lower = {h.lower().strip(): h for h in headers}
    mapping = {}

    # Date column detection
    date_keywords = ["date", "fecha", "booking", "booked", "transaction date", "value date"]
    date_col = _find_column(header_lower, date_keywords)
    if date_col:
        mapping["date"] = date_col

    # Description column detection
    desc_keywords = ["description", "descripcion", "concept", "details", "memo", "reference", "ref"]
    desc_col = _find_column(header_lower, desc_keywords)
    if desc_col:
        mapping["description"] = desc_col

    # Amount column detection (single amount column)
    amount_keywords = ["amount", "importe", "value", "total", "monto"]
    amount_col = _find_column(header_lower, amount_keywords, exclude=["debit", "credit"])
    if amount_col:
        mapping["amount"] = amount_col
    else:
        # Debit/Credit columns detection (alternative to single amount)
        debit_keywords = ["debit", "debe", "charge", "cargo", "withdrawal", "outflow"]
        credit_keywords = ["credit", "haber", "deposit", "abono", "inflow"]
        debit_col, credit_col = _find_column_pair(header_lower, debit_keywords, credit_keywords)
        if debit_col and credit_col:
            mapping["debit"] = debit_col
            mapping["credit"] = credit_col

    # Category column detection
    cat_keywords = ["category", "categoria", "type", "tipo", "classification"]
    cat_col = _find_column(header_lower, cat_keywords)
    if cat_col:
        mapping["category"] = cat_col

    return mapping


def _parse_csv_preview_sync(content: bytes) -> tuple[list[str], list[list[str]], str, str]:
    """Synchronously detect format and parse CSV headers + first 20 rows."""
    encoding, delimiter = detect_encoding_and_delimiter(content)

    try:
        text_content = content.decode(encoding, errors="replace")
    except Exception:
        text_content = content.decode("utf-8", errors="replace")
        encoding = "utf-8"

    import csv
    import io

    reader = csv.reader(io.StringIO(text_content), delimiter=delimiter)
    rows = list(reader)

    if not rows:
        raise ValidationError("CSV file is empty")

    headers = rows[0]
    data_rows = rows[1:21]  # First 20 data rows

    return headers, data_rows, encoding, delimiter


async def _parse_csv_preview(content: bytes) -> tuple[list[str], list[list[str]], str, str]:
    """Parse CSV off the event loop and return headers, first 20 rows, encoding, delimiter."""
    return await asyncio.to_thread(_parse_csv_preview_sync, content)


@router.post("/preview", response_model=ImportPreviewResponse, status_code=status.HTTP_200_OK)
async def preview_import(
    user: CurrentUser,
    settings: SettingsDep,
    file: UploadFile = File(...),
) -> ImportPreviewResponse:
    # Validate file size
    content = await file.read()
    if len(content) > settings.import_max_file_size_mb * 1024 * 1024:
        raise ValidationError(f"File size exceeds {settings.import_max_file_size_mb} MiB limit")

    if not content:
        raise ValidationError("Empty file")

    headers, rows, encoding, delimiter = await _parse_csv_preview(content)
    suggested_mapping = _suggest_mapping(headers)

    logger.info(
        "import_preview_generated",
        user_id=str(user.id),
        headers=headers,
        row_count=len(rows),
        encoding=encoding,
        delimiter=delimiter,
        suggested_mapping=suggested_mapping,
    )

    return ImportPreviewResponse(
        headers=headers,
        rows=rows,
        suggested_mapping=suggested_mapping,
    )


@router.post("", response_model=ImportCreateResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_import(
    user: CurrentUser,
    settings: SettingsDep,
    arq_pool: ArqPoolDep,
    service: ImportServiceDep,
    file: UploadFile = File(...),
    account_id: UUID = Form(...),
    mapping: str = Form(...),  # JSON string
) -> ImportCreateResponse:
    # Validate file size
    content = await file.read()
    if len(content) > settings.import_max_file_size_mb * 1024 * 1024:
        raise ValidationError(f"File size exceeds {settings.import_max_file_size_mb} MiB limit")

    if not content:
        raise ValidationError("Empty file")

    # Detect encoding and delimiter off the event loop
    encoding, delimiter = await asyncio.to_thread(detect_encoding_and_delimiter, content)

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

    # Create ImportJob and enqueue on arq only after the request transaction commits
    job = await service.create_import_job(user.id, account_id, str(file_path), mapping_dict)
    job_id = str(job.id)
    user_id = str(user.id)
    file_path_str = str(file_path)
    trace_context = inject_trace_context()

    async def _enqueue_import_job() -> None:
        tracer = get_tracer("finance.imports")
        with tracer.start_as_current_span(
            "arq.enqueue process_csv_import",
            kind=SpanKind.PRODUCER,
            attributes={
                "messaging.system": "arq",
                "messaging.destination.name": "finance",
                "import.job_id": job_id,
            },
        ):
            if arq_pool is not None:
                await arq_pool.enqueue_job(
                    "process_csv_import",
                    job_id=job_id,
                    trace_context=trace_context,
                    _job_id=f"import:{job_id}",
                    _queue_name="finance",
                )
            else:
                redis = await create_pool(get_redis_settings())
                try:
                    await redis.enqueue_job(
                        "process_csv_import",
                        job_id=job_id,
                        trace_context=trace_context,
                        _job_id=f"import:{job_id}",
                        _queue_name="finance",
                    )
                finally:
                    await redis.close()
        logger.info(
            "import_job_enqueued",
            job_id=job_id,
            user_id=user_id,
            file_path=file_path_str,
            encoding=encoding,
            delimiter=delimiter,
        )

    enqueue_after_commit(service.repository.session, _enqueue_import_job)

    logger.info(
        "import_job_created_pending_enqueue",
        job_id=job_id,
        user_id=user_id,
        file_path=file_path_str,
        encoding=encoding,
        delimiter=delimiter,
    )

    return ImportCreateResponse(import_id=job_id, status=job.status)


@router.get("", response_model=list[ImportStatusResponse])
async def list_imports(
    user: CurrentUser,
    service: ImportServiceDep,
    status: str | None = Query(None),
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
    user: CurrentUser,
    service: ImportServiceDep,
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
