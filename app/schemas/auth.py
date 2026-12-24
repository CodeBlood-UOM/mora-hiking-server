from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    """Input payload for POST /api/v1/auth/register."""

    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=30)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters")
        return cleaned


class LoginRequest(BaseModel):
    """Input payload for POST /api/v1/auth/login."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    """JWT access token returned on successful login."""

    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    """Public user response model (excludes password_hash)."""

    model_config = ConfigDict(from_attributes=True)

    user_id: int
    full_name: str
    email: EmailStr
    phone: str | None
    account_status: str
    is_confirmed: bool
    roles: list[str]
    created_at: datetime

    @field_validator("roles", mode="before")
    @classmethod
    def normalize_roles(cls, value: object) -> list[str]:
        """Convert SQLAlchemy Role objects into a list of role name strings."""
        if not value:
            return []
        return [
            item.role_name if hasattr(item, "role_name") else str(item)
            for item in value  # type: ignore[union-attr]
        ]
