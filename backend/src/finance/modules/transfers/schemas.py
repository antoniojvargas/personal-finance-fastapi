from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TransferCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_account_id: UUID
    to_account_id: UUID
    booked_on: str  # ISO date
    from_amount_minor: int = Field(..., description="Negative amount for source account")
    to_amount_minor: int = Field(..., description="Positive amount for destination account")
    description: str = Field(..., min_length=1, max_length=500)
    category_id: UUID | None = None
    notes: str | None = None


class TransferUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booked_on: str | None = None
    from_amount_minor: int | None = None
    to_amount_minor: int | None = None
    description: str | None = Field(default=None, min_length=1, max_length=500)
    category_id: UUID | None = None
    notes: str | None = None


class TransferOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_id: str
    booked_on: str
    description: str
    category_id: str | None
    notes: str | None
    from_transaction: "TransferTransactionOut"
    to_transaction: "TransferTransactionOut"
    created_at: str
    updated_at: str


class TransferTransactionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    account_id: str
    account_name: str
    account_currency: str
    amount_minor: int
    booked_on: str


class TransferListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfers: list[TransferOut]
    next_cursor: str | None = None


class TransferFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    category_id: UUID | None = None
    from_date: str | None = None
    to_date: str | None = None
    q: str | None = None
    cursor: str | None = None
    limit: int = Field(default=50, ge=1, le=200)


TransferOut.model_rebuild()
