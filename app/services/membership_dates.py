from calendar import monthrange
from datetime import date


def calculate_membership_end_date(
    start_date: date,
    duration_months: int | None,
) -> date | None:
    """Calculate membership expiry using calendar months."""

    if duration_months is None:
        return None

    if duration_months <= 0:
        raise ValueError(
            "Membership duration must be greater than zero"
        )

    total_months = start_date.month - 1 + duration_months

    target_year = start_date.year + total_months // 12
    target_month = total_months % 12 + 1

    last_day = monthrange(target_year, target_month)[1]
    target_day = min(start_date.day, last_day)

    return date(target_year, target_month, target_day)