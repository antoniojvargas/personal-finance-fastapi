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


# CategoryRule schemas
class CategoryRuleBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pattern: str = Field(
        ..., min_length=1, max_length=200,
        description="Pattern for matching (contains or regex)"
    )
    match_type: str = Field(
        ..., pattern="^(contains|regex)$",
        description="Match type: contains or regex"
    )
    category_id: UUID
    priority: int = Field(
        default=0, ge=0, le=1000,
        description="Higher priority = evaluated first"
    )


class CategoryRuleCreate(CategoryRuleBase):
    pass


class CategoryRuleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pattern: str | None = Field(default=None, min_length=1, max_length=200)
    match_type: str | None = Field(default=None, pattern="^(contains|regex)$")
    category_id: UUID | None = None
    priority: int | None = Field(default=None, ge=0, le=1000)


class CategoryRuleOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    user_id: str
    pattern: str
    match_type: str
    category_id: str
    priority: int
    created_at: str
    updated_at: str


class CategoryRuleListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: list[CategoryRuleOut]


class RulesApplyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categorized_count: int = Field(..., description="Number of transactions that were categorized")
    message: str = Field(..., description="Human-readable summary")
