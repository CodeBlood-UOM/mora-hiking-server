# Mora Hiking Server

Backend API for the **Mora Hiking Club** system, the club website for the University of Moratuwa hiking community. It handles accounts, membership, hiking events, the photo gallery, announcements and the achievements leaderboard.

| | |
| --- | --- |
| Language | Python 3.12+ |
| Framework | FastAPI |
| Database | PostgreSQL 16 or 17 |
| ORM and migrations | SQLAlchemy 2 and Alembic |
| Auth | JWT bearer tokens, Argon2 password hashing |
| Tests | pytest (in-memory SQLite, plus an optional PostgreSQL run) |

The web client lives in [mora-hiking-web](https://github.com/CodeBlood-UOM/mora-hiking-web).

---

## What it covers

| Module | What members and admins can do | Owner |
| --- | --- | --- |
| Registration | Register, log in, read their own account, admin account script | Dumindu |
| Membership | Profile, membership categories, admin approval of members | Sihari |
| Events | Event calendar, apply, emergency contacts, camping sessions | Sandun |
| Achievements | Submit achievements, admin review, leaderboard | Amaya |
| Media | Photo gallery, winner announcements | Kavindu |

---

## Prerequisites

| Tool | Check it works |
| --- | --- |
| Python 3.12 or newer | `python --version` |
| PostgreSQL 16 or 17 | `psql --version` |
| Git | `git --version` |
| pgAdmin 4 *(optional, to browse the database)* | |

---

## Quick start

### 1. Clone and switch to `dev`

```powershell
git clone https://github.com/DuminduYasith/mora-hiking-server.git
cd mora-hiking-server
git checkout dev
```

### 2. Install the dependencies

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Create your `.env`

```powershell
copy .env.example .env
```

| Key | Meaning |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string for your own machine |
| `SECRET_KEY` | Long random string that signs login tokens |
| `CORS_ORIGINS` | Web address that may call the API, `http://localhost:3000` by default |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `ADMIN_FULL_NAME` | Credentials used by the admin account script |

`.env` is ignored by Git. It stays on your laptop and is never committed.

### 4. Create the database

In pgAdmin (or `psql`), create an **empty** database named `mora_hiking`. If an older copy exists from the early prototype, drop it first or pick a new name and update `DATABASE_URL`.

### 5. Build the tables

```powershell
python -m alembic upgrade head
python -m alembic current
```

The second command should report `0005`. This creates all 42 tables, the triggers and the `leaderboard` view.

### 6. Create the admin account and sample events

```powershell
python -m scripts.create_admin
python -m scripts.seed --events-only
```

For a local review of **Past Events**, use the following command on a migrated development database. It works without an admin.

```powershell
python -m scripts.seed --past-events-only
```

This adds three fictional completed outings, two itinerary entries per outing and one inactive author with no roles. They count toward the local completed event total. Reruns skip the same author's trips at the same start times. The command leaves upcoming events and gallery records alone. Use the matching web client at [Past Events](http://localhost:3000/events?tab=past) to see the destination photos.

### 7. Run the API

```powershell
python -m uvicorn app.main:app --reload
```

| | |
| --- | --- |
| Health check | http://localhost:8000/api/v1/health |
| Interactive docs | http://localhost:8000/docs |

---

## API overview

Every path starts with `/api/v1`. Protected routes expect `Authorization: Bearer <token>`.

| Area | Endpoints |
| --- | --- |
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Membership | `GET /membership/categories`, `GET` and `PUT /members/me`, `GET /admin/members`, `PATCH /admin/members/{membership_id}/status` |
| Events | `GET /events`, `GET /events/{id}`, `POST /events`, `POST /events/{id}/apply`, `GET /applications/me`, `GET` and `POST /events/{id}/emergency-contacts`, `GET` and `POST /events/{id}/sessions` |
| Achievements | `GET` and `POST /achievements`, `GET /admin/achievements`, `PATCH /admin/achievements/{id}`, `GET /admin/point-rules`, `GET /leaderboard` |
| Media | `GET` and `POST /gallery`, `GET` and `POST /announcements` |
| Club | `GET /club/statistics`, `GET /health` |

Bad input returns a clear `4xx` message, never a `500`. The events routes are explained in more detail in the [events review guide](docs/events.md).

---

## Database

All tables are defined in Python under `app/db/models` and created **only** by Alembic migrations. The server never creates tables when it starts.

```
alembic/versions/
├── 0001_shared_functions.py                 shared updated_at trigger function
├── 0002_phase1_tables.py                    first 21 tables
├── 0003_phase1_triggers_and_leaderboard.py  triggers and the leaderboard view
├── 0004_phase2_tables.py                    remaining 21 tables
└── 0005_event_session_type.py               session type on event sessions
```

**Rules**

1. Never edit a migration after it has been merged. Add a new one instead.
2. Change a table by editing its model, then generate a migration: `python -m alembic revision --autogenerate -m "short description"`. Read the generated file before you commit it.
3. Everyone has their own local data. Only the structure is shared through Git.

The full design is in [docs/database/Stage-0-Database-Review.md](docs/database/Stage-0-Database-Review.md).

---

## Running the tests

```powershell
pip install -r requirements-test.txt
python -m pytest
```

Auth, events, media and admin script tests use an in-memory database, so they never touch your real data.

The membership tests need a real PostgreSQL database and are skipped until you point them at an **empty test database** (never your working `mora_hiking`):

```powershell
$env:MEMBERSHIP_TEST_DATABASE_URL = "postgresql+psycopg2://postgres:YOUR_PASSWORD@localhost:5432/mora_hiking_test"
python -m pytest
```

---

## Project structure

```
mora-hiking-server/
├── alembic/              database migrations
├── app/
│   ├── main.py           creates the app and mounts every router
│   ├── deps.py           shared login and role checks (get_current_user, require_admin)
│   ├── core/             settings, database session, security, constants
│   ├── db/models/        table definitions, one file per module
│   ├── routers/          HTTP layer: paths and status codes only
│   ├── schemas/          request and response validation
│   └── services/         business rules and database queries
├── docs/                 database review and the events guide
├── scripts/              create_admin and seed scripts
├── tests/                pytest suite
└── requirements.txt
```

Requests flow in one direction: **router → service → model**. Routers never talk to the database directly.

---

## Team workflow

- Branch from `dev` and name it `feature/<name>`.
- Open a pull request into `dev`. A teammate reviews it before it is merged.
- Nobody pushes directly to `dev` or `main`, and nobody force pushes.
- `main` only receives `dev` when the system is stable.
- Commit messages follow the pattern `type(scope): summary`, for example `feat(auth): add admin account script`.
- Roles and statuses live in constants, secrets live in `.env`, and every module has its own tests.

---

## Sample events

`python -m scripts.seed --events-only` loads five sample events. It uses the active admin with the lowest user ID as the creator and approver, so run `create_admin` first. Running it again skips events that already exist, so edits you made are kept.
