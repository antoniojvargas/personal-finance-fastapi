from pydantic import BaseModel, ConfigDict, Field
from uuid import UUID


class ImportPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_path: str
    encoding: str | None = None
    delimiter: str | None = None


class ImportPreviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headers: list[str]
    rows: list[list[str]]
    suggested_mapping: dict[str, str]


class ImportCreateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    import_id: str
    status: str


class ImportStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    user_id: str
    account_id: str
    status: str
    total: int
    processed: int
    inserted: int
    duplicates: int
    errors: dict
    mapping: dict
    file_path: str | None
    created_at: str
    updated_at: str