from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from uuid import UUID


class SpendingReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_date: str
    to_date: str
    group_by: Literal["category", "month"] = "category"
    currency: str | None = None


class SpendingReportItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group: str
    amount_minor: int
    count: int


class SpendingReportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SpendingReportItem]
    total_minor: int


class CashflowReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    months: int = Field(default=12, ge=1, le=60)
    currency: str | None = None


class CashflowMonth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: str
    income_minor: int
    expense_minor: int
    net_minor: int


class CashflowReportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    months: list[CashflowMonth]