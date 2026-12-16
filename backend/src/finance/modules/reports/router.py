"""Reports API endpoints."""

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.logging import get_logger
from finance.db.engine import get_session
from finance.modules.auth.router import get_current_user
from finance.modules.reports.schemas import (
    CashflowReportResponse,
    SpendingReportResponse,
)
from finance.modules.reports.service import ReportsService

logger = get_logger(__name__)

router = APIRouter(prefix="/api/reports", tags=["reports"])


def get_reports_service(session: AsyncSession = Depends(get_session)) -> ReportsService:
    from finance.modules.reports.repository import ReportsRepository

    return ReportsService(ReportsRepository(session))


@router.get("/spending", response_model=SpendingReportResponse)
async def get_spending_report(
    from_date: str = Query(..., description="Start date (YYYY-MM-DD)"),
    to_date: str = Query(..., description="End date (YYYY-MM-DD)"),
    group_by: str = Query("category", pattern="^(category|month)$"),
    currency: str | None = Query(None, pattern="^[A-Z]{3}$"),
    user=Depends(get_current_user),
    service: ReportsService = Depends(get_reports_service),
) -> SpendingReportResponse:
    """
    Get spending report grouped by category or month.
    
    - **from_date**: Start date (YYYY-MM-DD), inclusive
    - **to_date**: End date (YYYY-MM-DD), inclusive
    - **group_by**: "category" or "month"
    - **currency**: Optional ISO 4217 currency filter (e.g., "EUR", "USD")
    
    Returns spending grouped by category or month, separated by currency.
    Different currencies are never summed together.
    """
    from_date_obj = date.fromisoformat(from_date)
    _ = date.fromisoformat(to_date)

    items_data = await service.get_spending_report(
        user.id, from_date_obj, date.fromisoformat(to_date), group_by, currency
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
    user=Depends(get_current_user),
    service: ReportsService = Depends(get_reports_service),
) -> CashflowReportResponse:
    """
    Get cashflow report for the last N months.
    
    - **months**: Number of months to include (1-60)
    - **currency**: Optional ISO 4217 currency filter
    
    Returns cashflow per month, separated by currency.
    Different currencies are never summed together.
    """
    months_data = await service.get_cashflow_report(
        user.id, months, currency
    )

    months_list = [
        CashflowMonth(
            month=item["month"],
            income_minor=item["income_minor"],
            expense_minor=item["expense_minor"],
            net_minor=item["net_minor"],
        )
        for item in months_data
    ]

    return CashflowReportResponse(months=months_list)