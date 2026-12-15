from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CategoryBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=100)
    kind: str = Field(..., pattern="^(expense|income)$")
    parent_id: UUID | None = None


class CategoryCreate(CategoryBase):
    pass


class CategoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    kind: str | None = Field(default=None, pattern="^(expense|income)$")
    parent_id: UUID | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    user_id: str
    parent_id: str | None
    name: str
    kind: str
    created_at: str
    updated_at: str


class CategoryTreeOut(CategoryOut):
    children: list["CategoryTreeOut"] = []


CategoryTreeOut.model_rebuild()
