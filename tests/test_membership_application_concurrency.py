import os

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Event
from uuid import uuid4

import pytest

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth_constants import AccountStatus

from app.core.membership_constants import (
    MembershipStatus,
    MembershipFeeStatus,
)

from app.db.models import (
    User,
    MemberProfile,
    Membership,
    MembershipCategory,
    MembershipFee,
    MembershipPayment,
)

from app.schemas.membership import (
    MembershipApplicationCreate,
)

from app.services import membership_application

from app.services.membership_errors import (
    DuplicateUniversityIdError,
)


# ============================================================
# ISOLATED CONCURRENCY DATABASE
# ============================================================


@pytest.fixture
def concurrency_engine():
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
# COMMITTED TEST DATA
# ============================================================


@pytest.fixture
def application_setup(concurrency_engine):
    unique_id = uuid4().hex

    first_email = (
        f"application-first-{unique_id}@example.com"
    )

    second_email = (
        f"application-second-{unique_id}@example.com"
    )

    category_name = (
        f"Application Concurrency {unique_id}"
    )

    university_id = f"TEST-{unique_id}"

    try:
        with Session(concurrency_engine) as db:
            first_user = User(
                full_name="Original First Applicant",
                email=first_email,
                password_hash="test-placeholder-hash",
                phone="0771111111",
                account_status=AccountStatus.PENDING,
                is_confirmed=False,
            )

            second_user = User(
                full_name="Original Second Applicant",
                email=second_email,
                password_hash="test-placeholder-hash",
                phone="0772222222",
                account_status=AccountStatus.PENDING,
                is_confirmed=False,
            )

            category = MembershipCategory(
                category_name=category_name,
                description="Application concurrency test",
                membership_fee=Decimal("1500.00"),
                duration_months=12,
                is_active=True,
            )

            db.add_all([
                first_user,
                second_user,
                category,
            ])

            db.flush()

            setup = {
                "first_user_id": first_user.user_id,
                "second_user_id": second_user.user_id,
                "category_id": category.category_id,
                "university_id": university_id,
            }

            db.commit()

        yield setup

    finally:
        with Session(concurrency_engine) as db:
            users = db.scalars(
                select(User).where(
                    User.email.in_([
                        first_email,
                        second_email,
                    ])
                )
            ).all()

            for user in users:
                db.delete(user)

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
# CONCURRENT UNIVERSITY ID SUBMISSIONS
# ============================================================


