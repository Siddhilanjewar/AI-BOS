"""Convenience helper for local/dev/test bootstrapping without Alembic.
Docker/production always run `alembic upgrade head`; this is used by the
pytest fixtures (SQLite) and can optionally be run manually in dev."""
from app.db.base import Base
from app.db.session import engine
from app import models  # noqa: F401


def create_all() -> None:
    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    create_all()
    print("Schema created.")
