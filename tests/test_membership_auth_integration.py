from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import jwt
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.auth_constants import AccountStatus, RoleName
from app.core.config import settings
from app.core.database import get_db
from app.core.membership_constants import (
    MembershipStatus,
    MembershipFeeStatus,
    MembershipPaymentStatus,
)
from app.core.security import ALGORITHM, create_access_token

from app.db.models import (
    User,
    Role,
    UserRole,
    MemberProfile,
    Membership,
    MembershipFee,
    MembershipPayment,
    MembershipCategory,
    MembershipHistory,
)

from app.routers.membership import router
from app.db.models.membership import Notification


# ============================================================
# TEST FIXTURES
# ============================================================


@pytest.fixture
def category(db):
    """Create an isolated membership category for auth tests."""

    category = MembershipCategory(
        category_name=f"JWT Test Annual {uuid4().hex[:8]}",
        description="Temporary JWT integration test category",
        membership_fee=Decimal("1500.00"),
        duration_months=12,
        is_active=True,
    )

    db.add(category)
    db.flush()

    return category


@pytest.fixture
def create_user(db, category):
    """Create users with real database-backed roles."""

    def factory(
        role: RoleName = RoleName.MEMBER,
        account_status: AccountStatus = AccountStatus.ACTIVE,
        with_profile: bool = True,
    ):
        unique_id = uuid4().hex[:12]

        user = User(
            full_name=f"JWT Test User {unique_id}",
            email=f"jwt-test-{unique_id}@example.com",
            password_hash="test-placeholder-hash",
            phone="0771234567",
            account_status=account_status.value,
            is_confirmed=False,
        )

        db.add(user)
        db.flush()

        existing_role = db.scalar(
            select(Role).where(
                Role.role_name == role.value
            )
        )

        if existing_role is None:
            existing_role = Role(
                role_name=role.value,
                description=f"Test role {role.value}",
            )

            db.add(existing_role)
            db.flush()

        user_role = UserRole(
            user_id=user.user_id,
            role_id=existing_role.role_id,
        )

        db.add(user_role)
        db.flush()

        # Ensure the relationship reloads from the roles table.
        db.expire(user, ["roles"])

        membership = None

        if with_profile:
            profile = MemberProfile(
                user_id=user.user_id,
                university_id=f"JWT{unique_id}",
                faculty="Engineering",
                department="Information Technology",
                batch="2026",
            )

            membership = Membership(
                user_id=user.user_id,
                category_id=category.category_id,
                membership_status=MembershipStatus.PENDING,
                start_date=None,
                end_date=None,
            )

            db.add_all([profile, membership])
            db.flush()

        return user, membership

    return factory


@pytest.fixture
def client(db):
    """
    Create an isolated FastAPI application.

    Only the database dependency is overridden.
    JWT authentication and authorization remain real.
    """

    app = FastAPI()

    app.include_router(
        router,
        prefix="/api/v1",
    )

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def auth_headers(user: User) -> dict[str, str]:
    """Generate a real access token using shared authentication."""

    token = create_access_token(user.user_id)

    return {
        "Authorization": f"Bearer {token}"
    }


# ============================================================
# PUBLIC ENDPOINT TESTS
# ============================================================


def test_membership_categories_are_public(
    client, category
):
    response = client.get(
        "/api/v1/membership/categories"
    )

    assert response.status_code == 200

    category_ids = {
        item["category_id"]
        for item in response.json()
    }

    assert category.category_id in category_ids


# ============================================================
# JWT AUTHENTICATION TESTS
# ============================================================


