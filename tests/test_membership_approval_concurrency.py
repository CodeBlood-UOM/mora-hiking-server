import os

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from threading import Event
from uuid import uuid4

import pytest

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.auth_constants import AccountStatus

from app.core.membership_constants import (
    MembershipStatus,
    MembershipFeeStatus,
    MembershipPaymentStatus,
)

from app.db.models import (
    User,
    MemberProfile,
    Membership,
    MembershipCategory,
    MembershipFee,
    MembershipPayment,
    MembershipHistory,
)

from app.schemas.membership import (
    AdminMembershipStatusUpdate,
)

from app.services.membership import (
    update_membership_status,
)

from app.services.membership_errors import (
    InvalidMembershipTransitionError,
)

from app.db.models.membership import Notification

# ============================================================
# ISOLATED CONCURRENCY TEST DATABASE
# ============================================================


@pytest.fixture
def concurrency_engine():
    """Use independent PostgreSQL connections for testing."""

    database_url = os.getenv(
        "MEMBERSHIP_TEST_DATABASE_URL"
    )

    if not database_url:
        pytest.skip(
            "MEMBERSHIP_TEST_DATABASE_URL is not configured"
        )

    url = make_url(database_url)

    if url.get_backend_name() != "postgresql":
        pytest.fail(
            "Concurrency tests require PostgreSQL"
        )

    if url.database != "mora_hiking_membership_test":
        pytest.fail(
            "Concurrency tests require the isolated test database"
        )

    engine = create_engine(
        url,
        isolation_level="READ COMMITTED",
        connect_args={
            "connect_timeout": 5,
            "options": (
                "-c lock_timeout=5000 "
                "-c statement_timeout=10000"
            ),
        },
        pool_size=4,
        max_overflow=0,
        pool_timeout=5,
    )

    try:
        with engine.connect() as connection:
            database_name = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            if database_name != "mora_hiking_membership_test":
                pytest.fail(
                    "Connected to an unexpected database"
                )

        yield engine

    finally:
        engine.dispose()

# ============================================================
# COMMITTED APPROVAL TEST RECORDS
# ============================================================


@pytest.fixture
def approval_setup(concurrency_engine):
    """
    Create an eligible pending membership and two reviewers.

    Remove only the records belonging to this test.
    """

    unique_id = uuid4().hex

    applicant_email = (
        f"approval-applicant-{unique_id}@example.com"
    )

    first_admin_email = (
        f"approval-admin-one-{unique_id}@example.com"
    )

    second_admin_email = (
        f"approval-admin-two-{unique_id}@example.com"
    )

    category_name = (
        f"Approval Concurrency {unique_id}"
    )

    try:
        with Session(concurrency_engine) as db:

            applicant = User(
                full_name="Concurrency Applicant",
                email=applicant_email,
                password_hash="test-placeholder-hash",
                account_status=AccountStatus.PENDING,
                is_confirmed=False,
            )

            first_admin = User(
                full_name="Concurrency Reviewer One",
                email=first_admin_email,
                password_hash="test-placeholder-hash",
                account_status=AccountStatus.ACTIVE,
                is_confirmed=False,
            )

            second_admin = User(
                full_name="Concurrency Reviewer Two",
                email=second_admin_email,
                password_hash="test-placeholder-hash",
                account_status=AccountStatus.ACTIVE,
                is_confirmed=False,
            )

            category = MembershipCategory(
                category_name=category_name,
                description="Temporary approval concurrency test",
                membership_fee=Decimal("1500.00"),
                duration_months=12,
                is_active=True,
            )

            db.add_all([
                applicant,
                first_admin,
                second_admin,
                category,
            ])

            db.flush()

            profile = MemberProfile(
                user_id=applicant.user_id,
                university_id=f"CONC{unique_id}",
                faculty="Engineering",
            )

            membership = Membership(
                user_id=applicant.user_id,
                category_id=category.category_id,
                membership_status=MembershipStatus.PENDING,
                start_date=None,
                end_date=None,
            )

            db.add_all([
                profile,
                membership,
            ])

            db.flush()

            fee = MembershipFee(
                membership_id=membership.membership_id,
                amount_due=Decimal("1500.00"),
                fee_status=MembershipFeeStatus.PAID,
            )

            db.add(fee)
            db.flush()

            payment = MembershipPayment(
                fee_id=fee.fee_id,
                amount_paid=Decimal("1500.00"),
                payment_method="TEST",
                payment_reference=f"CONC-{unique_id}",
                payment_status=MembershipPaymentStatus.VERIFIED,
                paid_at=datetime.now(timezone.utc),
                verified_at=datetime.now(timezone.utc),
                verified_by=first_admin.user_id,
            )

            db.add(payment)
            db.flush()

            setup = {
                "applicant_id": applicant.user_id,
                "first_admin_id": first_admin.user_id,
                "second_admin_id": second_admin.user_id,
                "category_id": category.category_id,
                "membership_id": membership.membership_id,
                "fee_id": fee.fee_id,
                "payment_id": payment.payment_id,
            }

            db.commit()

        yield setup

    finally:
        with Session(concurrency_engine) as db:

            # Remove the applicant first so that dependent
            # memberships, payments and history are removed.

            applicant = db.scalar(
                select(User).where(
                    User.email == applicant_email
                )
            )

            if applicant is not None:
                db.delete(applicant)
                db.flush()

            # Reviewer references can now be removed.

            reviewers = db.scalars(
                select(User).where(
                    User.email.in_([
                        first_admin_email,
                        second_admin_email,
                    ])
                )
            ).all()

            for reviewer in reviewers:
                db.delete(reviewer)

            db.flush()

            category = db.scalar(
                select(MembershipCategory).where(
                    MembershipCategory.category_name
                    == category_name
                )
            )

            if category is not None:
                db.delete(category)

            db.commit()

