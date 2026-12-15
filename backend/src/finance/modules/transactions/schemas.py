from pydantic import BaseModel, ConfigDict, Field
from typing import Annotated
from uuid import UUID


class TransactionBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID
    booked_on: str  # ISO date string
    amount_minor: int = Field(..., description="Signed amount in minor units (positive = income, negative = expense)")
    description: str = Field(..., min_length=1, max_length=500)
    category_id: UUID | None = None
    notes: str | None = None


class TransactionCreate(TransactionBase):
    pass


class TransactionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booked_on: str | None = None
    amount_minor: int | None = None
    description: str | None = Field(default=None, min_length=1, max_length=500)
    category_id: UUID | None = None
    notes: str | None = None


class TransactionOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    user_id: str
    account_id: str
    booked_on: str
    amount_minor: int
    description: str
    category_id: str | None
    transfer_id: str | None
    import_hash: str | None
    notes: str | None
    created_at: str
    updated_at: str


class TransactionListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transactions: list[TransactionOut]
    next_cursor: str | None = None


class CursorParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cursor: str | None = None
    limit: int = Field(default=50, ge=1, le=200)


class TransactionFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    category_id: UUID | None = None
    from_date: str | None = None  # ISO date
    to_date: str | None = None    # ISO date
    q: str | None = None          # Search in description
    uncategorized: bool | None = None