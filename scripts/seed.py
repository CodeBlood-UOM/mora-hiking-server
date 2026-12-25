import argparse
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.db.models import Event, Role, User, UserRole
from app.services.events import ACTIVE, ADMIN, PUBLISHED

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


def seed_events(db) -> dict[str, int]:
    # Use the active admin with the lowest ID to publish the sample trips.
    admin_id = db.scalar(
        select(User.user_id)
        .join(UserRole, UserRole.user_id == User.user_id)
        .join(Role, Role.role_id == UserRole.role_id)
        .where(User.account_status == ACTIVE, func.upper(Role.role_name) == ADMIN)
        .order_by(User.user_id)
        .limit(1)
    )
    if admin_id is None:
        raise RuntimeError("Event seeding requires an existing active admin in users and user_roles.")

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
    from app.models import GalleryItem

    for item_data in SAMPLE_GALLERY_ITEMS:
        existing_item = db.scalar(
            select(GalleryItem).where(
                GalleryItem.title == item_data["title"]
            )
        )

        if existing_item is not None:
            print(f"Skipped existing gallery item: {item_data['title']}")
            continue

        event_title = item_data["event_title"]

        event_id = event_ids.get(event_title) if event_title else None

        if event_title and event_id is None:
            print(f"Skipped gallery item: {item_data['title']} (event not found)")
            continue

        gallery_item = GalleryItem(
            title=item_data["title"],
            image_url=item_data["image_url"],
            event_id=event_id,
        )

        db.add(gallery_item)
        print(f"Added gallery item: {gallery_item.title}")


def main():
    parser = argparse.ArgumentParser(description="Load club sample data.")
    parser.add_argument("--events-only", action="store_true", help="Seed only the events table.")
    args = parser.parse_args()
    db = SessionLocal()

    try:
        event_ids = seed_events(db)
        # With --events-only we can load trips without changing the gallery.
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
