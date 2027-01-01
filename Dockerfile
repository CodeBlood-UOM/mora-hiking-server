FROM python:3.12-slim

# Keep Python output unbuffered and skip writing .pyc files in the container.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install Python dependencies first so Docker caches this layer when code changes.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy Alembic config, migrations, application code, and helper scripts.
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts

RUN chmod +x /app/scripts/docker-entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["/app/scripts/docker-entrypoint.sh"]
