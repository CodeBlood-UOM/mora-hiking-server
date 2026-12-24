import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session


@pytest.fixture
def db():
    """Use an isolated membership test database and roll back test changes."""

    database_url = os.getenv("MEMBERSHIP_TEST_DATABASE_URL")

    if not database_url:
        pytest.skip("MEMBERSHIP_TEST_DATABASE_URL is not configured")

    url = make_url(database_url)

    if url.get_backend_name() != "postgresql":
        pytest.fail("Membership integration tests require PostgreSQL")

    if url.database != "mora_hiking_membership_test":
        pytest.fail(
            "Membership tests require the isolated test database"
        )

    engine = create_engine(url)

    try:
        with engine.connect() as connection:
            database_name = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            if database_name != "mora_hiking_membership_test":
                pytest.fail("Connected to an unexpected database")

            connection.rollback()
            transaction = connection.begin()

            session = Session(
                bind=connection,
                join_transaction_mode="create_savepoint",
            )

            try:
                yield session
            finally:
                session.close()

                if transaction.is_active:
                    transaction.rollback()
    finally:
        engine.dispose()