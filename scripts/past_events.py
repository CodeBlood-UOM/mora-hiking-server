"""Opt-in, fictional outings for reviewing the Past Events calendar."""

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth_constants import AccountStatus
from app.core.security import hash_password
from app.db.models import Event, EventSession, User

AUTHOR_EMAIL = "past-events@example.invalid"
AUTHOR_NAME = "Sample Event Archive"
SRI_LANKA = timezone(timedelta(hours=5, minutes=30))

PAST_EVENTS = [
    {
        "title": "Little Adam's Peak Ridge Walk",
        "location": "Little Adam's Peak, Ella",
        "category": "Sample hike",
        "description": (
            "The group followed the path above the tea fields and climbed the steps to the "
            "first viewpoint. After breakfast on the ridge, we walked back through the estate."
        ),
        "start": datetime(2026, 12, 12, 6, 30, tzinfo=SRI_LANKA),
        "stops": ["Tea estate trail", "Ridge walk and breakfast"],
    },
    {
        "title": "Baker's Falls Forest Trail",
        "location": "Baker's Falls, Horton Plains",
        "category": "Sample nature walk",
        "description": (
            "We crossed the open grassland, then followed the forest path down to the falls. "
            "At the viewing platform we compared sketches of the cascades and the ferns "
            "growing beside the water."
        ),
        "start": datetime(2026, 11, 14, 7, 0, tzinfo=SRI_LANKA),
        "stops": ["Grassland and forest walk", "Waterfall sketching and return walk"],
    },
    {
        "title": "Pidurangala Photo Walk",
        "location": "Pidurangala Rock, Sigiriya",
        "category": "Sample photo walk",
        "description": (
            "From the top of Pidurangala, the group photographed Sigiriya rising above the "
            "tree canopy. We tried wide shots of the forest and tighter frames of the rock "
            "as the morning mist lifted."
        ),
        "start": datetime(2026, 10, 17, 6, 0, tzinfo=SRI_LANKA),
        "stops": ["Climb to the viewpoint", "Landscape photography and descent"],
    },
]


def seed_past_events(db: Session) -> None:
    # Keep sample history separate from real club accounts and grant no roles.
    author = db.scalar(select(User).where(User.email == AUTHOR_EMAIL))
    if author is None:
        author = User(
            full_name=AUTHOR_NAME, email=AUTHOR_EMAIL,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            account_status=AccountStatus.INACTIVE,
        )
        db.add(author)
        db.flush()
    elif author.full_name != AUTHOR_NAME or author.account_status != AccountStatus.INACTIVE or author.roles:
        raise RuntimeError("The sample archive address is already in use.")

    for trip in PAST_EVENTS:
        start = trip["start"].astimezone(timezone.utc)
        # A title or description may have been edited since the first run.
        existing = db.scalar(select(Event.event_id).where(
            Event.created_by == author.user_id, Event.start_datetime == start,
        ))
        if existing is not None:
            continue
        event = Event(
            title=trip["title"], location=trip["location"], category=trip["category"],
            description=trip["description"], created_by=author.user_id,
            event_status="COMPLETED", start_datetime=start, end_datetime=start + timedelta(hours=3),
            published_at=start - timedelta(days=7),
        )
        db.add(event)
        db.flush()
        for index, title in enumerate(trip["stops"]):
            session_start = start + timedelta(minutes=90 * index)
            db.add(EventSession(
                event_id=event.event_id, session_title=title, start_datetime=session_start,
                end_datetime=session_start + timedelta(minutes=90),
            ))
        print(f"Added sample outing: {event.title}")
