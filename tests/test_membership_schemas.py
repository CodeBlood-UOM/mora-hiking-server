from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.schemas.membership import (
    MemberProfileUpdate,
    AdminMembershipStatusUpdate,
    AdminPaymentStatusUpdate,
    MembershipApplicationCreate,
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

# ============================================================
# MEMBERSHIP APPLICATION SCHEMA TESTS
# ============================================================


def test_valid_membership_application():
    application = MembershipApplicationCreate(
        category_id=1,
        full_name="  Test Member  ",
        phone="0771234567",
        university_id="  230001A  ",
        faculty="Information Technology",
        department="Information Technology",
        batch="2023",
        date_of_birth=date(2004, 1, 15),
        emergency_contact_name="Test Contact",
        emergency_contact_phone="0711234567",
    )

    assert application.category_id == 1
    assert application.full_name == "Test Member"
    assert application.phone == "0771234567"
    assert application.university_id == "230001A"
    assert application.faculty == "Information Technology"
    assert application.department == "Information Technology"
    assert application.batch == "2023"
    assert application.date_of_birth == date(2004, 1, 15)
    assert application.emergency_contact_name == "Test Contact"
    assert application.emergency_contact_phone == "0711234567"


def test_application_accepts_optional_profile_fields():
    application = MembershipApplicationCreate(
        category_id=1,
        full_name="Test Member",
    )

    assert application.category_id == 1
    assert application.university_id is None
    assert application.phone is None
    assert application.date_of_birth is None


def test_application_requires_category_id():
    with pytest.raises(ValidationError):
        MembershipApplicationCreate(
            full_name="Test Member",
        )


def test_application_requires_full_name():
    with pytest.raises(ValidationError):
        MembershipApplicationCreate(
            category_id=1,
        )


@pytest.mark.parametrize(
    "category_id",
    [0, -1, "1", 1.5, True, None],
)
def test_application_rejects_invalid_category_id(category_id):
    with pytest.raises(ValidationError):
        MembershipApplicationCreate(
            category_id=category_id,
            full_name="Test Member",
        )


@pytest.mark.parametrize(
    "university_id",
    ["", "   ", "A" * 41],
)
def test_application_rejects_invalid_university_id(university_id):
    with pytest.raises(ValidationError):
        MembershipApplicationCreate(
            category_id=1,
            full_name="Test Member",
            university_id=university_id,
        )


@pytest.mark.parametrize(
    "field, value",
    [
        ("full_name", "A"),
        ("phone", "abc123"),
        ("emergency_contact_phone", "invalid"),
        ("date_of_birth", date.today() + timedelta(days=1)),
        ("faculty", "A" * 121),
        ("department", "A" * 121),
        ("batch", "A" * 21),
        ("emergency_contact_name", "A" * 121),
    ],
)
def test_application_inherits_profile_validation(field, value):
    payload = {
        "category_id": 1,
        "full_name": "Test Member",
    }

    payload[field] = value

    with pytest.raises(ValidationError):
        MembershipApplicationCreate.model_validate(payload)


@pytest.mark.parametrize(
    "field, value",
    [
        ("user_id", 999),
        ("email", "another@example.com"),
        ("password", "TestPassword123"),
        ("password_hash", "fake-hash"),
        ("membership_id", 100),
        ("membership_status", "ACTIVE"),
        ("membership_fee", "0.00"),
        ("amount_due", "0.00"),
        ("fee_id", 200),
        ("fee_status", "PAID"),
        ("payment_status", "VERIFIED"),
        ("start_date", "2026-01-01"),
        ("end_date", "2030-01-01"),
        ("account_status", "ACTIVE"),
        ("is_confirmed", True),
        ("role", "ADMIN"),
        ("roles", ["ADMIN"]),
    ],
)
def test_application_rejects_protected_fields(field, value):
    with pytest.raises(ValidationError) as error:
        MembershipApplicationCreate.model_validate(
            {
                "category_id": 1,
                "full_name": "Test Member",
                field: value,
            }
        )

    assert error.value.errors()[0]["type"] == "extra_forbidden"