# ============================================================
# CONCURRENT ADMINISTRATIVE DECISIONS
# ============================================================


@pytest.mark.parametrize(
    "first_status,second_status,first_commits",
    [
        (
            MembershipStatus.ACTIVE,
            MembershipStatus.ACTIVE,
            True,
        ),
        (
            MembershipStatus.ACTIVE,
            MembershipStatus.REJECTED,
            True,
        ),
        (
            MembershipStatus.REJECTED,
            MembershipStatus.ACTIVE,
            True,
        ),
        (
            MembershipStatus.ACTIVE,
            MembershipStatus.ACTIVE,
            False,
        ),
    ],
    ids=[
        "approval-vs-approval",
        "approval-vs-rejection",
        "rejection-vs-approval",
        "approval-rollback",
    ],
)
def test_concurrent_membership_decisions(
    concurrency_engine,
    approval_setup,
    first_status,
    second_status,
    first_commits,
):
    membership_id = approval_setup["membership_id"]

    first_admin_id = approval_setup["first_admin_id"]
    second_admin_id = approval_setup["second_admin_id"]

    first_decision_ready = Event()
    second_request_started = Event()
    release_first_transaction = Event()

    def first_request():
        with Session(concurrency_engine) as db:
            try:
                result = update_membership_status(
                    db,
                    membership_id=membership_id,
                    admin_user_id=first_admin_id,
                    data=AdminMembershipStatusUpdate(
                        membership_status=first_status,
                        change_reason="First reviewer decision",
                    ),
                )

                assert (
                    result.membership_status
                    == first_status
                )

                first_decision_ready.set()

                if not release_first_transaction.wait(
                    timeout=15
                ):
                    raise TimeoutError(
                        "First decision release timed out"
                    )

                if first_commits:
                    db.commit()

                    return "committed"

                db.rollback()

                return "rolled_back"

            except Exception:
                db.rollback()
                raise

    def second_request():

        if not first_decision_ready.wait(
            timeout=15
        ):
            raise TimeoutError(
                "First decision did not become ready"
            )

        with Session(concurrency_engine) as db:
            try:
                second_request_started.set()

                result = update_membership_status(
                    db,
                    membership_id=membership_id,
                    admin_user_id=second_admin_id,
                    data=AdminMembershipStatusUpdate(
                        membership_status=second_status,
                        change_reason="Second reviewer decision",
                    ),
                )

                assert (
                    result.membership_status
                    == second_status
                )

                db.commit()

                return "committed"

            except InvalidMembershipTransitionError:
                db.rollback()

                return "transition_rejected"

            except Exception:
                db.rollback()
                raise

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        first_future = executor.submit(
            first_request
        )

        second_future = executor.submit(
            second_request
        )

        try:
            assert first_decision_ready.wait(
                timeout=15
            ), "First decision did not become ready"

            assert second_request_started.wait(
                timeout=15
            ), "Second request did not start"

            # The second request must wait while
            # the first transaction holds its locks.

            with pytest.raises(TimeoutError):
                second_future.result(timeout=0.5)

        finally:
            release_first_transaction.set()

        first_result = first_future.result(
            timeout=20
        )

        second_result = second_future.result(
            timeout=20
        )

    if first_commits:

        assert first_result == "committed"

        assert (
            second_result
            == "transition_rejected"
        )

        expected_status = first_status
        expected_reviewer = first_admin_id
        expected_reason = "First reviewer decision"

    else:

        assert first_result == "rolled_back"
        assert second_result == "committed"

        expected_status = second_status
        expected_reviewer = second_admin_id
        expected_reason = "Second reviewer decision"

    # Verify the final committed database state.

    with Session(concurrency_engine) as db:

        membership = db.get(
            Membership,
            membership_id,
        )

        assert (
            membership.membership_status
            == expected_status
        )

        if expected_status == MembershipStatus.ACTIVE:

            assert membership.start_date is not None
            assert membership.end_date is not None

            assert (
                membership.end_date
                > membership.start_date
            )

        else:

            assert membership.start_date is None
            assert membership.end_date is None

        # Exactly one administrative decision must survive.

        history = db.scalars(
            select(MembershipHistory).where(
                MembershipHistory.membership_id
                == membership_id
            )
        ).all()

        assert len(history) == 1

        assert (
            history[0].previous_status
            == MembershipStatus.PENDING
        )

        assert (
            history[0].new_status
            == expected_status
        )

        assert (
            history[0].changed_by
            == expected_reviewer
        )

        assert (
            history[0].change_reason
            == expected_reason
        )

        # Financial records must remain unchanged.

        fee = db.get(
            MembershipFee,
            approval_setup["fee_id"],
        )

        payment = db.get(
            MembershipPayment,
            approval_setup["payment_id"],
        )

        assert (
            fee.fee_status
            == MembershipFeeStatus.PAID
        )

        assert fee.amount_due == Decimal("1500.00")

        assert (
            payment.payment_status
            == MembershipPaymentStatus.VERIFIED
        )

        assert payment.amount_paid == Decimal("1500.00")

        assert (
            payment.verified_by
            == first_admin_id
        )

        # Exactly one decision notification must survive.

        notifications = db.scalars(
            select(Notification).where(
                Notification.membership_id == membership_id
            )
        ).all()

        assert len(notifications) == 1

        notification = notifications[0]

        assert (
            notification.user_id
            == approval_setup["applicant_id"]
        )

        assert notification.membership_id == membership_id
        assert notification.fee_id is None
        assert notification.delivery_status == "PENDING"
        assert notification.sent_at is None
        assert notification.read_at is None

        if expected_status == MembershipStatus.ACTIVE:

            assert (
                notification.notification_type
                == "MEMBERSHIP_APPROVED"
            )

        else:

            assert (
                notification.notification_type
                == "MEMBERSHIP_REJECTED"
            )

