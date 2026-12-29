"""arq job functions for background processing."""

import asyncio
import csv
import hashlib
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID

import chardet
import redis.asyncio as redis
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from finance.core.clock import Clock, get_clock
from finance.core.config import get_settings
from finance.core.domain_rules import normalize_description
from finance.core.health import (
    WORKER_HEARTBEAT_INTERVAL_SECONDS,
    WORKER_HEARTBEAT_KEY,
    WORKER_HEARTBEAT_TTL_SECONDS,
)
from finance.core.logging import configure_logging, get_logger
from finance.core.money import Money
from finance.core.telemetry import (
    configure_telemetry,
    instrument_sqlalchemy_engine,
    shutdown_telemetry,
    traced_arq_job,
)
from finance.modules.accounts.models import Account
from finance.modules.auth import models as auth_models  # noqa: F401 -- register ORM model on metadata
from finance.modules.budgets import models as budgets_models  # noqa: F401 -- register ORM model on metadata
from finance.modules.categories.models import Category, CategoryRule
from finance.modules.categories.rule_engine import MatchResult, Rule, RuleEngine
from finance.modules.imports.models import ImportJob, ImportStatus
from finance.modules.transactions.models import Transaction

logger = get_logger(__name__)

ImportResult = dict[str, str | int | dict[str, str]]

# Global Redis client for Pub/Sub
_redis_client: redis.Redis | None = None


async def get_redis_client() -> redis.Redis:
    """Get or create Redis client for Pub/Sub."""
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = redis.from_url(  # type: ignore[no-untyped-call]
            settings.resolved_redis_url,
            **settings.redis_pool_kwargs(),
        )
    return _redis_client


async def close_redis_client() -> None:
    """Close Redis client."""
    global _redis_client
    if _redis_client:
        await _redis_client.aclose()
        _redis_client = None


# Global engine for worker (created once)
_engine = None
_session_factory = None


async def get_worker_engine() -> async_sessionmaker[AsyncSession]:
    """Get or create the async engine for worker."""
    global _engine, _session_factory
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.resolved_database_url,
            **settings.sqlalchemy_pool_kwargs(),
        )
        instrument_sqlalchemy_engine(_engine)
        _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    return _session_factory


async def close_worker_engine() -> None:
    """Close the worker engine."""
    global _engine, _session_factory
    if _engine:
        await _engine.dispose()
        _engine = None
        _session_factory = None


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


def parse_amount(amount_str: str, currency: str) -> int:  # noqa: PLR0912 -- handles multiple bank CSV formats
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


def parse_date(date_str: str) -> date:
    """Parse date string to date object."""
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
            return datetime.strptime(date_str, fmt).replace(tzinfo=UTC).date()
        except ValueError:
            continue

    raise ValueError(f"Invalid date format: {date_str}")


def compute_import_hash(
    booked_on: date, amount_minor: int, normalized_description: str, ordinal: int
) -> str:
    """Compute SHA-256 import hash for deduplication.

    The hash is computed from:
    - booked_on (YYYY-MM-DD)
    - amount_minor (signed integer in minor units)
    - normalized_description (lowercased, whitespace collapsed)
    - ordinal (repetition count of this exact combination in the file)

    The ordinal is necessary because two identical transactions
    (e.g., two coffees at the same cafe for the same amount on the same day)
    are distinct movements and should both be imported. Without the ordinal,
    they would produce the same hash and the second would be incorrectly
    treated as a duplicate.
    """
    # Use a delimiter that won't appear in normalized data
    booked_on_str = booked_on.isoformat()
    data = f"{booked_on_str}|{amount_minor}|{normalized_description}|{ordinal}"
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


async def _read_file_async(file_path: Path) -> bytes:
    """Read file content asynchronously."""
    return await asyncio.to_thread(file_path.read_bytes)


async def _file_exists_async(file_path: Path) -> bool:
    """Check if file exists asynchronously."""
    return await asyncio.to_thread(file_path.exists)


IMPORT_BATCH_SIZE = 500
ORPHAN_IMPORT_MAX_AGE_HOURS = 24
DEFAULT_MAX_TRIES = 5
_ROW_ERROR_KEY_RE = re.compile(r"^row_\d+$")


def _resolve_clock(ctx: object) -> Clock:
    """Extract an injected Clock from arq job context, or return the default Clock."""
    if isinstance(ctx, dict) and "clock" in ctx:
        clock: Clock = ctx["clock"]
        return clock
    return get_clock()


