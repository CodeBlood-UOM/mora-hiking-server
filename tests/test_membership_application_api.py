from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func, event
from sqlalchemy.exc import SQLAlchemyError

from app.main import app
from app.core.database import get_db
from app.core.auth_constants import RoleName
from app.core.config import settings
from app.core.security import ALGORITHM, create_access_token
from app.deps import get_current_user

from app.db.models import (
    User,
    Role,
    UserRole,
    MemberProfile,
    Membership,
    MembershipCategory,
    MembershipFee,
    MembershipPayment,
)


APPLICATION_URL = "/api/v1/membership/applications"


# ============================================================
# TEST FIXTURES
# ============================================================


@pytest.fixture
def create_user(db):
    def factory(account_status="PENDING"):
        user = User(
            full_name="Original Test Member",
            email=f"application.{uuid4().hex}@example.com",
            password_hash="test-password-hash",
            phone="0771111111",
            account_status=account_status,
            is_confirmed=False,
        )

        db.add(user)
        db.flush()

        return user

    return factory


@pytest.fixture
def create_category(db):
    def factory(
        fee=Decimal("1500.00"),
        duration_months=12,
        is_active=True,
    ):
        category = MembershipCategory(
            category_name=f"Application Test {uuid4().hex}",
            description="Membership application test category",
            membership_fee=fee,
            duration_months=duration_months,
            is_active=is_active,
        )

        db.add(category)
        db.flush()

        return category

    return factory


@pytest.fixture
def applicant(create_user):
    return create_user()


@pytest.fixture
def category(create_category):
    return create_category()


@pytest.fixture
def client(db, monkeypatch):
    def override_get_db():
        yield db

    monkeypatch.setitem(
        app.dependency_overrides,
        get_db,
        override_get_db,
    )

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as test_client:
        yield test_client


@pytest.fixture
def authenticate_as(monkeypatch):
    def authenticate(user):
        monkeypatch.setitem(
            app.dependency_overrides,
            get_current_user,
            lambda: user,
        )

    return authenticate


# ============================================================
# TEST HELPERS
# ============================================================


def make_application_payload(category_id, **overrides):
    payload = {
        "category_id": category_id,
        "full_name": "Updated Test Member",
        "phone": "0772222222",
        "university_id": f"TEST-{uuid4().hex[:12]}",
        "faculty": "Information Technology",
        "department": "Information Technology",
        "batch": "2023",
        "date_of_birth": "2004-01-15",
        "emergency_contact_name": "Emergency Contact",
        "emergency_contact_phone": "0713333333",
    }

    payload.update(overrides)

    return payload


def assert_no_application_records(db, user_id):
    db.expire_all()

    assert db.get(MemberProfile, user_id) is None

    memberships = db.scalars(
        select(Membership).where(
            Membership.user_id == user_id
        )
    ).all()

    assert memberships == []


def count_membership_fees(db):
    return db.scalar(
        select(func.count()).select_from(MembershipFee)
    )


def count_membership_payments(db):
    return db.scalar(
        select(func.count()).select_from(MembershipPayment)
    )

# ============================================================
# SUCCESSFUL APPLICATIONS
# ============================================================


