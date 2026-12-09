# MediMove API for a hosted server (e.g. Render). Not used for local development.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Migrate, seed only if the database is empty, then serve on the port the host gives.
# Inside the container the server must listen on every interface so the host can reach it.
CMD python -m alembic upgrade head \
 && python -m app.seed --if-empty \
 && python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
