"""arq job functions for background processing."""

import asyncio
import csv
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID

import chardet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from finance.core.config import get_settings
from finance.core.logging import get_logger
from finance.core.money import Money
from finance.modules.accounts.models import Account
from finance.modules.categories.models import Category
from finance.modules.imports.models import ImportJob, ImportStatus
from finance.modules.transactions.models import Transaction

logger = get_logger(__name__)

ImportResult = dict[str, str | int | dict[str, str]]

# Global engine for worker (created once)
_engine = None
_session_factory = None


async def get_worker_engine() -> async_sessionmaker[AsyncSession]:
    """Get or create the async engine for worker."""
    global _engine, _session_factory
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(settings.database_url, pool_pre_ping=True)
        _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    return _session_factory


async def close_worker_engine() -> None:
    """Close the worker engine."""
    global _engine
    if _engine:
        await _engine.dispose()
        _engine = None


def detect_encoding_and_delimiter(content: bytes) -> tuple[str, str]:
    """Detect file encoding and CSV delimiter."""
    detected = chardet.detect(content)
    encoding = detected.get("encoding") or "utf-8"

    encoding = encoding.lower()
    if encoding in ("ascii", "utf-8", "utf8"):
        encoding = "utf-8"
    elif encoding in ("latin-1", "iso-8859-1", "iso8859-1"):
        encoding = "latin-1"
    elif encoding in ("cp1252", "windows-1252"):
        encoding = "cp1252"

    try:
        sample = content[:10000].decode(encoding, errors="replace")
    except Exception:
        sample = content[:10000].decode("utf-8", errors="replace")
        encoding = "utf-8"

    delimiters = [",", ";", "\t", "|"]
    delimiter_counts: dict[str, int] = {d: sample.count(d) for d in delimiters}
    delimiter = max(delimiter_counts, key=lambda k: delimiter_counts[k])

    if delimiter_counts[delimiter] == 0:
        delimiter = ","

    return encoding, delimiter


