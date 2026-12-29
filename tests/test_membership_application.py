from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy.exc import IntegrityError

from app.services.membership_application import (
    ensure_university_id_available,
    is_duplicate_university_id_error,
)

from app.services.membership_errors import (
    DuplicateUniversityIdError,
)


# ============================================================
# POSTGRESQL INTEGRITY ERROR IDENTIFICATION
# ============================================================


def make_integrity_error(
    sqlstate,
    constraint_name,
    *,
    legacy_driver=False,
):
    original_error = Exception("Simulated database error")

    if legacy_driver:
        original_error.pgcode = sqlstate
    else:
        original_error.sqlstate = sqlstate

    original_error.diag = SimpleNamespace(
        constraint_name=constraint_name,
    )

    return IntegrityError(
        "Simulated SQL statement",
        {},
        original_error,
    )


@pytest.mark.parametrize(
    "legacy_driver",
    [False, True],
)
def test_identifies_duplicate_university_id(legacy_driver):
    error = make_integrity_error(
        "23505",
        "uq_member_profiles_university_id",
        legacy_driver=legacy_driver,
    )

    assert is_duplicate_university_id_error(error) is True


@pytest.mark.parametrize(
    "sqlstate, constraint_name",
    [
        ("23505", "uq_users_email"),
        ("23505", "uq_memberships_one_open_per_user"),
        ("23503", "uq_member_profiles_university_id"),
        ("23502", "uq_member_profiles_university_id"),
        ("23505", None),
        (None, "uq_member_profiles_university_id"),
    ],
)
def test_rejects_unrelated_integrity_errors(
    sqlstate,
    constraint_name,
):
    error = make_integrity_error(
        sqlstate,
        constraint_name,
    )

    assert is_duplicate_university_id_error(error) is False


def test_integrity_error_without_diagnostics():
    error = IntegrityError(
        "Simulated SQL statement",
        {},
        Exception("Unknown database error"),
    )

    assert is_duplicate_university_id_error(error) is False


# ============================================================
# UNIVERSITY ID AVAILABILITY
# ============================================================


def test_missing_university_id_skips_lookup():
    db = Mock()

    ensure_university_id_available(
        db,
        university_id=None,
        user_id=1,
    )

    db.scalar.assert_not_called()


def test_available_university_id():
    db = Mock()
    db.scalar.return_value = None

    ensure_university_id_available(
        db,
        university_id="230001A",
        user_id=1,
    )

    db.scalar.assert_called_once()


def test_duplicate_university_id():
    db = Mock()
    db.scalar.return_value = 2

    with pytest.raises(
        DuplicateUniversityIdError,
        match="This university ID is already registered",
    ):
        ensure_university_id_available(
            db,
            university_id="230001A",
            user_id=1,
        )

    db.scalar.assert_called_once()