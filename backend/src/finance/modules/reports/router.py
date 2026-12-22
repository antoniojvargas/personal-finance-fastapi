"""Reports API endpoints."""

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.clock import Clock, get_clock
from finance.core.logging import get_logger
from finance.core.openapi import generate_unique_operation_id
from finance.db.engine import get_session
from finance.modules.auth.router import get_current_user
from finance.modules.reports.schemas import (
    CashflowMonth,
    CashflowReportResponse,
    SpendingReportItem,
    SpendingReportResponse,
)
from finance.modules.reports.service import ReportsService

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/reports",
    tags=["reports"],
    generate_unique_id_function=generate_unique_operation_id,
)


def get_reports_service(
    session: AsyncSession = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> ReportsService:
    from finance.modules.reports.repository import ReportsRepository

    return ReportsService(ReportsRepository(session, clock=clock))


@router.get("/spending", response_model=SpendingReportResponse)
async def get_spending_report(
    from_: str = Query(..., alias="from", description="Start date (YYYY-MM-DD)"),
    to: str = Query(..., alias="to", description="End date (YYYY-MM-DD)"),
    group_by: str = Query("category", pattern="^(category|month)$"),
    currency: str | None = Query(None, pattern="^[A-Z]{3}$"),
    user=Depends(get_current_user),
    service: ReportsService = Depends(get_reports_service),
) -> SpendingReportResponse:
    """
    Get spending report grouped by category or month.

    - **from**: Start date (YYYY-MM-DD), inclusive
    - **to**: End date (YYYY-MM-DD), inclusive
    - **group_by**: "category" or "month"
    - **currency**: Optional ISO 4217 currency filter (e.g., "EUR", "USD")

    Returns spending grouped by category or month, separated by currency.
    Different currencies are never summed together.
    """
    from_date_obj = date.fromisoformat(from_)
    to_date_obj = date.fromisoformat(to)

    items_data = await service.get_spending_report(
        user.id, from_date_obj, to_date_obj, group_by, currency, user_tz=user.timezone
    )

    items = [
        SpendingReportItem(
            group=item["group"],
            amount_minor=item["amount_minor"],
            count=item["count"],
        )
        for item in items_data
    ]

    total = sum(item["amount_minor"] for item in items_data)

    return SpendingReportResponse(items=items, total_minor=total)


@router.get("/cashflow", response_model=CashflowReportResponse)
async def get_cashflow_report(
    months: int = Query(12, ge=1, le=60, description="Number of months to include"),
    currency: str | None = Query(None, pattern="^[A-Z]{3}$", description="ISO 4217 currency code"),
    reference_date: str | None = Query(
        None, description="Reference date for month calculation (YYYY-MM-DD, for testing)"
    ),
    user=Depends(get_current_user),
    service: ReportsService = Depends(get_reports_service),
) -> CashflowReportResponse:
    """
    Get cashflow report for the last N months.

    - **months**: Number of months to include (1-60)
    - **currency**: Optional ISO 4217 currency filter
    - **reference_date**: Reference date for month calculation (YYYY-MM-DD, for testing)

    Returns cashflow per month, separated by currency.
    Different currencies are never summed together.
    """
    ref_date = date.fromisoformat(reference_date) if reference_date else None
    months_data = await service.get_cashflow_report(
        user.id, months, currency, ref_date, user_tz=user.timezone
    )

    months_list = [
        CashflowMonth(
            month=item["month"],
            income_minor=item["income_minor"],
            expense_minor=item["expense_minor"],
            net_minor=item["net_minor"],
            currency=item["currency"],
        )
        for item in months_data
    ]

    return CashflowReportResponse(months=months_list)
