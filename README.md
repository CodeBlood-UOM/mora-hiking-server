# Mora Hiking Server

FastAPI backend for the Mora Hiking Club system.

## Setup
1. `python -m venv venv`
2. `.\venv\Scripts\Activate.ps1`
3. `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and set your PostgreSQL password
5. Create a database named `mora_hiking` in pgAdmin
6. `uvicorn app.main:app --reload`

Check: http://localhost:8000/api/v1/health
API docs: http://localhost:8000/docs

## Events

See the [events API and test guide](docs/events.md) for the public calendar, signed-in applications, and the `GET /api/v1/applications/me` contract used by membership.