@pytest.mark.parametrize(
    "method,path,payload",
    [
        (
            "GET",
            "/api/v1/members/me",
            None,
        ),
        (
            "PUT",
            "/api/v1/members/me",
            {"full_name": "Updated Member"},
        ),
        (
            "GET",
            "/api/v1/admin/members",
            None,
        ),
        (
            "PATCH",
            "/api/v1/admin/members/1/status",
            {"membership_status": "REJECTED"},
        ),
    ],
)
def test_protected_endpoints_require_token(
    client, method, path, payload
):
    response = client.request(
        method,
        path,
        json=payload,
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_invalid_jwt_is_rejected(client):
    response = client.get(
        "/api/v1/members/me",
        headers={
            "Authorization": "Bearer invalid-jwt-token"
        },
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_expired_jwt_is_rejected(
    client, create_user
):
    user, _ = create_user()

    expired_token = jwt.encode(
        {
            "sub": str(user.user_id),
            "exp": (
                datetime.now(timezone.utc)
                - timedelta(minutes=10)
            ),
        },
        settings.secret_key,
        algorithm=ALGORITHM,
    )

    response = client.get(
        "/api/v1/members/me",
        headers={
            "Authorization": f"Bearer {expired_token}"
        },
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_jwt_with_wrong_signature_is_rejected(
    client, create_user
):
    user, _ = create_user()

    invalid_token = jwt.encode(
        {
            "sub": str(user.user_id),
            "exp": (
                datetime.now(timezone.utc)
                + timedelta(minutes=30)
            ),
        },
        uuid4().hex + uuid4().hex,
        algorithm=ALGORITHM,
    )

    response = client.get(
        "/api/v1/members/me",
        headers={
            "Authorization": f"Bearer {invalid_token}"
        },
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_token_for_nonexistent_user_is_rejected(
    client, db
):
    nonexistent_user_id = -1

    assert db.get(User, nonexistent_user_id) is None

    token = create_access_token(
        nonexistent_user_id
    )

    response = client.get(
        "/api/v1/members/me",
        headers={
            "Authorization": f"Bearer {token}"
        },
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


# ============================================================
# ACCOUNT STATUS TESTS
# ============================================================


@pytest.mark.parametrize(
    "account_status",
    [
        AccountStatus.SUSPENDED,
        AccountStatus.INACTIVE,
    ],
)
def test_blocked_accounts_cannot_access_profile(
    client, create_user, account_status
):
    user, _ = create_user(
        account_status=account_status
    )

    response = client.get(
        "/api/v1/members/me",
        headers=auth_headers(user),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Account is not active"


@pytest.mark.parametrize(
    "account_status",
    [
        AccountStatus.PENDING,
        AccountStatus.ACTIVE,
    ],
)
def test_allowed_accounts_can_access_profile(
    client, create_user, account_status
):
    user, membership = create_user(
        account_status=account_status
    )

    response = client.get(
        "/api/v1/members/me",
        headers=auth_headers(user),
    )

    assert response.status_code == 200

    result = response.json()

    assert result["user_id"] == user.user_id
    assert result["full_name"] == user.full_name
    assert result["email"] == user.email

    assert (
        result["membership"]["membership_id"]
        == membership.membership_id
    )

    assert (
        result["membership"]["membership_status"]
        == "PENDING"
    )

    assert "password_hash" not in result


def test_authenticated_user_without_profile_returns_404(
    client, create_user
):
    user, membership = create_user(
        with_profile=False
    )

    assert membership is None

    response = client.get(
        "/api/v1/members/me",
        headers=auth_headers(user),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Member profile not found"


# ============================================================
# ROLE-BASED AUTHORIZATION TESTS
# ============================================================


def test_member_cannot_access_admin_membership_list(
    client, create_user
):
    user, _ = create_user(
        role=RoleName.MEMBER
    )

    response = client.get(
        "/api/v1/admin/members",
        headers=auth_headers(user),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin access required"


def test_member_cannot_review_membership(
    client, create_user, db
):
    member, membership = create_user(
        role=RoleName.MEMBER
    )

    membership_id = membership.membership_id

    response = client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        headers=auth_headers(member),
        json={
            "membership_status": "REJECTED",
            "change_reason": "Unauthorized review attempt",
        },
    )

    assert response.status_code == 403

    db.expire_all()

    saved_membership = db.get(
        Membership, membership_id
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.PENDING
    )

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).all()

    assert history == []


@pytest.mark.parametrize(
    "method,path,payload",
    [
        (
            "GET",
            "/api/v1/admin/members",
            None,
        ),
        (
            "PATCH",
            "/api/v1/admin/members/1/status",
            {"membership_status": "REJECTED"},
        ),
    ],
)
def test_subadmin_cannot_access_admin_only_endpoints(
    client, create_user, method, path, payload
):
    user, _ = create_user(
        role=RoleName.SUBADMIN,
        with_profile=False,
    )

    response = client.request(
        method,
        path,
        headers=auth_headers(user),
        json=payload,
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin access required"


def test_admin_can_access_membership_list(
    client, create_user
):
    admin, _ = create_user(
        role=RoleName.ADMIN,
        with_profile=False,
    )

    member, membership = create_user(
        role=RoleName.MEMBER
    )

    response = client.get(
        "/api/v1/admin/members",
        headers=auth_headers(admin),
    )

    assert response.status_code == 200

    result = next(
        item
        for item in response.json()
        if item["membership"]["membership_id"]
        == membership.membership_id
    )

    assert result["user_id"] == member.user_id
    assert result["email"] == member.email
    assert "password_hash" not in result


def test_admin_can_reject_membership_using_real_jwt(
    client, create_user, db
):
    admin, _ = create_user(
        role=RoleName.ADMIN,
        with_profile=False,
    )

    _, membership = create_user()

    membership_id = membership.membership_id
    admin_id = admin.user_id

    response = client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        headers=auth_headers(admin),
        json={
            "membership_status": "REJECTED",
            "change_reason": "JWT integration test rejection",
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["membership_id"] == membership_id
    assert result["membership_status"] == "REJECTED"
    assert result["start_date"] is None
    assert result["end_date"] is None

    db.expire_all()

    saved_membership = db.get(
        Membership, membership_id
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.REJECTED
    )

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).one()

    assert history.previous_status == MembershipStatus.PENDING
    assert history.new_status == MembershipStatus.REJECTED
    assert history.changed_by == admin_id

    assert (
        history.change_reason
        == "JWT integration test rejection"
    )


def test_admin_cannot_bypass_membership_approval_requirements(
    client, create_user, db
):
    admin, _ = create_user(
        role=RoleName.ADMIN,
        with_profile=False,
    )

    _, membership = create_user()

    membership_id = membership.membership_id

    # Preserve test setup before the endpoint rolls back.
    db.commit()

    response = client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        headers=auth_headers(admin),
        json={
            "membership_status": "ACTIVE"
        },
    )

    assert response.status_code == 409

    db.expire_all()

    saved_membership = db.get(
        Membership, membership_id
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.PENDING
    )

    assert saved_membership.start_date is None
    assert saved_membership.end_date is None

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).all()

    assert history == []


@pytest.mark.parametrize(
    "account_status",
    [
        AccountStatus.SUSPENDED,
        AccountStatus.INACTIVE,
    ],
)
def test_blocked_admin_cannot_access_admin_endpoint(
    client, create_user, account_status
):
    admin, _ = create_user(
        role=RoleName.ADMIN,
        account_status=account_status,
        with_profile=False,
    )

    response = client.get(
        "/api/v1/admin/members",
        headers=auth_headers(admin),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Account is not active"


# ============================================================
# AUTHENTICATED PROFILE UPDATE TESTS
# ============================================================


def test_member_can_update_own_profile_using_real_jwt(
    client, create_user, db
):
    user, membership = create_user()

    user_id = user.user_id
    original_email = user.email
    membership_id = membership.membership_id

    response = client.put(
        "/api/v1/members/me",
        headers=auth_headers(user),
        json={
            "full_name": "Updated JWT Member",
            "phone": "+94 77 987 6543",
            "faculty": "Information Technology",
            "department": "IT and Management",
            "batch": "2026",
            "date_of_birth": "2003-05-15",
            "emergency_contact_name": "Test Contact",
            "emergency_contact_phone": "0775551234",
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["user_id"] == user_id
    assert result["full_name"] == "Updated JWT Member"
    assert result["phone"] == "+94 77 987 6543"
    assert result["email"] == original_email
    assert result["faculty"] == "Information Technology"
    assert result["department"] == "IT and Management"
    assert result["batch"] == "2026"
    assert result["date_of_birth"] == "2003-05-15"

    assert (
        result["emergency_contact_name"]
        == "Test Contact"
    )

    assert (
        result["emergency_contact_phone"]
        == "0775551234"
    )

    assert (
        result["membership"]["membership_id"]
        == membership_id
    )

    assert (
        result["membership"]["membership_status"]
        == "PENDING"
    )

    db.expire_all()

    saved_user = db.get(User, user_id)
    saved_profile = db.get(MemberProfile, user_id)

    assert saved_user.full_name == "Updated JWT Member"
    assert saved_user.email == original_email
    assert saved_user.phone == "+94 77 987 6543"

    assert (
        saved_profile.faculty
        == "Information Technology"
    )


def test_profile_access_is_isolated_between_users(
    client, create_user
):
    first_user, first_membership = create_user()
    second_user, second_membership = create_user()

    first_response = client.get(
        "/api/v1/members/me",
        headers=auth_headers(first_user),
    )

    second_response = client.get(
        "/api/v1/members/me",
        headers=auth_headers(second_user),
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    first_result = first_response.json()
    second_result = second_response.json()

    assert first_result["user_id"] == first_user.user_id
    assert second_result["user_id"] == second_user.user_id

    assert first_result["email"] == first_user.email
    assert second_result["email"] == second_user.email

    assert (
        first_result["membership"]["membership_id"]
        == first_membership.membership_id
    )

    assert (
        second_result["membership"]["membership_id"]
        == second_membership.membership_id
    )

    assert (
        first_result["user_id"]
        != second_result["user_id"]
    )


def test_profile_update_does_not_modify_another_user(
    client, create_user, db
):
    first_user, _ = create_user()
    second_user, _ = create_user()

    first_user_id = first_user.user_id
    second_user_id = second_user.user_id

    second_original_name = second_user.full_name
    second_original_phone = second_user.phone

    response = client.put(
        "/api/v1/members/me",
        headers=auth_headers(first_user),
        json={
            "full_name": "First Member Updated",
            "phone": "0779991234",
        },
    )

    assert response.status_code == 200

    db.expire_all()

    saved_first_user = db.get(
        User, first_user_id
    )

    saved_second_user = db.get(
        User, second_user_id
    )

    assert (
        saved_first_user.full_name
        == "First Member Updated"
    )

    assert saved_first_user.phone == "0779991234"

    assert (
        saved_second_user.full_name
        == second_original_name
    )

    assert (
        saved_second_user.phone
        == second_original_phone
    )


def test_member_cannot_override_profile_owner(
    client, create_user, db
):
    first_user, _ = create_user()
    second_user, _ = create_user()

    first_user_id = first_user.user_id
    second_user_id = second_user.user_id

    first_original_name = first_user.full_name
    second_original_name = second_user.full_name

    response = client.put(
        "/api/v1/members/me",
        headers=auth_headers(first_user),
        json={
            "user_id": second_user_id,
            "full_name": "Unauthorized Update",
        },
    )

    assert response.status_code == 422

    db.expire_all()

    assert (
        db.get(User, first_user_id).full_name
        == first_original_name
    )

    assert (
        db.get(User, second_user_id).full_name
        == second_original_name
    )

def create_verified_membership_payment(
    db,
    membership_id: int,
    verified_by: int,
):
    """Create controlled payment records for JWT integration tests."""

    fee = MembershipFee(
        membership_id=membership_id,
        amount_due=Decimal("1500.00"),
        fee_status=MembershipFeeStatus.PAID,
    )

    db.add(fee)
    db.flush()

    payment = MembershipPayment(
        fee_id=fee.fee_id,
        amount_paid=Decimal("1500.00"),
        payment_method="TEST",
        payment_status=MembershipPaymentStatus.VERIFIED,
        paid_at=datetime.now(timezone.utc),
        verified_at=datetime.now(timezone.utc),
        verified_by=verified_by,
    )

    db.add(payment)
    db.flush()

    return fee, payment

def test_admin_can_activate_paid_membership_using_real_jwt(
    client,
    create_user,
    db,
):
    admin, _ = create_user(
        role=RoleName.ADMIN,
        with_profile=False,
    )

    _, membership = create_user()

    membership_id = membership.membership_id
    admin_id = admin.user_id

    fee, payment = create_verified_membership_payment(
        db,
        membership_id,
        admin_id,
    )

    fee_id = fee.fee_id
    payment_id = payment.payment_id

    headers = auth_headers(admin)

    db.commit()

    response = client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        headers=headers,
        json={
            "membership_status": "ACTIVE",
            "change_reason": "Real JWT approval test",
        },
    )

    assert response.status_code == 200, response.text

    result = response.json()

    assert result["membership_id"] == membership_id
    assert result["membership_status"] == "ACTIVE"
    assert result["start_date"] is not None

    db.expire_all()

    saved_membership = db.get(
        Membership,
        membership_id,
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.ACTIVE
    )

    assert saved_membership.start_date is not None

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).one()

    assert history.previous_status == MembershipStatus.PENDING
    assert history.new_status == MembershipStatus.ACTIVE
    assert history.changed_by == admin_id
    assert history.change_reason == "Real JWT approval test"

    saved_fee = db.get(
        MembershipFee,
        fee_id,
    )

    saved_payment = db.get(
        MembershipPayment,
        payment_id,
    )

    assert saved_fee.fee_status == MembershipFeeStatus.PAID

    assert (
        saved_payment.payment_status
        == MembershipPaymentStatus.VERIFIED
    )

    assert saved_payment.verified_by == admin_id

    notifications = db.scalars(
        select(Notification).where(
            Notification.membership_id == membership_id
        )
    ).all()

    assert len(notifications) == 1

    notification = notifications[0]

    assert notification.user_id == saved_membership.user_id

    assert (
        notification.notification_type
        == "MEMBERSHIP_APPROVED"
    )

    assert notification.delivery_status == "PENDING"
    assert notification.sent_at is None
    assert notification.read_at is None

@pytest.mark.parametrize(
    "role",
    [
        RoleName.MEMBER,
        RoleName.SUBADMIN,
    ],
)
def test_non_admin_cannot_activate_paid_membership(
    client,
    create_user,
    db,
    role,
):
    admin, _ = create_user(
        role=RoleName.ADMIN,
        with_profile=False,
    )

    requester, _ = create_user(
        role=role,
        with_profile=False,
    )

    _, membership = create_user()

    membership_id = membership.membership_id

    create_verified_membership_payment(
        db,
        membership_id,
        admin.user_id,
    )

    headers = auth_headers(requester)

    db.commit()

    response = client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        headers=headers,
        json={
            "membership_status": "ACTIVE",
            "change_reason": "Unauthorized activation attempt",
        },
    )

    assert response.status_code == 403, response.text

    db.expire_all()

    saved_membership = db.get(
        Membership,
        membership_id,
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.PENDING
    )

    assert saved_membership.start_date is None
    assert saved_membership.end_date is None

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).all()

    assert history == []

    notifications = db.scalars(
        select(Notification).where(
            Notification.membership_id == membership_id
        )
    ).all()

    assert notifications == []

def test_unauthenticated_request_cannot_activate_paid_membership(
    client,
    create_user,
    db,
):
    admin, _ = create_user(
        role=RoleName.ADMIN,
        with_profile=False,
    )

    _, membership = create_user()

    membership_id = membership.membership_id

    create_verified_membership_payment(
        db,
        membership_id,
        admin.user_id,
    )

    db.commit()

    response = client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        json={"membership_status": "ACTIVE"},
    )

    assert response.status_code == 401, response.text

    db.expire_all()

    saved_membership = db.get(
        Membership,
        membership_id,
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.PENDING
    )

    assert saved_membership.start_date is None
    assert saved_membership.end_date is None

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).all()

    assert history == []

    notifications = db.scalars(
        select(Notification).where(
            Notification.membership_id == membership_id
        )
    ).all()

    assert notifications == []