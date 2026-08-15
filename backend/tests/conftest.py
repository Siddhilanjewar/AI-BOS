import os
import sys

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

# Route Chroma and the DB to scratch locations for the whole test session so
# tests never touch the developer's real persisted vector store or MySQL DB.
_TEST_DIR = os.path.dirname(__file__)
_TEST_CHROMA_DIR = os.path.join(_TEST_DIR, "_test_chroma_data")
_TEST_DB_PATH = os.path.join(_TEST_DIR, "_test.db")
os.environ["CHROMA_PERSIST_DIR"] = _TEST_CHROMA_DIR
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH}"

import pytest


@pytest.fixture(scope="session", autouse=True)
def _cleanup_test_scratch_dirs(test_db_engine):
    yield
    test_db_engine.dispose()
    import shutil
    shutil.rmtree(_TEST_CHROMA_DIR, ignore_errors=True)
    if os.path.exists(_TEST_DB_PATH):
        try:
            os.remove(_TEST_DB_PATH)
        except PermissionError:
            pass


@pytest.fixture(scope="session")
def test_db_engine():
    from app.db.init_db import create_all
    create_all()
    from app.db.session import engine
    return engine


@pytest.fixture()
def db_session(test_db_engine):
    from app.db.session import SessionLocal
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def client(db_session):
    from fastapi.testclient import TestClient
    from app.db.seed import seed_admin_user, seed_employees

    seed_employees(db_session)
    seed_admin_user(db_session)

    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def auth_headers(client):
    from app.db import seed_data

    resp = client.post("/api/auth/login", json={
        "email": seed_data.DEFAULT_ADMIN_USER["email"],
        "password": seed_data.DEFAULT_ADMIN_USER["password"],
    })
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
