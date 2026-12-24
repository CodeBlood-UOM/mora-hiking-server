# Mora Hiking Server

FastAPI backend for the Mora Hiking Club system.

## Setup
1. `python -m venv venv`
2. `.\venv\Scripts\Activate.ps1`
3. `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` if needed. Set `DATABASE_URL`, a private random `SECRET_KEY`, and the web origin in `CORS_ORIGINS`.
5. Use a fresh PostgreSQL 16 or 17 database such as `mora_hiking`. If the prototype already uses that name, choose another empty database and update `DATABASE_URL`. Keep the old data separate.
6. Run `python -m alembic upgrade head` and check `python -m alembic current` reports `0005`.
7. `python -m uvicorn app.main:app --reload`

Check: http://localhost:8000/api/v1/health
API docs: http://localhost:8000/docs

The [events review guide](docs/events.md) covers the API contract, test commands, permissions and a code walkthrough.

To load five sample events into a migrated development database, run `python -m scripts.seed --events-only`. The script uses the active admin with the lowest user ID as creator and approver. It stops if there is no active admin. Reruns skip events with the same title and start time and preserve existing edits. Use the flag to skip the prototype gallery seeder.