def test_submit_annual_membership_application(
    db,
    client,
    applicant,
    category,
    authenticate_as,
):
    user_id = applicant.user_id
    category_id = category.category_id

    original_email = applicant.email
    original_password_hash = applicant.password_hash

    # Preserve the original account and category.
    db.commit()

    authenticate_as(applicant)

    payload = make_application_payload(category_id)

    fees_before = count_membership_fees(db)
    payments_before = count_membership_payments(db)

    response = client.post(
        APPLICATION_URL,
        json=payload,
    )

    assert response.status_code == 201, response.text

    body = response.json()

    membership_data = body["membership"]
    fee_data = body["fee"]

    assert membership_data["membership_status"] == "PENDING"
    assert membership_data["start_date"] is None
    assert membership_data["end_date"] is None

    assert (
        membership_data["category"]["category_id"]
        == category_id
    )

    assert (
        membership_data["category"]["duration_months"]
        == 12
    )

    assert Decimal(fee_data["amount_due"]) == Decimal("1500.00")
    assert fee_data["fee_status"] == "PENDING"
    assert fee_data["due_date"] is None
    assert fee_data["payments"] == []

    db.expire_all()

    # Verify user information.
    saved_user = db.get(User, user_id)

    assert saved_user.full_name == payload["full_name"]
    assert saved_user.phone == payload["phone"]

    # Protected account information remains unchanged.
    assert saved_user.email == original_email
    assert saved_user.password_hash == original_password_hash
    assert saved_user.account_status == "PENDING"
    assert saved_user.is_confirmed is False

    # Verify member profile information.
    profile = db.get(MemberProfile, user_id)

    assert profile is not None
    assert profile.university_id == payload["university_id"]
    assert profile.faculty == payload["faculty"]
    assert profile.department == payload["department"]
    assert profile.batch == payload["batch"]
    assert profile.date_of_birth == date(2004, 1, 15)

    assert (
        profile.emergency_contact_name
        == payload["emergency_contact_name"]
    )

    assert (
        profile.emergency_contact_phone
        == payload["emergency_contact_phone"]
    )

    # Verify membership information.
    membership = db.get(
        Membership,
        membership_data["membership_id"],
    )

    assert membership is not None
    assert membership.user_id == user_id
    assert membership.category_id == category_id
    assert membership.membership_status == "PENDING"
    assert membership.start_date is None
    assert membership.end_date is None

    # Verify fee information.
    fee = db.get(
        MembershipFee,
        fee_data["fee_id"],
    )

    assert fee is not None
    assert fee.membership_id == membership.membership_id
    assert fee.amount_due == Decimal("1500.00")
    assert fee.fee_status == "PENDING"

    assert count_membership_fees(db) == fees_before + 1
    assert count_membership_payments(db) == payments_before


def test_submit_lifetime_membership_application(
    db,
    client,
    applicant,
    create_category,
    authenticate_as,
):
    category = create_category(
        fee=Decimal("5000.00"),
        duration_months=None,
    )

    category_id = category.category_id

    db.commit()

    authenticate_as(applicant)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
    )

    assert response.status_code == 201, response.text

    body = response.json()

    assert body["membership"]["membership_status"] == "PENDING"

    assert (
        body["membership"]["category"]["duration_months"]
        is None
    )

    assert body["membership"]["start_date"] is None
    assert body["membership"]["end_date"] is None

    assert Decimal(body["fee"]["amount_due"]) == Decimal("5000.00")
    assert body["fee"]["fee_status"] == "PENDING"


def test_application_uses_exact_database_fee(
    db,
    client,
    applicant,
    create_category,
    authenticate_as,
):
    category = create_category(
        fee=Decimal("1750.75"),
    )

    category_id = category.category_id

    db.commit()

    authenticate_as(applicant)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
    )

    assert response.status_code == 201, response.text

    assert (
        Decimal(response.json()["fee"]["amount_due"])
        == Decimal("1750.75")
    )


def test_application_accepts_optional_university_id(
    db,
    client,
    applicant,
    category,
    authenticate_as,
):
    user_id = applicant.user_id
    category_id = category.category_id

    db.commit()

    authenticate_as(applicant)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(
            category_id,
            university_id=None,
        ),
    )

    assert response.status_code == 201, response.text

    db.expire_all()

    profile = db.get(MemberProfile, user_id)

    assert profile is not None
    assert profile.university_id is None

# ============================================================
# AUTHENTICATION AND REQUEST VALIDATION
# ============================================================


def test_application_requires_authentication(
    db,
    client,
    applicant,
    category,
):
    user_id = applicant.user_id
    category_id = category.category_id

    db.commit()

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
    )

    assert response.status_code == 401, response.text

    assert_no_application_records(db, user_id)


