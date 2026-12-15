from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.logging import get_logger
from finance.db.engine import get_session
from finance.modules.reports.schemas import (
    CashflowReportRequest,
    CashflowReportResponse,
    CashflowMonth,
    SpendingReportRequest,
    SpendingReportResponse,
    SpendingReportItem,
)

logger = get_logger(__name__)

router = APIRouter(prefix="/api/reports", tags=["reports"])


async def get_current_user_id() -> UUID:
    from uuid import uuid4
    return uuid4()


@router.get("/spending", response_model=SpendingReportResponse)
async def get_spending_report(
    from_date: str = Query(...),
    to_date: str = Query(...),
    group_by: str = Query("category", pattern="^(category|month)$"),
    currency: str | None = Query(None),
    user_id: UUID = Depends(get_current_user_id),
) -> SpendingReportResponse:
    # Placeholder implementation
    # In reality, this would query the database with proper aggregation
    return SpendingReportResponse(items=[], total_minor=0)


@router.get("/cashflow", response_model=CashflowReportResponse)
async def get_cashflow_report(
    months: int = Query(12, ge=1, le=60),
    currency: str | None = Query(None),
    user_id: UUID = Depends(get_current_user_id),
) -> CashflowReportResponse:
    # Placeholder implementation
    return CashflowReportResponse(months=[])