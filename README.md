# Mora Hiking Server

FastAPI backend for the Mora Hiking Club system.

## Setup
1. `python -m venv venv`
2. `.\venv\Scripts\Activate.ps1`
3. `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and set your PostgreSQL password
5. In pgAdmin (or `psql`), drop the old `mora_hiking` database if it exists and create a fresh database named `mora_hiking`
6. Apply all database migrations:
   `alembic upgrade head`
7. Start the API server:
   `uvicorn app.main:app --reload`

Check: http://localhost:8000/api/v1/health
API docs: http://localhost:8000/docs