# ============================================================
# FINANCIAL RECORD LOCK VERIFICATION
# ============================================================


def test_activation_holds_financial_record_locks(
    concurrency_engine,
    approval_setup,
):
    """
    Verify that approval protects existing fee and
    qualifying payment records until the transaction ends.
    """

    membership_id = approval_setup["membership_id"]
    fee_id = approval_setup["fee_id"]
    payment_id = approval_setup["payment_id"]

    with Session(concurrency_engine) as first_db:

        result = update_membership_status(
            first_db,
            membership_id=membership_id,
            admin_user_id=approval_setup["first_admin_id"],
            data=AdminMembershipStatusUpdate(
                membership_status=MembershipStatus.ACTIVE,
                change_reason="Financial lock verification",
            ),
        )

        assert (
            result.membership_status
            == MembershipStatus.ACTIVE
        )

        try:

            # A conflicting fee row lock must fail.

            with Session(concurrency_engine) as second_db:

                with pytest.raises(
                    OperationalError
                ) as error:

                    second_db.scalar(
                        select(MembershipFee)
                        .where(
                            MembershipFee.fee_id == fee_id
                        )
                        .with_for_update(nowait=True)
                    )

                assert error.value.orig.pgcode == "55P03"

                second_db.rollback()

            # A conflicting payment row lock must fail.

            with Session(concurrency_engine) as second_db:

                with pytest.raises(
                    OperationalError
                ) as error:

                    second_db.scalar(
                        select(MembershipPayment)
                        .where(
                            MembershipPayment.payment_id
                            == payment_id
                        )
                        .with_for_update(nowait=True)
                    )

                assert error.value.orig.pgcode == "55P03"

                second_db.rollback()

        finally:
            first_db.rollback()

    # Both financial locks must be released after rollback.

    with Session(concurrency_engine) as verification_db:

        fee = verification_db.scalar(
            select(MembershipFee)
            .where(
                MembershipFee.fee_id == fee_id
            )
            .with_for_update(nowait=True)
        )

        payment = verification_db.scalar(
            select(MembershipPayment)
            .where(
                MembershipPayment.payment_id == payment_id
            )
            .with_for_update(nowait=True)
        )

        assert fee is not None
        assert payment is not None

        assert fee.fee_status == MembershipFeeStatus.PAID

        assert (
            payment.payment_status
            == MembershipPaymentStatus.VERIFIED
        )

        membership = verification_db.get(
            Membership,
            membership_id,
        )

        assert (
            membership.membership_status
            == MembershipStatus.PENDING
        )

        assert membership.start_date is None
        assert membership.end_date is None

        history = verification_db.scalars(
            select(MembershipHistory).where(
                MembershipHistory.membership_id
                == membership_id
            )
        ).all()

        assert history == []

        notifications = verification_db.scalars(
            select(Notification).where(
                Notification.membership_id == membership_id
            )
        ).all()

        assert notifications == []

        verification_db.rollback()