def _is_final_attempt(ctx: object) -> bool:
    """Return True when arq ctx indicates this attempt will not be retried."""
    if not isinstance(ctx, dict) or "job_try" not in ctx:
        return False
    job_try = int(ctx["job_try"])
    max_tries = int(ctx.get("max_tries", DEFAULT_MAX_TRIES))
    return job_try >= max_tries


def _resolve_upload_path(file_path_str: str) -> Path | None:
    """Resolve an uploaded CSV path and ensure it stays inside import_upload_dir."""
    upload_dir = Path(get_settings().import_upload_dir).resolve()
    candidate = Path(file_path_str).resolve()
    if candidate == upload_dir or not candidate.is_relative_to(upload_dir):
        logger.warning(
            "import_file_outside_upload_dir",
            file_path=str(candidate),
            upload_dir=str(upload_dir),
        )
        return None
    return candidate


async def _delete_file_async(file_path: Path) -> bool:
    """Delete a file off the event loop; return True if removed."""

    def _unlink() -> bool:
        try:
            file_path.unlink()
        except FileNotFoundError:
            return False
        except OSError as exc:
            logger.warning("import_file_delete_failed", file_path=str(file_path), error=str(exc))
            return False
        else:
            return True

    return await asyncio.to_thread(_unlink)


async def _cleanup_job_file(job: ImportJob, file_path: Path) -> None:
    """Delete a finished job's CSV file if it resides in the upload directory."""
    safe_path = _resolve_upload_path(str(file_path))
    if safe_path is not None:
        deleted = await _delete_file_async(safe_path)
        if deleted:
            logger.info(
                "import_file_deleted_on_cleanup", job_id=str(job.id), file_path=str(safe_path)
            )
    job.file_path = None


def _count_row_errors(errors: dict[str, str]) -> int:
    """Count row-level failures that prevented inserting a transaction.

    Category-mismatch warnings use ``row_<n>_category`` keys and still insert
    the transaction, so they must not reduce the attempted row count.
    """
    return sum(1 for key in errors if _ROW_ERROR_KEY_RE.match(key))


async def _recompute_job_counters(
    session: AsyncSession, job: ImportJob, errors: dict[str, str]
) -> None:
    """Recalculate inserted and duplicates counts from PostgreSQL for this job."""
    inserted = int(
        await session.scalar(
            select(func.count(Transaction.id)).where(Transaction.import_job_id == job.id)
        )
        or 0
    )
    attempted_valid = max(0, job.processed - _count_row_errors(errors))
    job.inserted = inserted
    job.duplicates = max(0, attempted_valid - inserted)


async def _get_import_job(
    session: AsyncSession, job_id: UUID, *, for_update: bool = False
) -> ImportJob | None:
    """Get import job by ID, optionally locking the row for update."""
    stmt = select(ImportJob).where(ImportJob.id == job_id)
    if for_update:
        stmt = stmt.with_for_update()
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


async def _get_user_categories_by_id(session: AsyncSession, user_id: UUID) -> dict[str, Category]:
    """Get all categories for a user, keyed by string UUID."""
    stmt = select(Category).where(Category.user_id == user_id)
    result = await session.execute(stmt)
    return {str(c.id): c for c in result.scalars().all()}


async def _get_user_rule_engine(session: AsyncSession, user_id: UUID) -> RuleEngine:
    """Load user's categorization rules and build a RuleEngine."""
    stmt = (
        select(CategoryRule)
        .where(CategoryRule.user_id == user_id)
        .order_by(CategoryRule.priority.desc())
    )
    result = await session.execute(stmt)
    rules = result.scalars().all()

    from finance.modules.categories.models import MatchType

    rule_objects = [
        Rule(
            id=str(r.id),
            pattern=r.pattern,
            match_type=MatchType(r.match_type),
            category_id=str(r.category_id),
            priority=r.priority,
        )
        for r in rules
    ]
    return RuleEngine(rule_objects)


