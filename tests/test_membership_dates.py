from datetime import date

import pytest

from app.services.membership_dates import (
    calculate_membership_end_date,
)


def test_annual_membership():
    result = calculate_membership_end_date(
        date(2026, 12, 23),
        12,
    )

    assert result == date(2027, 12, 23)


def test_lifetime_membership():
    result = calculate_membership_end_date(
        date(2026, 12, 23),
        None,
    )

    assert result is None


def test_leap_year_membership():
    result = calculate_membership_end_date(
        date(2024, 2, 29),
        12,
    )

    assert result == date(2025, 2, 28)


def test_end_of_month():
    result = calculate_membership_end_date(
        date(2026, 1, 31),
        1,
    )

    assert result == date(2026, 2, 28)


@pytest.mark.parametrize("duration", [0, -1, -12])
def test_invalid_membership_duration(duration):
    with pytest.raises(ValueError):
        calculate_membership_end_date(
            date(2026, 12, 23),
            duration,
        )