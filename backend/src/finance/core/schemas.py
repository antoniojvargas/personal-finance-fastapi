"""Core shared schemas."""

from pydantic import BaseModel, ConfigDict


class ErrorDetail(BaseModel):
    """Single error detail."""

    model_config = ConfigDict(extra="forbid")

    field: str | None = None
    issue: str


class ErrorResponse(BaseModel):
    """Standard error response envelope."""

    model_config = ConfigDict(extra="forbid")

    error: "ErrorBody"


class ErrorBody(BaseModel):
    """Error body."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    details: list[ErrorDetail] = []


# Rebuild to resolve forward reference
ErrorResponse.model_rebuild()