async def _init_job(session: AsyncSession, job_id: UUID) -> ImportJob | ImportResult:
    """Initialize or resume a pending/running import job under a row lock."""
    job = await _get_import_job(session, job_id, for_update=True)

    if not job:
        logger.error("import_job_not_found", job_id=str(job_id))
        return {"status": "failed", "error": "Job not found"}

    if job.status not in (ImportStatus.PENDING, ImportStatus.RUNNING):
        logger.warning("import_job_not_resumable", job_id=str(job_id), status=job.status)
        return {"status": "skipped", "reason": f"Job status is {job.status}"}

    if job.status == ImportStatus.PENDING:
        job.status = ImportStatus.RUNNING
        job.processed = 0
        job.last_committed_batch = -1
        job.inserted = 0
        job.duplicates = 0
        job.errors = {}
    else:
        logger.info(
            "import_job_resuming",
            job_id=str(job_id),
            last_committed_batch=job.last_committed_batch,
            processed=job.processed,
        )

    await session.flush()
    await _publish_progress(job)

    return job


async def _validate_file_and_account(
    session: AsyncSession, job: ImportJob
) -> tuple[Path, str] | ImportResult:
    """Validate file exists and get account currency."""
    if job.file_path is None:
        job.status = ImportStatus.FAILED
        job.errors = {"file": "File path is None"}
        await session.flush()
        await _publish_progress(job)
        return {"status": "failed", "error": "File path is None"}

    file_path = _resolve_upload_path(job.file_path)
    if file_path is None:
        job.status = ImportStatus.FAILED
        job.errors = {"file": "Invalid file path"}
        job.file_path = None
        await session.flush()
        await _publish_progress(job)
        return {"status": "failed", "error": "Invalid file path"}

    if not await _file_exists_async(file_path):
        job.status = ImportStatus.FAILED
        job.errors = {"file": "File not found"}
        job.file_path = None
        await session.flush()
        logger.error("import_file_not_found", job_id=str(job.id), file_path=str(file_path))
        await _publish_progress(job)
        return {"status": "failed", "error": "File not found"}

    account = await _get_account(session, job.account_id)
    if not account:
        job.status = ImportStatus.FAILED
        job.errors = {"account": "Account not found"}
        await _cleanup_job_file(job, file_path)
        await session.flush()
        await _publish_progress(job)
        return {"status": "failed", "error": "Account not found"}

    return file_path, account.currency


type _CsvRows = list[dict[str, str]]
type _ReadCsvResult = tuple[_CsvRows, str, str] | ImportResult
type _OrdinalKey = tuple[date, int, str]  # (booked_on, amount_minor, norm_desc)
type _CategoryInfo = tuple[UUID, str, str]  # (id, name, kind)


def _parse_csv_bytes_sync(content: bytes) -> tuple[_CsvRows, str, str]:
    """Synchronously detect format, decode bytes, and parse CSV rows."""
    encoding, delimiter = detect_encoding_and_delimiter(content)
    text_content = content.decode(encoding, errors="replace")
    reader = csv.DictReader(text_content.splitlines(), delimiter=delimiter)
    return list(reader), encoding, delimiter


async def _read_and_parse_csv(file_path: Path) -> _ReadCsvResult:
    """Read file and parse CSV content off the event loop."""
    content = await _read_file_async(file_path)

    try:
        rows, encoding, delimiter = await asyncio.to_thread(_parse_csv_bytes_sync, content)
    except Exception as e:
        return {"status": "failed", "error": f"Encoding error: {e}"}

    return rows, encoding, delimiter


def _resolve_category_info_id(
    row: dict[str, str],
    category_col: str | None,
    categories_by_name: dict[str, _CategoryInfo],
    amount_minor: int,
) -> UUID | None:
    """Resolve category ID from plain category tuples and amount sign."""
    if not category_col or category_col not in row:
        return None

    cat_name = row[category_col].strip().lower()
    if not cat_name:
        return None

    info = categories_by_name.get(cat_name)
    if not info:
        return None

    cat_id, _cat_name, cat_kind = info
    if cat_kind == "expense" and amount_minor < 0:
        return cat_id
    if cat_kind == "income" and amount_minor > 0:
        return cat_id

    return None


def _resolve_amount_columns(
    batch: list[dict[str, str]], mapping: dict[str, str]
) -> tuple[str | None, str | None, str | None]:
    """Resolve amount or debit/credit columns from mapping or CSV headers."""
    amount_col = mapping.get("amount")
    debit_col = mapping.get("debit")
    credit_col = mapping.get("credit")
    if not amount_col and not (debit_col and credit_col):
        headers_lower = {
            str(key).lower().strip(): str(key) for key in (batch[0].keys() if batch else [])
        }
        debit_keywords = ["debit", "debe", "charge", "cargo", "withdrawal", "outflow"]
        credit_keywords = ["credit", "haber", "deposit", "abono", "inflow"]
        for keyword in debit_keywords:
            match = next((orig for hl, orig in headers_lower.items() if keyword in hl), None)
            if match:
                debit_col = debit_col or match
                break
        for keyword in credit_keywords:
            match = next((orig for hl, orig in headers_lower.items() if keyword in hl), None)
            if match:
                credit_col = credit_col or match
                break
    return amount_col, debit_col, credit_col


