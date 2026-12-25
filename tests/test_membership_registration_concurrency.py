import os

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Event
from uuid import uuid4

import pytest

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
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
)

from app.services.membership_registration import (
    create_initial_membership,
)

from app.services.membership_errors import (
    OpenMembershipAlreadyExistsError,
)


# ============================================================
# ISOLATED CONCURRENCY TEST DATABASE
# ============================================================


@pytest.fixture
def concurrency_engine():
    """
    Use separate database connections for concurrency testing.

    Never run these tests against the development database.
    """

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


@pytest.fixture
def registration_setup(concurrency_engine):
    """
    Create committed setup records visible to multiple sessions.

    Remove only the records created by this test.
    """

    unique_id = uuid4().hex

    user_email = (
        f"concurrency-{unique_id}@example.com"
    )

    category_name = (
        f"Concurrency Test {unique_id}"
    )

    try:
        with Session(concurrency_engine) as db:
            user = User(
                full_name="Concurrency Test User",
                email=user_email,
                password_hash="test-placeholder-hash",
                account_status=AccountStatus.PENDING,
                is_confirmed=False,
            )

            category = MembershipCategory(
                category_name=category_name,
                description="Temporary concurrency test",
                membership_fee=Decimal("1500.00"),
                duration_months=12,
                is_active=True,
            )

            db.add_all([user, category])
            db.flush()

            user_id = user.user_id
            category_id = category.category_id

            db.commit()

        yield user_id, category_id

    finally:
        with Session(concurrency_engine) as db:
            user = db.scalar(
                select(User).where(
                    User.email == user_email
                )
            )

            if user is not None:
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
# DATABASE LOCK VERIFICATION
# ============================================================


def test_registration_holds_user_row_lock(
    concurrency_engine,
    registration_setup,
):
    """
    Verify that the registration service holds a PostgreSQL
    row lock on the user until the transaction ends.
    """

    from sqlalchemy.exc import OperationalError

    user_id, category_id = registration_setup

    with Session(concurrency_engine) as first_db:
        create_initial_membership(
            first_db,
            user_id=user_id,
            category_id=category_id,
        )

        try:
            with Session(concurrency_engine) as second_db:
                with pytest.raises(
                    OperationalError
                ) as error:
                    second_db.scalar(
                        select(User)
                        .where(User.user_id == user_id)
                        .with_for_update(nowait=True)
                    )

                # PostgreSQL lock_not_available.
                assert (
                    error.value.orig.pgcode
                    == "55P03"
                )

                second_db.rollback()

        finally:
            first_db.rollback()

    # The lock should be released after rollback.
    with Session(concurrency_engine) as verification_db:
        user = verification_db.scalar(
            select(User)
            .where(User.user_id == user_id)
            .with_for_update(nowait=True)
        )

        assert user is not None

        assert verification_db.get(
            MemberProfile, user_id
        ) is None

        verification_db.rollback()


# ============================================================
# CONCURRENT REGISTRATION TESTS
# ============================================================


@pytest.mark.parametrize(
    "first_transaction_commits",
    [True, False],
    ids=[
        "first-request-commits",
        "first-request-rolls-back",
    ],
)
def test_concurrent_membership_registration(
    concurrency_engine,
    registration_setup,
    first_transaction_commits,
):
    """
    Verify that concurrent registration attempts cannot
    create duplicate membership records.

    If the first request rolls back, the second request
    should be able to complete successfully.
    """

    user_id, category_id = registration_setup

    first_registration_ready = Event()
    second_request_started = Event()
    release_first_transaction = Event()

    def first_request():
        with Session(concurrency_engine) as db:
            try:
                result = create_initial_membership(
                    db,
                    user_id=user_id,
                    category_id=category_id,
                )

                membership_id = (
                    result.membership.membership_id
                )

                first_registration_ready.set()

                if not release_first_transaction.wait(
                    timeout=15
                ):
                    raise TimeoutError(
                        "First transaction release timed out"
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
        if not first_registration_ready.wait(
            timeout=15
        ):
            raise TimeoutError(
                "First registration did not become ready"
            )

        with Session(concurrency_engine) as db:
            try:
                second_request_started.set()

                result = create_initial_membership(
                    db,
                    user_id=user_id,
                    category_id=category_id,
                )

                membership_id = (
                    result.membership.membership_id
                )

                db.commit()

                return (
                    "created",
                    membership_id,
                )

            except OpenMembershipAlreadyExistsError:
                db.rollback()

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
            assert first_registration_ready.wait(
                timeout=15
            ), "First registration did not become ready"

            assert second_request_started.wait(
                timeout=15
            ), "Second request did not start"

            # The second request cannot finish while
            # the first transaction holds the user lock.
            with pytest.raises(TimeoutError):
                second_future.result(timeout=0.5)

        finally:
            # Always release the first transaction,
            # including when an assertion fails.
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

        expected_membership_id = first_result[1]

    else:
        assert first_result[0] == "rolled_back"
        assert second_result[0] == "created"

        expected_membership_id = second_result[1]

    # Verify the final committed database state using
    # a third independent session.
    with Session(concurrency_engine) as db:
        profiles = db.scalars(
            select(MemberProfile).where(
                MemberProfile.user_id == user_id
            )
        ).all()

        memberships = db.scalars(
            select(Membership).where(
                Membership.user_id == user_id
            )
        ).all()

        assert len(profiles) == 1
        assert len(memberships) == 1

        membership = memberships[0]

        assert (
            membership.membership_id
            == expected_membership_id
        )

        assert (
            membership.category_id
            == category_id
        )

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

        assert (
            fees[0].amount_due
            == Decimal("1500.00")
        )

        assert (
            fees[0].fee_status
            == MembershipFeeStatus.PENDING
        )

        assert fees[0].due_date is None