@pytest.mark.parametrize(
    "first_transaction_commits",
    [True, False],
    ids=[
        "first-application-commits",
        "first-application-rolls-back",
    ],
)
def test_concurrent_applications_with_same_university_id(
    concurrency_engine,
    application_setup,
    monkeypatch,
    first_transaction_commits,
):
    first_user_id = application_setup["first_user_id"]
    second_user_id = application_setup["second_user_id"]
    category_id = application_setup["category_id"]
    university_id = application_setup["university_id"]

    first_application_ready = Event()
    second_availability_check_passed = Event()
    release_first_transaction = Event()

    original_availability_check = (
        membership_application.ensure_university_id_available
    )

    original_error_classifier = (
        membership_application.is_duplicate_university_id_error
    )

    observed_integrity_errors = []

    def tracked_availability_check(
        db,
        university_id,
        user_id,
    ):
        original_availability_check(
            db,
            university_id=university_id,
            user_id=user_id,
        )

        if user_id == second_user_id:
            second_availability_check_passed.set()

    def tracked_error_classifier(error):
        observed_integrity_errors.append(error)

        return original_error_classifier(error)

    monkeypatch.setattr(
        membership_application,
        "ensure_university_id_available",
        tracked_availability_check,
    )

    monkeypatch.setattr(
        membership_application,
        "is_duplicate_university_id_error",
        tracked_error_classifier,
    )

    first_payload = MembershipApplicationCreate(
        category_id=category_id,
        full_name="Updated First Applicant",
        phone="0773333333",
        university_id=university_id,
        faculty="Information Technology",
    )

    second_payload = MembershipApplicationCreate(
        category_id=category_id,
        full_name="Updated Second Applicant",
        phone="0774444444",
        university_id=university_id,
        faculty="Engineering",
    )

    def first_request():
        with Session(concurrency_engine) as db:
            try:
                result = (
                    membership_application
                    .submit_membership_application(
                        db,
                        user_id=first_user_id,
                        data=first_payload,
                    )
                )

                membership_id = (
                    result.membership.membership_id
                )

                first_application_ready.set()

                if not release_first_transaction.wait(
                    timeout=15
                ):
                    raise TimeoutError(
                        "First application release timed out"
                    )

                if first_transaction_commits:
                    db.commit()

                    return (
                        "created",
                        membership_id,
                    )

                db.rollback()

                return (
                    "rolled_back",
                    membership_id,
                )

            except Exception:
                db.rollback()
                raise

    def second_request():
        if not first_application_ready.wait(
            timeout=15
        ):
            raise TimeoutError(
                "First application did not become ready"
            )

        with Session(concurrency_engine) as db:
            try:
                result = (
                    membership_application
                    .submit_membership_application(
                        db,
                        user_id=second_user_id,
                        data=second_payload,
                    )
                )

                membership_id = (
                    result.membership.membership_id
                )

                db.commit()

                return (
                    "created",
                    membership_id,
                )

            except DuplicateUniversityIdError as error:
                db.rollback()

                assert str(error) == (
                    "This university ID is already registered"
                )

                return (
                    "duplicate_rejected",
                    None,
                )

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
            assert first_application_ready.wait(
                timeout=15
            ), "First application did not become ready"

            assert second_availability_check_passed.wait(
                timeout=15
            ), (
                "Second application did not pass "
                "the university ID availability check"
            )

            # The second applicant has passed the
            # preliminary availability check.
            #
            # PostgreSQL must now resolve the conflicting
            # university ID during the database write.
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

    if first_transaction_commits:
        assert first_result[0] == "created"

        assert second_result == (
            "duplicate_rejected",
            None,
        )

        # Verify that the rejection came from the actual
        # PostgreSQL constraint, not the preliminary check.
        assert len(observed_integrity_errors) == 1

        database_error = observed_integrity_errors[0]

        assert isinstance(
            database_error,
            IntegrityError,
        )

        original_error = database_error.orig

        sqlstate = (
            getattr(original_error, "sqlstate", None)
            or getattr(original_error, "pgcode", None)
        )

        assert sqlstate == "23505"

        assert (
            original_error.diag.constraint_name
            == "uq_member_profiles_university_id"
        )

        winner_id = first_user_id
        loser_id = second_user_id
        expected_membership_id = first_result[1]

        winner_payload = first_payload
        loser_original_name = "Original Second Applicant"
        loser_original_phone = "0772222222"

    else:
        assert first_result[0] == "rolled_back"
        assert second_result[0] == "created"

        assert observed_integrity_errors == []

        winner_id = second_user_id
        loser_id = first_user_id
        expected_membership_id = second_result[1]

        winner_payload = second_payload
        loser_original_name = "Original First Applicant"
        loser_original_phone = "0771111111"

    # Verify the final committed database state using
    # a third independent database session.
    with Session(concurrency_engine) as db:
        profiles = db.scalars(
            select(MemberProfile).where(
                MemberProfile.user_id.in_([
                    first_user_id,
                    second_user_id,
                ])
            )
        ).all()

        memberships = db.scalars(
            select(Membership).where(
                Membership.user_id.in_([
                    first_user_id,
                    second_user_id,
                ])
            )
        ).all()

        assert len(profiles) == 1
        assert len(memberships) == 1

        profile = profiles[0]
        membership = memberships[0]

        assert profile.user_id == winner_id
        assert profile.university_id == university_id
        assert profile.faculty == winner_payload.faculty

        assert membership.user_id == winner_id

        assert (
            membership.membership_id
            == expected_membership_id
        )

        assert membership.category_id == category_id

        assert (
            membership.membership_status
            == MembershipStatus.PENDING
        )

        assert membership.start_date is None
        assert membership.end_date is None

        fees = db.scalars(
            select(MembershipFee).where(
                MembershipFee.membership_id
                == membership.membership_id
            )
        ).all()

        assert len(fees) == 1

        fee = fees[0]

        assert fee.amount_due == Decimal("1500.00")

        assert (
            fee.fee_status
            == MembershipFeeStatus.PENDING
        )

        assert fee.due_date is None

        payments = db.scalars(
            select(MembershipPayment).where(
                MembershipPayment.fee_id == fee.fee_id
            )
        ).all()

        assert payments == []

        winner = db.get(User, winner_id)
        loser = db.get(User, loser_id)

        assert winner.full_name == winner_payload.full_name
        assert winner.phone == winner_payload.phone

        assert loser.full_name == loser_original_name
        assert loser.phone == loser_original_phone

        assert db.get(MemberProfile, loser_id) is None

        # The unsuccessful transaction must not leave
        # behind a fee linked to its rolled-back membership.
        rolled_back_membership_id = (
            first_result[1]
            if not first_transaction_commits
            else None
        )

        if rolled_back_membership_id is not None:
            assert db.get(
                Membership,
                rolled_back_membership_id,
            ) is None

            rolled_back_fees = db.scalars(
                select(MembershipFee).where(
                    MembershipFee.membership_id
                    == rolled_back_membership_id
                )
            ).all()

            assert rolled_back_fees == []