def _parse_row_core(
    row: dict[str, str],
    date_col: str,
    desc_col: str,
    amount_col: str | None,
    debit_col: str | None,
    credit_col: str | None,
    currency: str,
) -> tuple[date, str, int]:
    """Parse booked_on, description, and signed amount_minor for one CSV row."""
    date_str = row.get(date_col, "").strip()
    if not date_str:
        raise ValueError(f"Missing date in column '{date_col}'")
    booked_on = parse_date(date_str)

    description = row.get(desc_col, "").strip() or "Imported transaction"

    amount_str = (row.get(amount_col) or "").strip() if amount_col else ""
    if amount_str:
        amount_minor = parse_amount(amount_str, currency)
    else:
        debit_str = (row.get(debit_col) or "").strip() if debit_col else ""
        credit_str = (row.get(credit_col) or "").strip() if credit_col else ""
        if not debit_str and not credit_str:
            column = amount_col or "debit/credit"
            raise ValueError(f"Missing amount in column '{column}'")
        amount_minor = 0
        if credit_str:
            amount_minor += abs(parse_amount(credit_str, currency))
        if debit_str:
            amount_minor -= abs(parse_amount(debit_str, currency))

    return booked_on, description, amount_minor


def _advance_seen_keys_sync(
    prior_rows: list[dict[str, str]],
    currency: str,
    mapping: dict[str, str],
    seen_keys: dict[_OrdinalKey, int],
) -> None:
    """Populate ordinal counters for already-committed batches when resuming."""
    date_col = mapping.get("date") or "date"
    desc_col = mapping.get("description") or "description"
    amount_col, debit_col, credit_col = _resolve_amount_columns(prior_rows, mapping)
    for row in prior_rows:
        try:
            booked_on, description, amount_minor = _parse_row_core(
                row, date_col, desc_col, amount_col, debit_col, credit_col, currency
            )
        except Exception:  # noqa: S112 -- malformed row falls through to next format candidate
            continue
        norm_desc = normalize_description(description)
        key = (booked_on, amount_minor, norm_desc)
        seen_keys[key] = seen_keys.get(key, 0) + 1


def _prepare_batch_sync(
    user_id: UUID,
    account_id: UUID,
    batch: list[dict[str, str]],
    start_idx: int,
    currency: str,
    mapping: dict[str, str],
    categories_by_name: dict[str, _CategoryInfo],
    categories_by_id: dict[str, _CategoryInfo],
    rule_engine: RuleEngine,
    seen_keys: dict[_OrdinalKey, int],
    import_job_id: UUID | None = None,
) -> tuple[list[dict[str, object]], int, dict[str, str], list[tuple[str, dict[str, object]]]]:
    """Synchronously parse, categorize, normalize, and hash a batch of CSV rows."""
    date_col = mapping.get("date") or "date"
    desc_col = mapping.get("description") or "description"
    category_col = mapping.get("category")
    amount_col, debit_col, credit_col = _resolve_amount_columns(batch, mapping)

    transactions_data: list[dict[str, object]] = []
    errors: dict[str, str] = {}
    warnings: list[tuple[str, dict[str, object]]] = []
    last_processed = start_idx

    for batch_idx, row in enumerate(batch):
        file_row_idx = start_idx + batch_idx + 1
        last_processed = file_row_idx

        try:
            booked_on, description, amount_minor = _parse_row_core(
                row, date_col, desc_col, amount_col, debit_col, credit_col, currency
            )

            category_id = _resolve_category_info_id(
                row, category_col, categories_by_name, amount_minor
            )

            if category_id is None:
                match_result: MatchResult = rule_engine.match(description)
                if match_result.matched and match_result.category_id:
                    matched_info = categories_by_id.get(match_result.category_id)
                    if matched_info:
                        matched_id, matched_name, matched_kind = matched_info
                        if (matched_kind == "expense" and amount_minor < 0) or (
                            matched_kind == "income" and amount_minor > 0
                        ):
                            category_id = matched_id
                        else:
                            error_key = f"row_{file_row_idx}_category"
                            errors[error_key] = (
                                f"Rule matched category '{matched_name}' but "
                                f"kind '{matched_kind}' doesn't match amount sign"
                            )
                            warnings.append(
                                (
                                    "import_category_kind_mismatch",
                                    {
                                        "row": file_row_idx,
                                        "category": matched_name,
                                        "kind": matched_kind,
                                        "amount_minor": amount_minor,
                                    },
                                )
                            )
                    else:
                        error_key = f"row_{file_row_idx}_category"
                        errors[error_key] = "Matched category not found"
                        warnings.append(
                            (
                                "import_category_not_found",
                                {
                                    "row": file_row_idx,
                                    "category_id": match_result.category_id,
                                },
                            )
                        )

            norm_desc = normalize_description(description)

            key = (booked_on, amount_minor, norm_desc)
            ordinal = seen_keys.get(key, 0) + 1
            seen_keys[key] = ordinal

            import_hash = compute_import_hash(booked_on, amount_minor, norm_desc, ordinal)

            transactions_data.append(
                {
                    "user_id": user_id,
                    "account_id": account_id,
                    "category_id": category_id,
                    "booked_on": booked_on,
                    "amount_minor": amount_minor,
                    "description": description,
                    "import_hash": import_hash,
                    "import_job_id": import_job_id,
                }
            )

        except Exception as e:
            error_key = f"row_{file_row_idx}"
            errors[error_key] = str(e)
            warnings.append(("import_row_error", {"row": file_row_idx, "error": str(e)}))

    return transactions_data, last_processed, errors, warnings


