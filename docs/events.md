# Events API

These endpoints use the existing `Event`, `EventApplication` and `User` models on `main`. No database migration is required for that schema. The separate proposed schema with `start_datetime` and `event_participants` will need an adapter before switching databases.

| Method and path | Access | Result |
| --- | --- | --- |
| `GET /api/v1/events` | Public | Calendar in chronological order |
| `GET /api/v1/events/{id}` | Public | One event or 404 |
| `POST /api/v1/events` | Active admin | Creates a public event and records the authenticated user as creator |
| `POST /api/v1/events/{id}/apply` | Signed-in user | Applies once before the start time |
| `GET /api/v1/applications/me` | Signed-in user | The caller’s applications, most recent first |

### Membership integration

Member 2 can request `GET /api/v1/applications/me` with an `Authorization: Bearer <token>` header. The response is an array of objects containing `id`, `status`, `created_at` and a nested `event` matching the web app's `HikeEvent` type. An empty history returns `[]`. The previous `/api/v1/events/applications/me` path remains a compatibility alias.

The server takes the applicant's identity from the signed token. Both pending and active users can apply in this release. Missing, invalid and expired tokens return 401. An unknown event returns 404. A duplicate application or an event that has started returns 409. The database enforces one application per user and event, including simultaneous requests.

## Integration

The event branch accepts the club’s signed bearer tokens. Public reads work on this branch alone. To sign in through the web app, the running API must also include `POST /api/v1/auth/login` and `GET /api/v1/auth/me` from [the team's auth branch](https://github.com/DuminduYasith/mora-hiking-server/tree/feature/auth-endpoints). The routers share the same user table and server secret. Keep both router registrations when integrating the branches in `app/main.py`.

Use the project setup in the README and a private, randomly generated `SECRET_KEY`. With both routers running, log in as an active admin, then use the resulting bearer token with **Authorize** in [Swagger UI](http://localhost:8000/docs).

Send an event with a future start time and explicit UTC offset.

```json
{
  "title": "Hanthana Field Walk",
  "location": "Hanthana, Kandy",
  "category": "Hiking",
  "event_date": "2028-04-21T06:30:00+05:30",
  "description": "Meet at the university gate."
}
```

Check for a 201 response, then look up its ID in the public calendar. Sign in as a member and apply with an empty request body. The first request should return 201 and a repeat should return 409. An application records interest with status `applied` and does not confirm attendance.

## Automated checks

From the server directory with the virtual environment active, run the following commands.

```powershell
python -m pip install httpx2==2.18.2
python -m unittest discover -s tests -v
```

The tests create an in-memory SQLite database per test and exercise permissions, validation, dates, ordering, duplicates, missing events and application privacy.
