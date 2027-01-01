from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.db.models import User
from app.deps import require_admin
from app.schemas.media import AnnouncementCreate, AnnouncementOut, PhotoCreate, PhotoOut
from app.routers import albums
from app.services import media

router = APIRouter(tags=["media"])
Database = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(require_admin)]


@router.get("/gallery", response_model=list[PhotoOut])
def gallery(db: Database):
    return media.list_photos(db)


@router.post("/gallery", response_model=PhotoOut, status_code=201)
def publish_photo(data: PhotoCreate, db: Database, admin: Admin):
    return media.publish(db, data, admin.user_id)


@router.get("/announcements", response_model=list[AnnouncementOut])
def announcements(db: Database):
    return media.list_announcements(db)


@router.post("/announcements", response_model=AnnouncementOut, status_code=201)
def publish_announcement(data: AnnouncementCreate, db: Database, admin: Admin):
    return media.publish(db, data, admin.user_id)


router.include_router(albums.router)