def test_application_rejects_invalid_token(
    db,
    client,
    applicant,
    category,
):
    user_id = applicant.user_id
    category_id = category.category_id

    db.commit()

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
        headers={
            "Authorization": "Bearer invalid-token",
        },
    )

    assert response.status_code == 401, response.text

    assert_no_application_records(db, user_id)


@pytest.mark.parametrize(
    "field, value",
    [
        ("category_id", 0),
        ("full_name", "A"),
        ("phone", "invalid"),
        ("university_id", ""),
        ("emergency_contact_phone", "invalid"),
        ("membership_status", "ACTIVE"),
        ("amount_due", "0.00"),
        ("payment_status", "VERIFIED"),
        ("user_id", 999999),
    ],
)
def test_application_rejects_invalid_payload(
    db,
    client,
    applicant,
    category,
    authenticate_as,
    field,
    value,
):
    user_id = applicant.user_id
    category_id = category.category_id

    db.commit()

    authenticate_as(applicant)

    payload = make_application_payload(category_id)
    payload[field] = value

    fees_before = count_membership_fees(db)

    response = client.post(
        APPLICATION_URL,
        json=payload,
    )

    assert response.status_code == 422, response.text

    assert_no_application_records(db, user_id)

    assert count_membership_fees(db) == fees_before


def test_application_rejects_missing_category(
    db,
    client,
    applicant,
    authenticate_as,
):
    user_id = applicant.user_id

    missing_category_id = (
        db.scalar(
            select(func.max(MembershipCategory.category_id))
        ) or 0
    ) + 1

    db.commit()

    authenticate_as(applicant)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(missing_category_id),
    )

    assert response.status_code == 404, response.text

    assert_no_application_records(db, user_id)


def test_application_rejects_inactive_category(
    db,
    client,
    applicant,
    create_category,
    authenticate_as,
):
    user_id = applicant.user_id

    category = create_category(is_active=False)
    category_id = category.category_id

    db.commit()

    authenticate_as(applicant)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
    )

    assert response.status_code == 409, response.text

    assert_no_application_records(db, user_id)


def test_application_rejects_unconfigured_fee(
    db,
    client,
    applicant,
    create_category,
    authenticate_as,
):
    user_id = applicant.user_id

    category = create_category(
        fee=Decimal("0.00"),
    )

    category_id = category.category_id

    db.commit()

    authenticate_as(applicant)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
    )

    assert response.status_code == 409, response.text

    assert_no_application_records(db, user_id)

# ============================================================
# DUPLICATE APPLICATION PROTECTION
# ============================================================


def test_repeated_application_does_not_create_duplicates(
    db,
    client,
    applicant,
    category,
    authenticate_as,
):
    user_id = applicant.user_id
    category_id = category.category_id

    db.commit()

    authenticate_as(applicant)

    payload = make_application_payload(category_id)

    fees_before = count_membership_fees(db)

    first_response = client.post(
        APPLICATION_URL,
        json=payload,
    )

    assert first_response.status_code == 201, first_response.text

    second_response = client.post(
        APPLICATION_URL,
        json=payload,
    )

    assert second_response.status_code == 409, second_response.text

    db.expire_all()

    memberships = db.scalars(
        select(Membership).where(
            Membership.user_id == user_id
        )
    ).all()

    assert len(memberships) == 1
    assert memberships[0].membership_status == "PENDING"

    assert count_membership_fees(db) == fees_before + 1


def test_application_rejects_existing_profile(
    db,
    client,
    applicant,
    category,
    authenticate_as,
):
    user_id = applicant.user_id
    category_id = category.category_id

    db.add(
        MemberProfile(
            user_id=user_id,
            faculty="Original Faculty",
        )
    )

    db.commit()

    authenticate_as(applicant)

    fees_before = count_membership_fees(db)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
    )

    assert response.status_code == 409, response.text

    db.expire_all()

    profile = db.get(MemberProfile, user_id)

    assert profile is not None
    assert profile.faculty == "Original Faculty"

    memberships = db.scalars(
        select(Membership).where(
            Membership.user_id == user_id
        )
    ).all()

    assert memberships == []
    assert count_membership_fees(db) == fees_before


