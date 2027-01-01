import os
import secrets
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

# Load the app with test settings so these tests do not need a real login key.
with patch.dict(os.environ, DATABASE_URL="sqlite://", SECRET_KEY=secrets.token_hex(32)):
    from app.core.config import settings
    from app.core.database import get_db
    from app.db.base import ClubBase
    from app.db.models import Event, EventParticipant, Role, User, UserRole
    from app.main import app
    from app.services.events import ACTIVE, ADMIN, PUBLISHED, REGISTERED
    from scripts.seed import SAMPLE_EVENTS, seed_events
    from scripts.past_events import AUTHOR_EMAIL, PAST_EVENTS, seed_past_events

# Keep the test trip in the future, even when someone runs these tests next year.
START = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=14)
END = START + timedelta(days=2)
EVENT = dict(title="Hanthana", location="Kandy", category="Hiking", max_participants=2,
             start_datetime=START.isoformat(), end_datetime=END.isoformat())
CAMP = dict(session_title="Ridge campsite", session_type="CAMPING", location="Upper ridge",
            start_datetime=(START + timedelta(hours=10)).isoformat(), end_datetime=END.isoformat())


@pytest.fixture
def client():
    # Use SQLite unless a separate test database is supplied.
    url = os.getenv("EVENT_TEST_DATABASE_URL")
    if url:
        engine = create_engine(url)
    else:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        ClubBase.metadata.create_all(engine)
    with engine.connect() as connection, connection.begin() as transaction:
        # The API and the test share one session. We undo the test data at the end.
        with Session(connection, join_transaction_mode="create_savepoint") as db:
            app.dependency_overrides[get_db] = lambda: db
            role = db.query(Role).filter_by(role_name=ADMIN).first() or Role(role_name=ADMIN)
            db.add(role)
            users = [
                User(full_name=name, email=f"{uuid4()}@example.org", password_hash="unused",
                     account_status=status)
                for name, status in [("Admin", ACTIVE), ("Walker", ACTIVE), ("Pending", "PENDING"),
                                     ("Suspended", "SUSPENDED")]
            ]
            db.add_all(users)
            db.flush()
            db.add(UserRole(user_id=users[0].user_id, role_id=role.role_id))
            db.flush()
            with TestClient(app, base_url="http://testserver/api/v1/") as test:
                test.accounts = users
                test.db = db
                try:
                    yield test
                finally:
                    app.dependency_overrides.pop(get_db)
        transaction.rollback()
    engine.dispose()


