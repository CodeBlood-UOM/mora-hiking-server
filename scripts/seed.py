import argparse
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.db.models import Event, MediaItem, Role, User, UserRole
from app.schemas.media import PhotoCreate
from app.services.media import add_photo
from app.services.events import ACTIVE, ADMIN, PUBLISHED
from scripts.past_events import seed_past_events

SAMPLE_EVENTS = [
    {
        "title": "Knuckles Mountain Adventure",
        "description": "Explore the beautiful mountain trails of the Knuckles range.",
        "location": "Knuckles Mountain Range",
        "start_datetime": datetime(2027, 1, 16, 6, 0, tzinfo=timezone.utc),
        "category": "Hiking",
    },
    {
        "title": "Hanthana Sunrise Hike",
        "description": "Enjoy an early morning hike and stunning sunrise views.",
        "location": "Hanthana, Kandy",
        "start_datetime": datetime(2027, 1, 23, 5, 30, tzinfo=timezone.utc),
        "category": "Hiking",
    },
    {
        "title": "Riverston Nature Trail",
        "description": "Discover the natural beauty and scenic landscapes of Riverston.",
        "location": "Riverston, Matale",
        "start_datetime": datetime(2027, 2, 6, 7, 0, tzinfo=timezone.utc),
        "category": "Nature",
    },
    {
        "title": "Adam's Peak Preparation Hike",
        "description": "A preparation hike focused on endurance and group coordination.",
        "location": "Sri Pada",
        "start_datetime": datetime(2027, 2, 13, 6, 0, tzinfo=timezone.utc),
        "category": "Training",
    },
    {
        "title": "Horton Plains Exploration",
        "description": "Explore the beautiful trails and landscapes of Horton Plains.",
        "location": "Horton Plains, Nuwara Eliya",
        "start_datetime": datetime(2027, 2, 20, 6, 30, tzinfo=timezone.utc),
        "category": "Nature",
    },
]

SAMPLE_GALLERY_ITEMS = [
    {
        "title": "Mountain Trail Views",
        "image_url": "https://images.unsplash.com/photo-1464822759023-fed622ff2c3b",
        "event_title": "Knuckles Mountain Adventure",
    },
    {
        "title": "Sunrise at Hanthana",
        "image_url": "https://images.unsplash.com/photo-1470770841072-f978cf4d019e",
        "event_title": "Hanthana Sunrise Hike",
    },
    {
        "title": "Riverston Landscapes",
        "image_url": "https://images.unsplash.com/photo-1472396961693-142e6e269027",
        "event_title": "Riverston Nature Trail",
    },
    {
        "title": "Hiking Team Memories",
        "image_url": "https://images.unsplash.com/photo-1551632811-561732d1e306",
        "event_title": None,
    },
]


def get_admin_id(db) -> int:
    # Use the active admin with the lowest ID for sample events and gallery photos.
    admin_id = db.scalar(
        select(User.user_id)
        .join(UserRole, UserRole.user_id == User.user_id)
        .join(Role, Role.role_id == UserRole.role_id)
        .where(User.account_status == ACTIVE, func.upper(Role.role_name) == ADMIN)
        .order_by(User.user_id)
        .limit(1)
    )
    if admin_id is None:
        raise RuntimeError("Seeding requires an existing active admin in users and user_roles.")
    return admin_id


def seed_events(db) -> dict[str, int]:
    admin_id = get_admin_id(db)

    now = datetime.now(timezone.utc)
    event_ids = {}

    for event_data in SAMPLE_EVENTS:
        # Skip a trip with the same title and start time so we keep any edited notes.
        event = db.scalar(
            select(Event).where(
                Event.title == event_data["title"],
                Event.start_datetime == event_data["start_datetime"],
            )
        )

        if event is None:
            event = Event(
                **event_data, created_by=admin_id, approved_by=admin_id,
                event_status=PUBLISHED, approved_at=now, published_at=now,
            )
            db.add(event)
            # Ask the database for the new event ID before we save the whole batch.
            db.flush()

            print(f"Added event: {event.title}")
        else:
            print(f"Skipped existing event: {event.title}")

        # Other sample records can use a trip's title to find its ID.
        event_ids[event.title] = event.event_id

    return event_ids


def seed_gallery_items(db, event_ids):
    admin_id = get_admin_id(db)
    for sample in SAMPLE_GALLERY_ITEMS:
        event_id = event_ids.get(sample["event_title"])
        if sample["event_title"] and event_id is None:
            continue
        data = PhotoCreate(title=sample["title"], image_url=sample["image_url"])
        existing = db.scalar(select(MediaItem.media_id).where(
            MediaItem.object_key == str(data.image_url), MediaItem.event_id == event_id,
        ))
        if existing is None:
            add_photo(db, data, admin_id, event_id)


def main():
    parser = argparse.ArgumentParser(description="Load club sample data.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--events-only", action="store_true", help="Seed only the events table.")
    mode.add_argument("--past-events-only", action="store_true",
                      help="Load three completed sample trips and their itineraries for local review.")
    args = parser.parse_args()
    db = SessionLocal()

    try:
        if args.past_events_only:
            seed_past_events(db)
        else:
            event_ids = seed_events(db)
            if not args.events_only:
                seed_gallery_items(db, event_ids)

        db.commit()

        print("\nSeed data added successfully!")

    except Exception:
        db.rollback()
        print("\nSeeding failed. All changes were rolled back.")
        raise

    finally:
        db.close()


if __name__ == "__main__":
    main()