def parse_amount(amount_str: str, currency: str) -> int:  # noqa: PLR0912
    """Parse amount string to minor units."""
    # Handle various formats: "1,234.56", "1.234,56", "1234.56", "-1,234.56"
    amount_str = amount_str.strip()

    # Detect decimal separator
    has_comma = "," in amount_str
    has_dot = "." in amount_str

    if has_comma and has_dot:
        # Both present - last one is decimal separator
        if amount_str.rfind(",") > amount_str.rfind("."):
            # Comma is decimal separator
            amount_str = amount_str.replace(".", "").replace(",", ".")
        else:
            # Dot is decimal separator
            amount_str = amount_str.replace(",", "")
    elif has_comma:
        # Only comma - could be decimal or thousands
        # If only one comma and 1-2 digits after, treat as decimal
        parts = amount_str.split(",")
        if len(parts) == 2 and len(parts[1]) <= 2:
            amount_str = amount_str.replace(",", ".")
        else:
            amount_str = amount_str.replace(",", "")
    elif has_dot:
        # Only dot - could be decimal or thousands
        parts = amount_str.split(".")
        if len(parts) == 2 and len(parts[1]) <= 2:
            pass  # Keep as decimal
        else:
            amount_str = amount_str.replace(".", "")

    try:
        decimal_value = Decimal(amount_str)
        decimals = Money.get_decimals(currency)
        if decimals > 0:
            multiplier = Decimal(10**decimals)
            amount_minor = int(
                (decimal_value * multiplier).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
            )
        else:
            amount_minor = int(decimal_value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    except (InvalidOperation, ValueError) as e:
        raise ValueError(f"Invalid amount: {amount_str}") from e
    else:
        return amount_minor


def parse_date(date_str: str) -> str:
    """Parse date string to ISO format (YYYY-MM-DD)."""
    date_str = date_str.strip()

    # Try common formats
    formats = [
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%d.%m.%Y",
        "%Y/%m/%d",
        "%d-%m-%Y",
        "%m-%d-%Y",
    ]

    for fmt in formats:
        try:
            from datetime import datetime

            return datetime.strptime(date_str, fmt).date().isoformat()
        except ValueError:
            continue

    raise ValueError(f"Invalid date format: {date_str}")


async def _read_file_async(file_path: Path) -> bytes:
    """Read file content asynchronously."""
    return await asyncio.to_thread(file_path.read_bytes)


async def _file_exists_async(file_path: Path) -> bool:
    """Check if file exists asynchronously."""
    return await asyncio.to_thread(file_path.exists)


async def _get_import_job(session: AsyncSession, job_id: UUID) -> ImportJob | None:
    """Get import job by ID."""
    stmt = select(ImportJob).where(ImportJob.id == job_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def _get_account(session: AsyncSession, account_id: UUID) -> Account | None:
    """Get account by ID."""
    stmt = select(Account).where(Account.id == account_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def _get_user_categories(session: AsyncSession, user_id: UUID) -> dict[str, Category]:
    """Get all categories for a user, keyed by lowercase name."""
    stmt = select(Category).where(Category.user_id == user_id)
    result = await session.execute(stmt)
    return {c.name.lower(): c for c in result.scalars().all()}


def _resolve_category_id(
    row: dict[str, str],
    category_col: str | None,
    categories: dict[str, Category],
    amount_minor: int,
) -> UUID | None:
    """Resolve category ID from row and category mapping."""
    if not category_col or category_col not in row:
        return None

    cat_name = row[category_col].strip().lower()
    if not cat_name:
        return None

    category = categories.get(cat_name)
    if not category:
        return None

    # Match category kind with amount sign
    if category.kind == "expense" and amount_minor < 0:
        return category.id
    if category.kind == "income" and amount_minor > 0:
        return category.id

    return None


async def _is_duplicate(
    session: AsyncSession,
    account_id: UUID,
    booked_on: str,
    amount_minor: int,
    description: str,
) -> bool:
    """Check if transaction already exists."""
    stmt = select(Transaction).where(
        Transaction.account_id == account_id,
        Transaction.booked_on == booked_on,
        Transaction.amount_minor == amount_minor,
        Transaction.description == description,
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none() is not None


def _parse_row(
    row: dict[str, str],
    date_col: str,
    desc_col: str,
    amount_col: str,
    currency: str,
) -> tuple[str, str, int]:
    """Parse a single CSV row into date, description, amount_minor."""
    # Parse date
    date_str = row.get(date_col, "").strip()
    if not date_str:
        raise ValueError(f"Missing date in column '{date_col}'")
    booked_on = parse_date(date_str)

    # Parse description
    description = row.get(desc_col, "").strip()
    if not description:
        description = "Imported transaction"

    # Parse amount
    amount_str = row.get(amount_col, "").strip()
    if not amount_str:
        raise ValueError(f"Missing amount in column '{amount_col}'")
    amount_minor = parse_amount(amount_str, currency)

    return booked_on, description, amount_minor


async def _init_job(session: AsyncSession, job_id: UUID) -> ImportJob | ImportResult:
    """Initialize job and validate it can be processed."""
    job = await _get_import_job(session, job_id)

    if not job:
        logger.error("import_job_not_found", job_id=str(job_id))
        return {"status": "failed", "error": "Job not found"}

    if job.status != ImportStatus.PENDING:
        logger.warning("import_job_not_pending", job_id=str(job_id), status=job.status)
        return {"status": "skipped", "reason": f"Job status is {job.status}"}

    # Update status to running
    job.status = ImportStatus.RUNNING
    job.processed = 0
    job.inserted = 0
    job.duplicates = 0
    job.errors = {}
    await session.flush()

    return job


async def _validate_file_and_account(
    session: AsyncSession, job: ImportJob
) -> tuple[Path, str] | ImportResult:
    """Validate file exists and get account currency."""
    if job.file_path is None:
        job.status = ImportStatus.FAILED
        job.errors = {"file": "File path is None"}
        await session.flush()
        return {"status": "failed", "error": "File path is None"}

    file_path = Path(job.file_path)
    if not await _file_exists_async(file_path):
        job.status = ImportStatus.FAILED
        job.errors = {"file": "File not found"}
        await session.flush()
        logger.error("import_file_not_found", job_id=str(job.id), file_path=str(file_path))
        return {"status": "failed", "error": "File not found"}

    account = await _get_account(session, job.account_id)
    if not account:
        job.status = ImportStatus.FAILED
        job.errors = {"account": "Account not found"}
        await session.flush()
        return {"status": "failed", "error": "Account not found"}

    return file_path, account.currency


type _CsvRows = list[dict[str, str]]
type _ReadCsvResult = tuple[_CsvRows, str, str] | ImportResult


async def _read_and_parse_csv(file_path: Path) -> _ReadCsvResult:
    """Read file and parse CSV content."""
    content = await _read_file_async(file_path)
    encoding, delimiter = detect_encoding_and_delimiter(content)

    try:
        text_content = content.decode(encoding, errors="replace")
    except Exception as e:
        return {"status": "failed", "error": f"Encoding error: {e}"}

    reader = csv.DictReader(text_content.splitlines(), delimiter=delimiter)
    rows = list(reader)

    return rows, encoding, delimiter


async def _process_rows(
    session: AsyncSession,
    job: ImportJob,
    rows: list[dict[str, str]],
    currency: str,
    mapping: dict[str, str],
    categories: dict[str, Category],
) -> dict[str, str]:
    """Process all CSV rows and return errors dict."""
    date_col = mapping.get("date", "date")
    desc_col = mapping.get("description", "description")
    amount_col = mapping.get("amount", "amount")
    category_col = mapping.get("category")

    job.total = len(rows)
    await session.flush()

    errors: dict[str, str] = {}

    for idx, row in enumerate(rows):
        job.processed = idx + 1

        try:
            booked_on, description, amount_minor = _parse_row(
                row, date_col, desc_col, amount_col, currency
            )

            # Determine category
            category_id = _resolve_category_id(
                row, category_col, categories, amount_minor
            )

            # Check for duplicate
            if await _is_duplicate(
                session, job.account_id, booked_on, amount_minor, description
            ):
                job.duplicates += 1
                continue

            # Create transaction
            transaction = Transaction(
                user_id=job.user_id,
                account_id=job.account_id,
                category_id=category_id,
                booked_on=booked_on,
                amount_minor=amount_minor,
                description=description,
            )
            session.add(transaction)
            job.inserted += 1

        except Exception as e:
            error_key = f"row_{idx + 1}"
            errors[error_key] = str(e)
            logger.warning("import_row_error", job_id=str(job.id), row=idx + 1, error=str(e))

        # Flush every 100 rows
        if (idx + 1) % 100 == 0:
            await session.flush()

    # Final flush
    await session.flush()

    return errors


async def _finalize_job(job: ImportJob, errors: dict[str, str]) -> ImportResult:
    """Finalize job status and return result."""
    job.status = ImportStatus.DONE if not errors else ImportStatus.FAILED
    job.errors = errors
    # Note: session.flush() will be called by caller

    logger.info(
        "import_job_completed",
        job_id=str(job.id),
        status=job.status,
        total=job.total,
        processed=job.processed,
        inserted=job.inserted,
        duplicates=job.duplicates,
        errors_count=len(errors),
    )

    return {
        "status": job.status,
        "total": job.total,
        "processed": job.processed,
        "inserted": job.inserted,
        "duplicates": job.duplicates,
        "errors": errors,
    }





async def process_csv_import(ctx: object, job_id: str) -> ImportResult:
    """
    Process CSV import job.

    Expected mapping keys (all optional, defaults shown):
    - date: column for transaction date (default: "date")
    - description: column for description (default: "description")
    - amount: column for amount (default: "amount")
    - category: column for category name (optional)
    - type: column for transaction type "income"/"expense" (optional, inferred from amount sign)
    """
    session_factory = await get_worker_engine()

    async with session_factory() as session:
        # Initialize job
        job_or_error = await _init_job(session, UUID(job_id))
        if isinstance(job_or_error, dict):
            return job_or_error
        job = job_or_error

        # Validate file and account
        file_account = await _validate_file_and_account(session, job)
        if isinstance(file_account, dict):
            return file_account
        file_path, currency = file_account

        # Read and parse CSV
        csv_result = await _read_and_parse_csv(file_path)
        if isinstance(csv_result, dict):
            job.status = ImportStatus.FAILED
            job.errors = {"encoding": csv_result["error"]}
            await session.flush()
            return csv_result

        rows, _encoding, _delimiter = csv_result

        # Pre-load categories for this user
        categories = await _get_user_categories(session, job.user_id)

        # Process rows
        errors = await _process_rows(
            session, job, rows, currency, job.mapping, categories
        )

        # Finalize job
        result = await _finalize_job(job, errors)
        await session.flush()

        return result


# Worker settings will import this
WorkerFunctions = [process_csv_import]