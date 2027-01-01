from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.membership_constants import (
    MembershipStatus,
    MembershipFeeStatus,
    MembershipPaymentStatus,
)


class MemberProfileUpdate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    faculty: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    batch: str | None = Field(default=None, max_length=20)
    date_of_birth: date | None = None
    emergency_contact_name: str | None = Field(
        default=None,
        max_length=120,
    )
    emergency_contact_phone: str | None = Field(
        default=None,
        max_length=30,
    )

    @field_validator(
        "phone",
        "emergency_contact_phone",
        mode="before",
    )
    @classmethod
    def validate_phone(cls, value):
        if value is None:
            return None

        if not isinstance(value, str):
            raise ValueError("Phone number must be a string")

        value = value.strip()

        if not value:
            return None

        digits = value.removeprefix("+").replace(" ", "").replace("-", "")

        if not digits.isascii() or not digits.isdigit():
            raise ValueError("Invalid phone number")

        if not 7 <= len(digits) <= 15:
            raise ValueError("Phone number must contain 7 to 15 digits")

        return value

    @field_validator("date_of_birth")
    @classmethod
    def validate_date_of_birth(cls, value):
        if value is not None and value >= date.today():
            raise ValueError("Date of birth must be in the past")

        return value


class MembershipApplicationCreate(MemberProfileUpdate):
    """Validated data for an initial membership application."""

    category_id: int = Field(gt=0, strict=True)

    university_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=40,
    )


class MembershipCategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    category_id: int
    category_name: str
    description: str | None
    membership_fee: Decimal
    duration_months: int | None
    is_active: bool


class MembershipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    membership_id: int
    membership_status: MembershipStatus
    start_date: date | None
    end_date: date | None
    created_at: datetime
    category: MembershipCategoryResponse


class MembershipPaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    payment_id: int
    amount_paid: Decimal
    payment_method: str
    payment_reference: str | None
    payment_status: MembershipPaymentStatus
    paid_at: datetime | None
    verified_at: datetime | None


class MembershipFeeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    fee_id: int
    amount_due: Decimal
    due_date: date | None
    fee_status: MembershipFeeStatus
    payments: list[MembershipPaymentResponse] = Field(
        default_factory=list
    )


class MembershipApplicationResponse(BaseModel):
    """Membership and fee created by a successful application."""

    membership: MembershipResponse
    fee: MembershipFeeResponse


class MemberProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    full_name: str
    email: str
    phone: str | None

    university_id: str | None
    faculty: str | None
    department: str | None
    batch: str | None
    date_of_birth: date | None
    emergency_contact_name: str | None
    emergency_contact_phone: str | None

    created_at: datetime

    membership: MembershipResponse | None = None

class AdminMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    full_name: str
    email: str
    university_id: str | None

    membership: MembershipResponse

    fees: list[MembershipFeeResponse] = Field(
        default_factory=list
    )

class AdminMembershipStatusUpdate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    membership_status: Literal[
        MembershipStatus.ACTIVE,
        MembershipStatus.REJECTED,
    ]

    change_reason: str | None = Field(
        default=None,
        max_length=500,
    )


class AdminPaymentStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_status: Literal[
        MembershipPaymentStatus.VERIFIED,
        MembershipPaymentStatus.REJECTED,
    ]

class MembershipActivitySummary(BaseModel):
    """Summary of the member's current or latest membership."""

    membership_id: int
    membership_status: MembershipStatus
    category_name: str


class MembershipActivityEvent(BaseModel):
    """A single recorded event in the membership journey."""

    event_id: str

    event_type: Literal[
        "ACCOUNT_CREATED",
        "APPLICATION_SUBMITTED",
        "FEE_CREATED",
        "PAYMENT_RECORDED",
        "PAYMENT_VERIFIED",
        "STATUS_CHANGED",
    ]

    title: str
    description: str
    occurred_at: datetime
    membership_id: int | None = None


class MembershipActivityResponse(BaseModel):
    """Membership summary and chronological activity records."""

    membership: MembershipActivitySummary | None = None

    events: list[MembershipActivityEvent] = Field(
        default_factory=list
    )