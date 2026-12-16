from pydantic import BaseModel, ConfigDict, Field


class AccountBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=100)
    type: str = Field(..., pattern="^(checking|savings|credit|cash)$")
    currency: str = Field(..., min_length=3, max_length=3, pattern="^[A-Z]{3}$")
    opening_balance_minor: int = Field(default=0)


class AccountCreate(AccountBase):
    pass


class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    type: str | None = Field(default=None, pattern="^(checking|savings|credit|cash)$")
    currency: str | None = Field(default=None, min_length=3, max_length=3, pattern="^[A-Z]{3}$")
    opening_balance_minor: int | None = None


class AccountOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    user_id: str
    name: str
    type: str
    currency: str
    opening_balance_minor: int
    current_balance_minor: int
    archived_at: str | None
    created_at: str
    updated_at: str


class AccountListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accounts: list[AccountOut]
    next_cursor: str | None = None
