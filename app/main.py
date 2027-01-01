
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.routers import achievements, auth, club_statistics, events, health, media, membership
from app.services.events import Conflict, NotFound

app = FastAPI(title="Mora Hiking Club API")


# A missing event gives 404. A conflict, such as a full trip, gives 409.
@app.exception_handler(NotFound)
@app.exception_handler(Conflict)
async def event_error(request: Request, exc: NotFound | Conflict):
    code = 404 if isinstance(exc, NotFound) else 409
    return JSONResponse(status_code=code, content={"detail": str(exc)})


app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API_PREFIX = "/api/v1"

app.include_router(health.router, prefix=API_PREFIX)
app.include_router(auth.router, prefix=f"{API_PREFIX}/auth")
# The events router also handles /applications/me, so both paths start with /api/v1.
app.include_router(events.router, prefix=API_PREFIX)
app.include_router(achievements.router, prefix=API_PREFIX)
app.include_router(membership.router, prefix=API_PREFIX)
app.include_router(media.router, prefix=API_PREFIX)
app.include_router(club_statistics.router, prefix=API_PREFIX)