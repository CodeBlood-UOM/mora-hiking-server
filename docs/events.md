# Event API review

The branch starts from `dev` and includes the shared database schema through `c372ebb`. [Compare the event changes alone](https://github.com/DuminduYasith/mora-hiking-server/compare/c372ebb...feature/event-review-api). Run the README setup against a new database. The API uses the normalized models under `app/db/models` and never creates prototype tables at startup.

## Endpoints

Every path below starts with `/api/v1`. Protected requests use `Authorization: Bearer <token>`.

| Method and path | Who can use it | What it does |
| --- | --- | --- |
| GET /events | Everyone | Lists published and completed events by start time |
| GET /events/{id} | Everyone | Loads a single visible event |
| GET /events/access | Signed-in user | Reports whether to show event management controls |
| POST /events | Active admin | Schedules and publishes a future event |
| POST /events/{id}/apply | Signed-in user | Registers the current account once, before the start time and within capacity |
| GET /applications/me | Signed-in user | Returns that account's registrations, newest first, with event details |
| GET /events/{id}/emergency-contacts | Signed-in user | Lists team and hospital contacts for this event |
| POST /events/{id}/emergency-contacts | Active admin | Adds one explicitly supplied contact |
| GET /events/{id}/sessions | Everyone | Lists sessions and camps in time order |
| POST /events/{id}/sessions | Active admin | Adds an itinerary entry within the event dates |

The earlier `/events/applications/me` URL remains a compatibility alias. Scheduling accepts `start_datetime` or the previous `event_date` input. Calendar responses retain `id` and `event_date` and add `end_datetime`, `max_participants` and `event_status`.

## Request formats

Use the interactive [API docs](http://localhost:8000/docs) to try these with an authorized test account. Set dates in the future. The phone numbers below are dummy data.

```json
{
  "title": "Riverston Ridge Camp",
  "category": "Camping",
  "location": "Riverston, Matale",
  "start_datetime": "2028-04-21T06:00:00+05:30",
  "end_datetime": "2028-04-22T16:00:00+05:30",
  "max_participants": 18
}
```

Use the returned event ID for the other requests. A team contact defaults to the authenticated admin. An optional `user_id` references another active club account. The API only exposes the number provided for event use.

```json
{"kind":"team","role":"Trail leader","phone":"0000000000"}
```

```json
{"kind":"hospital","name":"Demo Hospital","phone":"0000000001","address":"Test address"}
```

```json
{
  "session_type": "CAMPING",
  "session_title": "Overnight camp",
  "location": "Upper ridge campsite",
  "description": "Check in with the camp leader.",
  "start_datetime": "2028-04-21T17:00:00+05:30",
  "end_datetime": "2028-04-22T08:00:00+05:30"
}
```

## Code walkthrough

1. [The router](../app/routers/events.py) reads HTTP input. A signed-in dependency checks the bearer token. A second dependency rejects management actions unless an active account has the ADMIN role. Invalid sessions return 401. Denied actions return 403.
2. [The schemas](../app/schemas/events.py) validate IDs, phone numbers, text, time zones and date order before any database write. The contact kind selects which fields are required. A camping entry must have a departure time. Validation failures return 422.
3. [The service](../app/services/events.py) checks the parent event and implements the business rules. A missing event returns 404. Duplicate submissions, a full event, a third hospital or a session outside the trip return 409. Dates are stored with an explicit time zone.
4. [The models](../app/db/models/events.py) store schedules in `events`, applications in `event_participants`, phone details in `event_contacts` and `hospital_contacts`, and itineraries in `event_sessions`. [Migration 0005](../alembic/versions/0005_event_session_type.py) adds one discriminator. Existing rows become SESSION. CAMPING uses the same location, description, start and end fields.
5. To explain the last-place test, follow `apply`. It locks the event row before checking existing registrations and counting occupied places. A second PostgreSQL transaction waits and sees the first commit. A unique constraint also protects the user/event pair. The mobile app can show a helpful error even when two tabs submit at once.

## Integration notes

For membership history, call `GET /api/v1/applications/me` with the signed-in member's bearer token. The server takes the user ID from the token. A successful response is an array ordered newest first, or `[]` when the member has no applications. Missing or invalid credentials return 401.

Each entry contains `id` (the participation ID), `status` (initially `REGISTERED`), `created_at` (the registration time) and `event` (the same fields as `GET /events/{id}`). Use `event.id` to link to the event page.

The current review uses immediate publication by an active admin, up to two hospitals, and signed-in access to contact numbers. Pending and active accounts can apply. Suspended and inactive accounts cannot. These are the review defaults. The broader approval and payment workflows are outside this module.

The shared login router is still separate from the normalized schema. The event dependency verifies the club token format (HS256 with an expiring string user ID in `sub`) and looks up the user and roles in the migrated database. When shared auth is integrated, use its dependencies with the same checks. The event branch does not issue tokens.

## Tests

From the project virtual environment run these commands.

```powershell
python -m pip install -r requirements-test.txt
python -m pytest -q tests/test_events.py
```

The default is in-memory SQLite. For the PostgreSQL run, set `EVENT_TEST_DATABASE_URL` to a separate migrated test database before running pytest. The suite uses an outer transaction per test. PostgreSQL sequences may advance. Do not use a production database.

The review checks passed on PostgreSQL 16 and SQLite. The PostgreSQL migration was also exercised from a blank database to 0005, back to 0004, and forward to 0005. Alembic reported no remaining model differences.