async def _process_batch(
    session: AsyncSession,
    job: ImportJob,
    batch: list[dict[str, str]],
    start_idx: int,
    currency: str,
    mapping: dict[str, str],
    categories_by_name: dict[str, Category],
    categories_by_id: dict[str, Category],
    rule_engine: RuleEngine,
    seen_keys: dict[_OrdinalKey, int],
) -> tuple[int, int, dict[str, str]]:
    """Process a batch of rows off the event loop, then bulk insert with ON CONFLICT DO NOTHING.

    Returns: (inserted_count, duplicates_count, errors_dict)
    """
    cat_info_by_name: dict[str, _CategoryInfo] = {
        name: (cat.id, cat.name, cat.kind) for name, cat in categories_by_name.items()
    }
    cat_info_by_id: dict[str, _CategoryInfo] = {
        cat_id: (cat.id, cat.name, cat.kind) for cat_id, cat in categories_by_id.items()
    }

    transactions_data, last_processed, errors, warnings = await asyncio.to_thread(
        _prepare_batch_sync,
        job.user_id,
        job.account_id,
        batch,
        start_idx,
        currency,
        mapping,
        cat_info_by_name,
        cat_info_by_id,
        rule_engine,
        seen_keys,
        job.id,
    )
    job.processed = last_processed

    for event_name, payload in warnings:
        match event_name:
            case "import_category_kind_mismatch":
                logger.warning("import_category_kind_mismatch", job_id=str(job.id), **payload)
            case "import_category_not_found":
                logger.warning("import_category_not_found", job_id=str(job.id), **payload)
            case "import_row_error":
                logger.warning("import_row_error", job_id=str(job.id), **payload)
            case _:
                logger.warning(
                    "import_row_warning", job_id=str(job.id), warning_type=event_name, **payload
                )

    if not transactions_data:
        return 0, 0, errors

    # Bulk insert in small chunks to avoid slow SQLAlchemy multi-row compilation on the loop.
    # The unique constraint uq_transactions_account_import_hash handles deduplication.
    inserted = 0
    chunk_size = 50
    for chunk_start in range(0, len(transactions_data), chunk_size):
        chunk = transactions_data[chunk_start : chunk_start + chunk_size]
        stmt = (
            pg_insert(Transaction)
            .values(chunk)
            .on_conflict_do_nothing(
                index_elements=["account_id", "import_hash"],
            )
            .returning(Transaction.id)
        )
        result = await session.execute(stmt)
        inserted += len(result.scalars().all())

    duplicates = len(transactions_data) - inserted

    return inserted, duplicates, errors


