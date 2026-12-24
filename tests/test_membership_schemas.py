from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.schemas.membership import (
    MemberProfileUpdate,
    AdminMembershipStatusUpdate,
    AdminPaymentStatusUpdate,
)


def test_valid_profile_update():
    profile = MemberProfileUpdate(
        full_name="  Test Member  ",
        phone="0771234567",
        faculty="Engineering",
    )

    assert profile.full_name == "Test Member"
    assert profile.phone == "0771234567"
    assert profile.faculty == "Engineering"


def test_invalid_phone_number():
    with pytest.raises(ValidationError):
        MemberProfileUpdate(
            full_name="Test Member",
            phone="abc123",
        )


def test_invalid_full_name():
    with pytest.raises(ValidationError):
        MemberProfileUpdate(full_name="A")


def test_future_date_of_birth():
    with pytest.raises(ValidationError):
        MemberProfileUpdate(
            full_name="Test Member",
            date_of_birth=date.today() + timedelta(days=1),
        )


@pytest.mark.parametrize(
    "field, value",
    [
        ("university_id", "240001"),
        ("email", "test@example.com"),
        ("membership_status", "ACTIVE"),
        ("category_id", 2),
        ("account_status", "ACTIVE"),
        ("payment_status", "VERIFIED"),
        ("role", "admin"),
    ],
)
def test_protected_profile_fields(field, value):
    with pytest.raises(ValidationError) as error:
        MemberProfileUpdate.model_validate(
            {
                "full_name": "Test Member",
                field: value,
            }
        )

    assert error.value.errors()[0]["type"] == "extra_forbidden"


@pytest.mark.parametrize("status", ["ACTIVE", "REJECTED"])
def test_valid_membership_status(status):
    result = AdminMembershipStatusUpdate(
        membership_status=status
    )

    assert result.membership_status == status


def test_invalid_membership_status():
    with pytest.raises(ValidationError):
        AdminMembershipStatusUpdate(
            membership_status="EXPIRED"
        )


@pytest.mark.parametrize("status", ["VERIFIED", "REJECTED"])
def test_valid_payment_status(status):
    result = AdminPaymentStatusUpdate(
        payment_status=status
    )

    assert result.payment_status == status


def test_invalid_payment_status():
    with pytest.raises(ValidationError):
        AdminPaymentStatusUpdate(
            payment_status="SUBMITTED"
        )