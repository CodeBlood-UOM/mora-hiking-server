import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import settings


@pytest.fixture
def db():
    """Use an isolated test database and roll back test changes."""

    url = make_url(settings.database_url)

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