async def _process_rows(
    session: AsyncSession,
    job: ImportJob,
    rows: list[dict[str, str]],
    currency: str,
    mapping: dict[str, str],
    categories_by_name: dict[str, Category],
) -> dict[str, str]:
    """Process CSV rows in resumable batches of 500 backed by DB checkpoints."""
    job.total = len(rows)
    await session.flush()

    rule_engine = await _get_user_rule_engine(session, job.user_id)
    categories_by_id = await _get_user_categories_by_id(session, job.user_id)

    # Start from any errors persisted by previously committed batches.
    errors: dict[str, str] = dict(job.errors or {})
    seen_keys: dict[_OrdinalKey, int] = {}

    resume_batch = job.last_committed_batch + 1
    resume_start_idx = resume_batch * IMPORT_BATCH_SIZE
    if resume_start_idx > 0:
        await asyncio.to_thread(
            _advance_seen_keys_sync,
            rows[: min(resume_start_idx, len(rows))],
            currency,
            mapping,
            seen_keys,
        )

    for batch_idx, batch_start in enumerate(
        range(resume_start_idx, len(rows), IMPORT_BATCH_SIZE), start=resume_batch
    ):
        batch = rows[batch_start : batch_start + IMPORT_BATCH_SIZE]

        inserted, duplicates, batch_errors = await _process_batch(
            session,
            job,
            batch,
            batch_start,
            currency,
            mapping,
            categories_by_name,
            categories_by_id,
            rule_engine,
            seen_keys,
        )

        errors.update(batch_errors)
        job.errors = dict(errors)
        job.last_committed_batch = batch_idx
        await _recompute_job_counters(session, job, errors)

        # Persist batch checkpoint and rows atomically before publishing progress.
        await session.flush()
        await session.commit()

        await _publish_progress(job)

        logger.info(
            "import_batch_completed",
            job_id=str(job.id),
            batch_idx=batch_idx,
            batch_start=batch_start,
            batch_size=len(batch),
            inserted=inserted,
            duplicates=duplicates,
        )

    return errors


async def _publish_progress(job: ImportJob) -> None:
    """Publish import job progress to Redis Pub/Sub channel."""
    try:
        redis_client = await get_redis_client()
        channel = f"import:{job.user_id}"
        payload = {
            "job_id": str(job.id),
            "status": job.status,
            "total": job.total,
            "processed": job.processed,
            "inserted": job.inserted,
            "duplicates": job.duplicates,
            "errors_count": len(job.errors),
        }
        await redis_client.publish(channel, json.dumps(payload))
    except Exception as e:
        # Don't fail the import if Pub/Sub fails
        logger.warning("import_progress_publish_failed", job_id=str(job.id), error=str(e))


async def _finalize_job(
    session: AsyncSession, job: ImportJob, errors: dict[str, str]
) -> ImportResult:
    """Recalculate final counters from the database and finalize job status."""
    await _recompute_job_counters(session, job, errors)
    no_successes = job.inserted == 0 and job.duplicates == 0
    job.status = ImportStatus.FAILED if errors and no_successes else ImportStatus.DONE
    job.errors = dict(errors)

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


async def _mark_job_failed_on_final_attempt(
    session_factory: async_sessionmaker[AsyncSession],
    job_id: str,
    resolved_file_path: Path | None,
    exc: Exception,
) -> None:
    """Mark job FAILED and remove its uploaded file once arq retries are exhausted."""
    async with session_factory() as fail_session:
        failed_job = await _get_import_job(fail_session, UUID(job_id), for_update=True)
        if failed_job is None:
            return
        failed_job.status = ImportStatus.FAILED
        failed_errors = dict(failed_job.errors or {})
        failed_errors["fatal"] = str(exc)
        failed_job.errors = failed_errors
        if resolved_file_path is not None:
            await _cleanup_job_file(failed_job, resolved_file_path)
        await fail_session.flush()
        await fail_session.commit()
        await _publish_progress(failed_job)


async def process_csv_import(
    ctx: object,
    job_id: str,
    trace_context: dict[str, str] | None = None,
) -> ImportResult:
    """
    Process CSV import job.

    Expected mapping keys (all optional, defaults shown):
    - date: column for transaction date (default: "date")
    - description: column for description (default: "description")
    - amount: column for amount (default: "amount")
    - category: column for category name (optional)
    - type: column for transaction type "income"/"expense" (optional, inferred from amount sign)
    """
    async with traced_arq_job(
        "process_csv_import",
        ctx,
        trace_context=trace_context,
        attributes={"import.job_id": job_id},
    ):
        return await _run_process_csv_import(ctx, job_id)


