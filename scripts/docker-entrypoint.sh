#!/bin/sh
set -e

# Apply any pending Alembic migrations before starting the API server.
python -m alembic upgrade head

# Start FastAPI on all interfaces so Docker port mapping can reach it.
exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
