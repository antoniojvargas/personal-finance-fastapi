from pydantic import BaseModel, ConfigDict


class SpendingReportItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group: str
    amount_minor: int
    count: int


class SpendingReportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SpendingReportItem]
    total_minor: int


class CashflowMonth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: str
    income_minor: int
    expense_minor: int
    net_minor: int
    currency: str


class CashflowReportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    months: list[CashflowMonth]