async def _run_process_csv_import(ctx: object, job_id: str) -> ImportResult:
    session_factory = await get_worker_engine()
    async with _acquire_import_job_lock(job_id) as acquired:
        if not acquired:
            logger.info("import_job_locked_by_another_worker", job_id=job_id)
            return {"status": "skipped", "reason": "Job is already locked by another worker"}
        return await _execute_locked_csv_import(ctx, session_factory, job_id)


def import_job_lock_key(job_id: str) -> int:
    """Compute a stable signed 64-bit PostgreSQL advisory lock key for an import job."""
    digest = hashlib.blake2b(f"finance:import:{job_id}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


@asynccontextmanager
async def _acquire_import_job_lock(job_id: str) -> AsyncIterator[bool]:
    """Acquire a non-blocking session-level PostgreSQL advisory lock for job_id.

    Unlike row-level ``SELECT ... FOR UPDATE`` (which is released on the first
    per-batch ``commit()``), a session-level advisory lock stays held across
    every batch commit and is automatically released by PostgreSQL if the worker
    process crashes or drops its connection.
    """
    if _engine is None:
        raise RuntimeError("Worker engine is not initialized")

    lock_key = import_job_lock_key(job_id)
    async with _engine.connect() as raw_conn:
        lock_conn = await raw_conn.execution_options(isolation_level="AUTOCOMMIT")
        acquired = bool(
            await lock_conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": lock_key})
        )
        try:
            yield acquired
        finally:
            if acquired:
                with suppress(Exception):
                    await lock_conn.execute(
                        text("SELECT pg_advisory_unlock(:key)"), {"key": lock_key}
                    )


async def _execute_locked_csv_import(
    ctx: object,
    session_factory: async_sessionmaker[AsyncSession],
    job_id: str,
) -> ImportResult:
    resolved_file_path: Path | None = None
    terminal_cleanup_done = False

    async with session_factory() as session:
        try:
            # Initialize job
            job_or_error = await _init_job(session, UUID(job_id))
            if isinstance(job_or_error, dict):
                await session.commit()
                return job_or_error
            job = job_or_error

            # Validate file and account
            file_account = await _validate_file_and_account(session, job)
            if isinstance(file_account, dict):
                terminal_cleanup_done = True
                await session.commit()
                return file_account
            file_path, currency = file_account
            resolved_file_path = file_path

            # Read and parse CSV
            csv_result = await _read_and_parse_csv(file_path)
            if isinstance(csv_result, dict):
                job.status = ImportStatus.FAILED
                job.errors = {"encoding": str(csv_result["error"])}
                await _cleanup_job_file(job, file_path)
                terminal_cleanup_done = True
                await session.flush()
                await session.commit()
                await _publish_progress(job)
                return csv_result

            rows, _encoding, _delimiter = csv_result

            # Pre-load categories for this user
            categories = await _get_user_categories(session, job.user_id)

            # Process rows in batches
            errors = await _process_rows(session, job, rows, currency, job.mapping, categories)

            # Finalize job and remove uploaded file (for both done and failed outcomes).
            result = await _finalize_job(session, job, errors)
            job.file_path = None
            await session.flush()
            await session.commit()
            await _delete_file_async(file_path)
            logger.info("import_file_deleted", job_id=str(job.id), file_path=str(file_path))
            terminal_cleanup_done = True

            # Publish final progress
            await _publish_progress(job)
        except Exception as exc:
            await session.rollback()
            if not terminal_cleanup_done and _is_final_attempt(ctx):
                await _mark_job_failed_on_final_attempt(
                    session_factory, job_id, resolved_file_path, exc
                )
            raise
        else:
            return result


def _scan_expired_files_sync(upload_dir_str: str, cutoff_ts: float) -> list[Path]:
    """List regular files in upload_dir older than cutoff_ts (no traversal)."""
    upload_dir = Path(upload_dir_str)
    if not upload_dir.exists():
        return []
    resolved_dir = upload_dir.resolve()
    expired: list[Path] = []
    for entry in resolved_dir.iterdir():
        try:
            if not entry.is_file() or entry.is_symlink():
                continue
            resolved_entry = entry.resolve()
            if not resolved_entry.is_relative_to(resolved_dir):
                continue
            if resolved_entry.stat().st_mtime < cutoff_ts:
                expired.append(resolved_entry)
        except OSError:
            continue
    return expired


async def cleanup_orphan_import_files(
    ctx: object,
    max_age_hours: int = ORPHAN_IMPORT_MAX_AGE_HOURS,
) -> dict[str, int]:
    """Remove uploaded CSV files older than max_age_hours with no active import job."""
    async with traced_arq_job(
        "cleanup_orphan_import_files",
        ctx,
        attributes={"cleanup.max_age_hours": max_age_hours},
    ):
        return await _run_cleanup_orphan_import_files(ctx, max_age_hours)


async def _run_cleanup_orphan_import_files(
    ctx: object,
    max_age_hours: int = ORPHAN_IMPORT_MAX_AGE_HOURS,
) -> dict[str, int]:
    clock = _resolve_clock(ctx)
    cutoff = clock.now() - timedelta(hours=max_age_hours)
    upload_dir_str = get_settings().import_upload_dir

    expired_files = await asyncio.to_thread(
        _scan_expired_files_sync, upload_dir_str, cutoff.timestamp()
    )
    if not expired_files:
        return {"scanned": 0, "deleted": 0}

    session_factory = await get_worker_engine()
    async with session_factory() as session:
        stmt = select(ImportJob.file_path).where(
            ImportJob.file_path.is_not(None),
            ImportJob.status.in_((ImportStatus.PENDING, ImportStatus.RUNNING)),
            ImportJob.updated_at >= cutoff,
        )
        result = await session.execute(stmt)
        active_paths: set[str] = set()
        for raw_path in result.scalars().all():
            if raw_path:
                resolved = _resolve_upload_path(raw_path)
                if resolved is not None:
                    active_paths.add(str(resolved))

    deleted = 0
    for candidate in expired_files:
        if str(candidate) in active_paths:
            continue
        if await _delete_file_async(candidate):
            deleted += 1

    logger.info(
        "orphan_import_files_cleaned",
        scanned=len(expired_files),
        deleted=deleted,
        max_age_hours=max_age_hours,
    )
    return {"scanned": len(expired_files), "deleted": deleted}


_heartbeat_task: asyncio.Task[None] | None = None


async def write_worker_heartbeat(ctx: object | None = None) -> None:
    """Write the worker liveness heartbeat key in Redis with a bounded TTL."""
    clock = _resolve_clock(ctx)
    client = await get_redis_client()
    await client.set(
        WORKER_HEARTBEAT_KEY,
        clock.now().isoformat(),
        ex=WORKER_HEARTBEAT_TTL_SECONDS,
    )


async def _heartbeat_loop(ctx: object | None = None) -> None:
    """Periodically refresh the worker heartbeat key in Redis."""
    while True:
        try:
            await asyncio.sleep(WORKER_HEARTBEAT_INTERVAL_SECONDS)
            await write_worker_heartbeat(ctx)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("worker_heartbeat_write_failed", error=str(exc))


async def startup_worker(ctx: object) -> None:
    """Initialize logging, OpenTelemetry tracing, and Redis heartbeat for the arq worker."""
    global _heartbeat_task
    configure_logging()
    settings = get_settings()
    service_name = (
        settings.otel_service_name
        if settings.otel_service_name != "finance-api"
        else "finance-worker"
    )
    configure_telemetry(settings=settings, service_name=service_name)
    try:
        await write_worker_heartbeat(ctx)
    except Exception as exc:
        logger.warning("worker_heartbeat_initial_write_failed", error=str(exc))
    _heartbeat_task = asyncio.create_task(_heartbeat_loop(ctx))
    logger.info("worker_startup_complete", service_name=service_name)


async def shutdown_worker(ctx: object) -> None:
    """Clean up worker heartbeat, Redis, database engine, and telemetry resources."""
    global _heartbeat_task
    if _heartbeat_task is not None:
        _heartbeat_task.cancel()
        with suppress(asyncio.CancelledError):
            await _heartbeat_task
        _heartbeat_task = None
    try:
        client = await get_redis_client()
        await client.delete(WORKER_HEARTBEAT_KEY)
    except Exception as exc:
        logger.warning("worker_heartbeat_delete_failed", error=str(exc))
    await close_redis_client()
    await close_worker_engine()
    logger.info("worker_shutdown_complete")
    shutdown_telemetry()


# Worker settings will import this
WorkerFunctions = [process_csv_import]