def test_application_rejects_duplicate_university_id(
    db,
    client,
    applicant,
    category,
    create_user,
    authenticate_as,
):
    user_id = applicant.user_id
    category_id = category.category_id

    original_name = applicant.full_name
    original_phone = applicant.phone

    existing_member = create_user()
    existing_member_id = existing_member.user_id

    university_id = f"TEST-{uuid4().hex[:12]}"

    db.add(
        MemberProfile(
            user_id=existing_member_id,
            university_id=university_id,
        )
    )

    db.commit()

    authenticate_as(applicant)

    fees_before = count_membership_fees(db)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(
            category_id,
            university_id=university_id,
        ),
    )

    assert response.status_code == 409, response.text

    assert (
        response.json()["detail"]
        == "This university ID is already registered"
    )

    # All newly created application records must be rolled back.
    assert_no_application_records(db, user_id)

    assert count_membership_fees(db) == fees_before

    # Original applicant information must be preserved.
    saved_user = db.get(User, user_id)

    assert saved_user.full_name == original_name
    assert saved_user.phone == original_phone

    # Existing member information must remain unchanged.
    existing_profile = db.get(
        MemberProfile,
        existing_member_id,
    )

    assert existing_profile.university_id == university_id

# ============================================================
# OPTIONAL PHONE NUMBER HANDLING
# ============================================================


def test_application_preserves_omitted_phone(
    db,
    client,
    applicant,
    category,
    authenticate_as,
):
    user_id = applicant.user_id
    category_id = category.category_id
    original_phone = applicant.phone

    db.commit()

    authenticate_as(applicant)

    payload = make_application_payload(category_id)
    payload.pop("phone")

    response = client.post(
        APPLICATION_URL,
        json=payload,
    )

    assert response.status_code == 201, response.text

    db.expire_all()

    saved_user = db.get(User, user_id)

    assert saved_user.phone == original_phone


def test_application_allows_explicit_phone_removal(
    db,
    client,
    applicant,
    category,
    authenticate_as,
):
    user_id = applicant.user_id
    category_id = category.category_id

    db.commit()

    authenticate_as(applicant)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(
            category_id,
            phone=None,
        ),
    )

    assert response.status_code == 201, response.text

    db.expire_all()

    saved_user = db.get(User, user_id)

    assert saved_user.phone is None

# ============================================================
# SERVICE-LEVEL ACCOUNT PROTECTION
# ============================================================


@pytest.mark.parametrize(
    "account_status",
    ["SUSPENDED", "INACTIVE"],
)
def test_application_service_rejects_blocked_account(
    db,
    client,
    create_user,
    category,
    authenticate_as,
    account_status,
):
    applicant = create_user(
        account_status=account_status,
    )

    user_id = applicant.user_id
    category_id = category.category_id

    db.commit()

    # Bypass the authentication dependency to verify
    # that the registration service independently
    # checks the current account status.
    authenticate_as(applicant)

    fees_before = count_membership_fees(db)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
    )

    assert response.status_code == 403, response.text

    assert_no_application_records(db, user_id)

    assert count_membership_fees(db) == fees_before

# ============================================================
# TRANSACTION FAILURE AND ROLLBACK
# ============================================================


