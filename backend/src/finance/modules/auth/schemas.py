from pydantic import BaseModel, ConfigDict, EmailStr, Field


class MagicLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(..., description="Email address to send magic link to")


class MagicLinkResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(default="If the email exists, a magic link has been sent")


class VerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=1, description="Magic link token")


class VerifyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(default="Login successful")


class MeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    email: str
    display_name: str
    base_currency: str
    timezone: str
    created_at: str


class LogoutResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(default="Logged out successfully")
