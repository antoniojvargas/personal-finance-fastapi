from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class BudgetBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: UUID
    month: str  # YYYY-MM format
    limit_minor: int = Field(..., ge=0)


class BudgetCreate(BudgetBase):
    pass


class BudgetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit_minor: int | None = Field(default=None, ge=0)


class BudgetOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    user_id: str
    category_id: str
    category_name: str
    month: str
    limit_minor: int
    spent_minor: int = 0
    remaining_minor: int = 0
    created_at: str
    updated_at: str


class BudgetListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budgets: list[BudgetOut]