def test_application_rolls_back_on_profile_update_failure(
    db,
    client,
    applicant,
    category,
    authenticate_as,
):
    user_id = applicant.user_id
    category_id = category.category_id

    original_name = applicant.full_name
    original_phone = applicant.phone

    db.commit()

    authenticate_as(applicant)

    fees_before = count_membership_fees(db)
    payments_before = count_membership_payments(db)

    payload = make_application_payload(category_id)

    def fail_profile_update(mapper, connection, target):
        if target.user_id == user_id:
            raise SQLAlchemyError(
                "Simulated profile update failure"
            )

    event.listen(
        MemberProfile,
        "before_update",
        fail_profile_update,
    )

    try:
        response = client.post(
            APPLICATION_URL,
            json=payload,
        )
    finally:
        event.remove(
            MemberProfile,
            "before_update",
            fail_profile_update,
        )

    assert response.status_code == 500, response.text

    # The endpoint must have rolled back its transaction.
    assert_no_application_records(db, user_id)

    assert count_membership_fees(db) == fees_before
    assert count_membership_payments(db) == payments_before

    saved_user = db.get(User, user_id)

    assert saved_user.full_name == original_name
    assert saved_user.phone == original_phone

    # Once the failure is removed, the applicant can retry.
    retry_response = client.post(
        APPLICATION_URL,
        json=payload,
    )

    assert retry_response.status_code == 201, retry_response.text

    db.expire_all()

    profile = db.get(MemberProfile, user_id)

    assert profile is not None
    assert profile.university_id == payload["university_id"]

    assert count_membership_fees(db) == fees_before + 1


def test_application_rolls_back_on_commit_failure(
    db,
    client,
    applicant,
    category,
    authenticate_as,
    monkeypatch,
):
    user_id = applicant.user_id
    category_id = category.category_id

    original_name = applicant.full_name
    original_phone = applicant.phone

    db.commit()

    authenticate_as(applicant)

    fees_before = count_membership_fees(db)
    payments_before = count_membership_payments(db)

    payload = make_application_payload(category_id)

    def fail_commit():
        raise SQLAlchemyError(
            "Simulated commit failure"
        )

    with monkeypatch.context() as patch:
        patch.setattr(
            db,
            "commit",
            fail_commit,
        )

        response = client.post(
            APPLICATION_URL,
            json=payload,
        )

    assert response.status_code == 500, response.text

    assert_no_application_records(db, user_id)

    assert count_membership_fees(db) == fees_before
    assert count_membership_payments(db) == payments_before

    saved_user = db.get(User, user_id)

    assert saved_user.full_name == original_name
    assert saved_user.phone == original_phone

    # The original commit method has been restored.
    retry_response = client.post(
        APPLICATION_URL,
        json=payload,
    )

    assert retry_response.status_code == 201, retry_response.text

    assert count_membership_fees(db) == fees_before + 1

# ============================================================
# REAL JWT AUTHENTICATION HELPERS
# ============================================================


def assign_member_role(db, user):
    """Assign a real database-backed MEMBER role."""

    role = db.scalar(
        select(Role).where(
            Role.role_name == RoleName.MEMBER.value
        )
    )

    if role is None:
        role = Role(
            role_name=RoleName.MEMBER.value,
            description="Test member role",
        )

        db.add(role)
        db.flush()

    db.add(
        UserRole(
            user_id=user.user_id,
            role_id=role.role_id,
        )
    )

    db.flush()

    db.expire(user, ["roles"])


def make_auth_headers(user_id):
    """Create a real JWT using the shared security service."""

    token = create_access_token(user_id)

    return {
        "Authorization": f"Bearer {token}",
    }

# ============================================================
# REAL JWT APPLICATION TESTS
# ============================================================


@pytest.mark.parametrize(
    "account_status",
    ["PENDING", "ACTIVE"],
)
def test_application_accepts_valid_jwt(
    db,
    client,
    create_user,
    category,
    account_status,
):
    applicant = create_user(
        account_status=account_status,
    )

    assign_member_role(db, applicant)

    user_id = applicant.user_id
    category_id = category.category_id

    db.commit()

    payload = make_application_payload(category_id)

    response = client.post(
        APPLICATION_URL,
        json=payload,
        headers=make_auth_headers(user_id),
    )

    assert response.status_code == 201, response.text

    body = response.json()

    assert body["membership"]["membership_status"] == "PENDING"
    assert body["fee"]["fee_status"] == "PENDING"

    db.expire_all()

    membership = db.get(
        Membership,
        body["membership"]["membership_id"],
    )

    assert membership is not None
    assert membership.user_id == user_id
    assert membership.category_id == category_id

    profile = db.get(MemberProfile, user_id)

    assert profile is not None
    assert profile.university_id == payload["university_id"]

    saved_user = db.get(User, user_id)

    assert saved_user.account_status == account_status
    assert saved_user.is_confirmed is False