def auth(client, index=0, seconds=300):
    # The index picks the test user. Negative seconds give us an expired token.
    token = jwt.encode(
        {"sub": str(client.accounts[index].user_id),
         "exp": datetime.now(timezone.utc) + timedelta(seconds=seconds)},
        settings.secret_key, algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def event(client):
    result = client.post("/events", headers=auth(client), json=EVENT)
    assert result.status_code == 201, result.text
    return f"/events/{result.json()['id']}"


def test_seed_publishes_events_once_and_preserves_edits(client):
    ids = seed_events(client.db)
    assert set(ids) == {item["title"] for item in SAMPLE_EVENTS}
    first = client.db.get(Event, ids[SAMPLE_EVENTS[0]["title"]])
    assert first.created_by == first.approved_by == client.accounts[0].user_id
    first.description = "Updated trail notes"
    client.db.flush()

    # A second run should keep the same IDs and the edited trail notes.
    assert seed_events(client.db) == ids
    client.db.expire_all()
    rows = client.get("/events").json()
    assert len(rows) == len(SAMPLE_EVENTS)
    assert all(row["event_status"] == PUBLISHED for row in rows)
    assert {row["title"]: row["id"] for row in rows} == ids
    assert rows[0]["description"] == "Updated trail notes"


def test_past_samples_are_public_closed_and_repeatable(client):
    client.accounts[0].account_status = "SUSPENDED"
    seed_past_events(client.db)
    client.db.flush()
    author = client.db.query(User).filter_by(email=AUTHOR_EMAIL).one()
    assert author.account_status == "INACTIVE" and not author.roles
    rows = client.get("/events").json()
    assert len(rows) == len(PAST_EVENTS) == 3
    assert {row["location"] for row in rows} == {item["location"] for item in PAST_EVENTS}
    first = client.db.get(Event, rows[0]["id"])
    first.title = "Edited sample"
    client.db.flush()
    seed_past_events(client.db)
    client.db.flush()
    updated = client.get("/events").json()
    assert [row["id"] for row in updated] == [row["id"] for row in rows]
    assert updated[0]["title"] == "Edited sample"
    for row in updated:
        path = f"/events/{row['id']}"
        assert row["event_status"] == "COMPLETED"
        assert row["event_date"] < row["end_datetime"]
        assert client.get(path).json() == row
        sessions = client.get(path + "/sessions").json()
        assert len(sessions) == 2
        assert sessions[0]["start_datetime"] == row["event_date"]
        assert sessions[-1]["end_datetime"] == row["end_datetime"]
        assert client.post(path + "/apply", headers=auth(client, 1)).status_code == 409


def test_past_samples_never_take_over_an_existing_account(client):
    client.accounts[1].email = AUTHOR_EMAIL
    client.db.flush()
    with pytest.raises(RuntimeError, match="already in use"):
        seed_past_events(client.db)
    assert client.db.query(Event).count() == 0
    assert client.accounts[1].account_status == ACTIVE


def test_seed_requires_active_admin(client):
    client.accounts[0].account_status = "SUSPENDED"
    client.db.flush()
    with pytest.raises(RuntimeError, match="active admin"):
        seed_events(client.db)
    assert client.db.query(Event).count() == 0


def test_schedule_and_public_reads(client, event):
    detail = client.get(event).json()
    assert detail["title"] == EVENT["title"]
    assert detail in client.get("/events").json()
    # A valid ID can be missing (404). An ID too large for the database is invalid (422).
    assert client.get("/events/2147483647").status_code == 404
    assert client.get("/events/2147483648").status_code == 422
    assert client.get("/events/access", headers=auth(client)).json()["can_manage"]
    assert not client.get("/events/access", headers=auth(client, 1)).json()["can_manage"]


# Start with a valid event and change one field per test.
@pytest.mark.parametrize("changes", [
    {"title": " "}, {"max_participants": 0}, {"end_datetime": START.isoformat()},
    {"start_datetime": "2020-01-01T08:00:00Z"}, {"location": "A\x00B"}, {"created_by": 42},
])
def test_invalid_event(client, changes):
    assert client.post("/events", json={**EVENT, **changes}, headers=auth(client)).status_code == 422


def test_application_access_capacity_and_history(client, event):
    apply = event + "/apply"
    # Check a guest, an expired login and a suspended account.
    for headers in [{}, auth(client, 1, -1), auth(client, 3)]:
        assert client.post(apply, headers=headers).status_code == 401
        assert client.get("/applications/me", headers=headers).status_code == 401
    result = client.post(apply, headers=auth(client, 1))
    assert result.status_code == 201
    # Check the saved row as well as the response the browser receives.
    participant = client.db.get(EventParticipant, result.json()["id"])
    assert participant.user_id == client.accounts[1].user_id
    assert participant.event_id == result.json()["event"]["id"]
    assert participant.participation_status == result.json()["status"] == REGISTERED
    assert client.post(apply, headers=auth(client, 1)).status_code == 409
    assert client.get("/applications/me", headers=auth(client, 1)).json() == [result.json()]
    # The second member cannot see the first member's application.
    assert client.get("/applications/me", headers=auth(client, 2)).json() == []
    # The second member takes the last place. Even the admin cannot take a third.
    assert client.post(apply, headers=auth(client, 2)).status_code == 201
    assert client.post(apply, headers=auth(client)).status_code == 409


def test_admin_writes_only(client, event):
    # Try each admin action as a guest (401) and as a regular member (403).
    for path, data in [
        ("/events", EVENT), (event + "/sessions", CAMP),
        (event + "/emergency-contacts", {"kind": "team", "role": "Lead", "phone": "0100000000"}),
    ]:
        assert client.post(path, json=data).status_code == 401
        assert client.post(path, json=data, headers=auth(client, 1)).status_code == 403


def test_contacts_private_validated_and_limited(client, event):
    path = event + "/emergency-contacts"
    assert client.get(path).status_code == 401
    header = auth(client)
    contact = dict(kind="team", role="Leader", phone="+94 00 000 0000")
    assert client.post(path, headers=header, json={**contact, "phone": "bad"}).status_code == 422
    assert client.post(path, headers=header, json=contact).status_code == 201
    assert client.post(path, headers=header, json=contact).status_code == 409
    # The first two hospitals are saved. The third is over the limit.
    for i, code in enumerate([201, 201, 409]):
        hospital = dict(kind="hospital", name=f"Test hospital {i}", phone=f"010000000{i}")
        assert client.post(path, headers=header, json=hospital).status_code == code
    rows = client.get(path, headers=auth(client, 1)).json()
    assert len(rows) == 3 and rows[0]["name"] == "Admin"
    assert all("email" not in row and "user_id" not in row for row in rows)


def test_camp_and_session_order_and_times(client, event):
    path = event + "/sessions"
    header = auth(client)
    assert client.get(path).json() == []
    assert client.post(path, headers=header, json={**CAMP, "end_datetime": None}).status_code == 422
    outside = {**CAMP, "end_datetime": (END + timedelta(hours=1)).isoformat()}
    assert client.post(path, headers=header, json=outside).status_code == 409
    assert client.post(path, headers=header, json=CAMP).status_code == 201
    assert client.post(path, headers=header, json=CAMP).status_code == 409
    # Add the earlier briefing last to check that the API sorts by time.
    talk = dict(session_title="Briefing", location="Trailhead", start_datetime=START.isoformat())
    assert client.post(path, headers=header, json=talk).status_code == 201
    assert [row["session_type"] for row in client.get(path).json()] == ["SESSION", "CAMPING"]
