from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    AwardWinner, CompetitionResult, GalleryAlbum, MediaItem, WinnerAnnouncement,
)
from app.schemas.media import AnnouncementCreate, PhotoCreate
from app.services.events import Conflict, NotFound, PUBLISHED

PUBLIC = "PUBLIC"
IMAGE = "IMAGE"


def list_photos(db: Session):
    # An inner join also hides orphaned photos if a private album is removed.
    return db.scalars(
        select(MediaItem)
        .join(GalleryAlbum, GalleryAlbum.album_id == MediaItem.album_id)
        .where(
            GalleryAlbum.visibility == PUBLIC,
            MediaItem.media_type == IMAGE,
            MediaItem.publication_status == PUBLISHED,
            MediaItem.object_key.startswith("https://") | MediaItem.object_key.startswith("http://"),
        )
        .order_by(MediaItem.media_id.desc())
    ).all()


def public_album(db: Session, author_id: int, event_id: int | None = None):
    title = "Club gallery"
    album = db.scalar(select(GalleryAlbum).where(
        GalleryAlbum.title == title,
        GalleryAlbum.event_id == event_id,
        GalleryAlbum.visibility == PUBLIC,
    ).order_by(GalleryAlbum.album_id))
    if album is None:
        album = GalleryAlbum(title=title, event_id=event_id, visibility=PUBLIC, created_by=author_id)
        db.add(album)
        db.flush()
    return album


def add_photo(db: Session, data: PhotoCreate, author_id: int, event_id: int | None = None):
    album = public_album(db, author_id, event_id)
    photo = MediaItem(
        title=data.title, caption=data.caption, object_key=str(data.image_url),
        media_type=IMAGE, album_id=album.album_id, event_id=event_id,
        uploaded_by=author_id, publication_status=PUBLISHED, published_at=datetime.now(timezone.utc),
    )
    db.add(photo)
    db.flush()
    return photo


def list_announcements(db: Session):
    return db.scalars(
        select(WinnerAnnouncement)
        .where(WinnerAnnouncement.publication_status == PUBLISHED)
        .order_by(WinnerAnnouncement.announcement_id.desc())
    ).all()


def add_announcement(db: Session, data: AnnouncementCreate, author_id: int):
    if data.winner_id is not None:
        if db.get(AwardWinner, data.winner_id) is None:
            raise NotFound("Award winner not found.")
    elif db.get(CompetitionResult, data.competition_result_id) is None:
        raise NotFound("Competition result not found.")
    announcement = WinnerAnnouncement(
        **data.model_dump(), author_id=author_id,
        publication_status=PUBLISHED, published_at=datetime.now(timezone.utc),
    )
    db.add(announcement)
    return announcement


def publish(db: Session, data: PhotoCreate | AnnouncementCreate, author_id: int):
    try:
        if isinstance(data, PhotoCreate):
            record = add_photo(db, data, author_id)
        else:
            record = add_announcement(db, data, author_id)
        db.commit()
        db.refresh(record)
        return record
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("Could not publish. Check the referenced records and retry.") from exc
