"""Public albums and atomic, admin-only batches of public photo links."""
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.db.models import GalleryAlbum, MediaItem, User
from app.deps import require_admin
from app.schemas.media import PhotoCreate, PhotoOut
from app.services.media import PUBLIC, IMAGE, PUBLISHED, list_photos

router = APIRouter(tags=["gallery"])
Database = Annotated[Session, Depends(get_db)]


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    album_id: int | None = Field(default=None, gt=0, strict=True)
    photos: list[PhotoCreate] = Field(min_length=1, max_length=50)


@router.get("/gallery/albums")
def albums(db: Database):
    groups = {}
    names = dict(db.execute(select(GalleryAlbum.album_id, GalleryAlbum.title)
                            .where(GalleryAlbum.visibility == PUBLIC)).all())
    for photo in list_photos(db):
        if photo.album_id not in names:
            continue
        group = groups.setdefault(photo.album_id, {
            "id": photo.album_id, "title": names[photo.album_id], "photos": [],
        })
        group["photos"].append(PhotoOut.model_validate(photo, from_attributes=True))
    for group in groups.values():
        group["photos"].reverse()
        if group["title"] == "Club gallery":
            group["title"] = group["photos"][0].title
    return list(groups.values())


@router.post("/gallery/albums", status_code=201)
def add_batch(data: Batch, db: Database, admin: Annotated[User, Depends(require_admin)]):
    urls = [str(photo.image_url) for photo in data.photos]
    if len(set(urls)) != len(urls):
        raise HTTPException(422, "Remove duplicate links.")
    try:
        if data.album_id is None:
            album = GalleryAlbum(title=data.photos[0].title, visibility=PUBLIC,
                                 created_by=admin.user_id)
            db.add(album)
            db.flush()
        else:
            album = db.scalar(select(GalleryAlbum).where(
                GalleryAlbum.album_id == data.album_id,
                GalleryAlbum.visibility == PUBLIC,
            ).with_for_update())
            if not album:
                raise HTTPException(404, "Public album not found.")
            if db.scalar(select(MediaItem.media_id).where(
                MediaItem.album_id == album.album_id, MediaItem.object_key.in_(urls),
                MediaItem.publication_status == PUBLISHED,
            )):
                raise HTTPException(409, "A link already exists in this album. Remove it and retry.")
        album_id = album.album_id
        for photo, url in zip(data.photos, urls):
            db.add(MediaItem(album_id=album_id, event_id=album.event_id,
                             title=photo.title, caption=photo.caption, object_key=url,
                             media_type=IMAGE, uploaded_by=admin.user_id,
                             publication_status=PUBLISHED, published_at=datetime.now(timezone.utc)))
        db.commit()
        return {"id": album_id}
    except Exception:
        db.rollback()
        raise
