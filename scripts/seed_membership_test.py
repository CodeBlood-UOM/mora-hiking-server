"""Seed fictional membership categories for local integration testing."""

import os
from decimal import Decimal

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.db.models import MembershipCategory


TEST_DATABASE_NAME = "mora_hiking_membership_test"

SAMPLE_MEMBERSHIP_CATEGORIES = [
    {
        "category_name": "Student Annual Membership",
        "description": (
            "Annual membership for university students. "
            "Valid for 12 months."
        ),
        "membership_fee": Decimal("500.00"),
        "duration_months": 12,
        "is_active": True,
    },
    {
        "category_name": "Student Lifetime Membership",
        "description": (
            "Lifetime membership for university students "
            "who wish to remain part of the hiking club."
        ),
        "membership_fee": Decimal("2000.00"),
        "duration_months": None,
        "is_active": True,
    },
    {
        "category_name": "Alumni Annual Membership",
        "description": (
            "Annual membership for university alumni. "
            "Valid for 12 months."
        ),
        "membership_fee": Decimal("1000.00"),
        "duration_months": 12,
        "is_active": True,
    },
    {
        "category_name": "Alumni Lifetime Membership",
        "description": (
            "Lifetime membership for university alumni "
            "who wish to continue their hiking journey."
        ),
        "membership_fee": Decimal("5000.00"),
        "duration_months": None,
        "is_active": True,
    },
]


def seed_membership_categories(db: Session) -> None:
    """Insert missing test categories without overwriting existing records."""

    for category_data in SAMPLE_MEMBERSHIP_CATEGORIES:
        existing_category = db.scalar(
            select(MembershipCategory).where(
                MembershipCategory.category_name
                == category_data["category_name"]
            )
        )

        if existing_category is not None:
            print(
                f"Skipped existing category: "
                f"{existing_category.category_name}"
            )
            continue

        category = MembershipCategory(**category_data)

        db.add(category)

        print(f"Prepared category: {category.category_name}")


def main() -> None:
    database_url = os.getenv("MEMBERSHIP_TEST_DATABASE_URL")

    if not database_url:
        raise RuntimeError(
            "MEMBERSHIP_TEST_DATABASE_URL is not configured."
        )

    url = make_url(database_url)

    if url.get_backend_name() != "postgresql":
        raise RuntimeError(
            "Membership test seeding requires PostgreSQL."
        )

    if url.database != TEST_DATABASE_NAME:
        raise RuntimeError(
            "Refusing to seed outside the isolated membership test database."
        )

    engine = create_engine(url)

    try:
        with Session(engine) as db:
            try:
                database_name = db.execute(
                    text("SELECT current_database()")
                ).scalar_one()

                if database_name != TEST_DATABASE_NAME:
                    raise RuntimeError(
                        "Connected to an unexpected database."
                    )

                print(f"Connected to: {database_name}")
                print("WARNING: Membership fees are fictional test values.\n")

                seed_membership_categories(db)

                db.commit()

                print("\nMembership test categories seeded successfully!")

            except Exception:
                db.rollback()

                print("\nSeeding failed. All changes were rolled back.")

                raise

    finally:
        engine.dispose()


if __name__ == "__main__":
    main()