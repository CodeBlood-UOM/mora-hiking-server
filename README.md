# Mora Hiking Server

Backend REST API for the **Mora Hiking Club** web platform at the **University of Moratuwa**, developed by **Team CodeBlood (CodeBlood-UOM)**. It handles user registration and authentication, club membership workflows, hiking events, photo gallery albums, announcements, and the achievements leaderboard.

| | |
| --- | --- |
| Organization | [CodeBlood-UOM](https://github.com/CodeBlood-UOM) |
| Language | Python 3.12+ |
| Framework | FastAPI |
| Database | PostgreSQL 16 or 17 |
| ORM & Migrations | SQLAlchemy 2 and Alembic |
| Auth & Security | JWT bearer tokens (HS256), Argon2 password hashing |
| Testing | pytest (in-memory SQLite + optional PostgreSQL integration run) |
| Containers | Docker & Docker Compose |

The frontend client lives in [CodeBlood-UOM/mora-hiking-web](https://github.com/CodeBlood-UOM/mora-hiking-web).

---

## Team & Member Contributions

| Member | Module | Backend Responsibilities & Contributions |
| --- | --- | --- |
| **A. L. S. T. Liyanaarachchi** (Sandun) | Events & Outings | Public & past events API, event creation, member applications (`POST /events/{id}/apply`, `GET /applications/me`), emergency contacts, camping sessions, event & past-event seed scripts, event tests, and events review guide |
| **D. Y. Samararathna** (Dumindu) | Registration, Auth, Database & DevOps | Normalized `users`, `roles`, and `user_roles` schema, 42-table Alembic migration setup, `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, Argon2 + JWT security, shared `get_current_user` / `require_admin` / `require_roles` dependencies, idempotent `scripts/create_admin.py`, auth & admin test suite, Docker setup, and documentation |
| **S. N. Sathyawardhana** (Sihari) | Membership & Profiles | Membership categories, member profiles (`GET` / `PUT /members/me`), membership applications, authenticated membership activity timeline API (`GET /members/me/activity`), admin member activation/rejection endpoints, and membership test suite |
| **K. K. Jayasinghe** (Kavindu) | Media, Gallery & Announcements | Public gallery albums (`GET /gallery/albums`), admin batch photo publishing, media gallery endpoints (`/gallery`), and club announcements (`/announcements`) |
| **R. D. T. A. Dayarathna** (Amaya) | Achievements & Leaderboard | Achievement submissions (`GET` / `POST /achievements`), admin review and approval workflow (`/admin/achievements`), point rules management (`/admin/point-rules`), and public leaderboard API (`/leaderboard`) |

---

## Prerequisites

| Tool | Check it works |
| --- | --- |
| Python 3.12 or newer | `python --version` |
| PostgreSQL 16 or 17 | `psql --version` |
| Git | `git --version` |
| Docker Desktop *(optional, for containerized setup)* | `docker --version` |
| pgAdmin 4 *(optional, to browse the database)* | |

---

## Quick start (local)

### 1. Clone and switch to `dev`

```powershell
git clone https://github.com/CodeBlood-UOM/mora-hiking-server.git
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

## Running with Docker Compose

You can run PostgreSQL alone (keeping `uvicorn` local) or run both PostgreSQL and FastAPI in containers:

```powershell
# PostgreSQL only (mapped to host port 5436 so it never clashes with local Postgres)
docker compose up -d

# PostgreSQL + FastAPI (automatically runs Alembic migrations on startup)
docker compose --profile app up -d --build

# Seed admin account & sample events inside the container
docker compose --profile app exec backend python -m scripts.create_admin
docker compose --profile app exec backend python -m scripts.seed --events-only

# Stop containers (keep DB volume)
docker compose down
```

---

## API overview

Every path starts with `/api/v1`. Protected routes expect `Authorization: Bearer <token>`.

| Area | Endpoints |
| --- | --- |
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Membership | `GET /membership/categories`, `POST /membership/applications`, `GET` & `PUT /members/me`, `GET /members/me/activity`, `GET /admin/members`, `PATCH /admin/members/{membership_id}/status` |
| Events | `GET /events`, `GET /events/{id}`, `POST /events`, `POST /events/{id}/apply`, `GET /applications/me`, `GET` & `POST /events/{id}/emergency-contacts`, `GET` & `POST /events/{id}/sessions` |
| Achievements | `GET` & `POST /achievements`, `GET /admin/achievements`, `PATCH /admin/achievements/{id}`, `GET /admin/point-rules`, `GET /leaderboard` |
| Media & Albums | `GET` & `POST /gallery`, `GET /gallery/albums`, `GET` & `POST /announcements` |
| Club | `GET /club/statistics`, `GET /health` |

Bad input returns a clear `4xx` message, never a `500`. The events routes are explained in more detail in the [events review guide](docs/events.md).

---

## Database

All tables are defined in Python under `app/db/models` and created **only** by Alembic migrations. The server never creates tables when it starts.

```text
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

Auth, events, media, and admin script tests use an in-memory database, so they never touch your real data.

The membership tests need a real PostgreSQL database and are skipped until you point them at an **empty test database** (never your working `mora_hiking`):

```powershell
$env:MEMBERSHIP_TEST_DATABASE_URL = "postgresql+psycopg2://postgres:YOUR_PASSWORD@localhost:5432/mora_hiking_test"
python -m pytest
```

---

## Project structure

```text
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
├── scripts/              create_admin, seed, past_events, and docker-entrypoint scripts
├── tests/                pytest suite
├── Dockerfile            container image definition
├── compose.yaml          local PostgreSQL + FastAPI Docker Compose setup
└── requirements.txt
```

Requests flow in one direction: **router → service → model**. Routers never talk to the database directly.

---

## Team workflow

- Branch from `dev` and name it `feature/<name>`, `fix/<name>`, or `docs/<name>`.
- Open a pull request into `dev`. A teammate reviews it before it is merged.
- Nobody pushes directly to `dev` or `main`, and nobody force pushes.
- `main` only receives `dev` when the system is stable.
- Commit messages follow the pattern `type(scope): summary`, for example `feat(auth): add admin account script`.
- Roles and statuses live in constants, secrets live in `.env`, and every module has its own tests.

---

## Sample events

`python -m scripts.seed --events-only` loads five sample events. It uses the active admin with the lowest user ID as the creator and approver, so run `create_admin` first. Running it again skips events that already exist, so edits you made are kept.