@pytest.mark.parametrize(
    "account_status",
    ["SUSPENDED", "INACTIVE"],
)
def test_application_rejects_blocked_account_with_jwt(
    db,
    client,
    create_user,
    category,
    account_status,
):
    applicant = create_user(
        account_status=account_status,
    )

    assign_member_role(db, applicant)

    user_id = applicant.user_id
    category_id = category.category_id

    db.commit()

    fees_before = count_membership_fees(db)

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
        headers=make_auth_headers(user_id),
    )

    assert response.status_code == 403, response.text

    assert_no_application_records(db, user_id)

    assert count_membership_fees(db) == fees_before

def test_application_rejects_expired_jwt(
    db,
    client,
    applicant,
    category,
):
    assign_member_role(db, applicant)

    user_id = applicant.user_id
    category_id = category.category_id

    db.commit()

    expired_token = jwt.encode(
        {
            "sub": str(user_id),
            "exp": datetime.now(timezone.utc)
            - timedelta(minutes=5),
        },
        settings.secret_key,
        algorithm=ALGORITHM,
    )

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
        headers={
            "Authorization": f"Bearer {expired_token}",
        },
    )

    assert response.status_code == 401, response.text

    assert_no_application_records(db, user_id)

def test_application_rejects_jwt_for_missing_user(
    db,
    client,
    applicant,
    category,
):
    user_id = applicant.user_id
    category_id = category.category_id

    missing_user_id = (
        db.scalar(
            select(func.max(User.user_id))
        ) or 0
    ) + 1

    assert db.get(User, missing_user_id) is None

    db.commit()

    response = client.post(
        APPLICATION_URL,
        json=make_application_payload(category_id),
        headers=make_auth_headers(missing_user_id),
    )

    assert response.status_code == 401, response.text

    assert_no_application_records(db, user_id)

def test_application_is_bound_to_authenticated_user(
    db,
    client,
    create_user,
    category,
):
    first_user = create_user()
    second_user = create_user()

    assign_member_role(db, first_user)
    assign_member_role(db, second_user)

    first_user_id = first_user.user_id
    second_user_id = second_user.user_id
    category_id = category.category_id

    second_original_name = second_user.full_name
    second_original_phone = second_user.phone

    db.commit()

    payload = make_application_payload(category_id)

    # Attempt to submit an application for another user.
    malicious_payload = {
        **payload,
        "user_id": second_user_id,
    }

    rejected_response = client.post(
        APPLICATION_URL,
        json=malicious_payload,
        headers=make_auth_headers(first_user_id),
    )

    assert (
        rejected_response.status_code == 422
    ), rejected_response.text

    assert_no_application_records(db, first_user_id)
    assert_no_application_records(db, second_user_id)

    # Submit a legitimate application.
    response = client.post(
        APPLICATION_URL,
        json=payload,
        headers=make_auth_headers(first_user_id),
    )

    assert response.status_code == 201, response.text

    db.expire_all()

    membership = db.get(
        Membership,
        response.json()["membership"]["membership_id"],
    )

    assert membership.user_id == first_user_id

    assert db.get(MemberProfile, first_user_id) is not None

    # The second account must remain unaffected.
    assert_no_application_records(db, second_user_id)

    saved_second_user = db.get(User, second_user_id)

    assert saved_second_user.full_name == second_original_name
    assert saved_second_user.phone == second_original_phone