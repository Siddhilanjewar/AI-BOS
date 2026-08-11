#!/bin/sh
set -e

echo "Waiting for MySQL to be ready..."
python - <<'PYEOF'
import time
import sys
from app.core.config import get_settings
from sqlalchemy import create_engine, text

settings = get_settings()
for attempt in range(60):
    try:
        engine = create_engine(settings.DATABASE_URL)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        print("MySQL is ready.")
        sys.exit(0)
    except Exception as exc:
        print(f"MySQL not ready yet (attempt {attempt + 1}/60): {exc}")
        time.sleep(2)
print("MySQL did not become ready in time.")
sys.exit(1)
PYEOF

echo "Running Alembic migrations..."
alembic upgrade head

echo "Seeding sample data (idempotent)..."
python -m app.db.seed

echo "Starting API server..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
