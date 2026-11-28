import pytest


@pytest.fixture()
def session(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'desk.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("TESTING", "1")
    from database.seed import seed
    from database.session import configure, init_db, session_scope

    configure(url)
    init_db()
    with session_scope() as db:
        seed(db)
        yield db


@pytest.fixture()
def client(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'api.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("TESTING", "1")
    from database.session import configure

    configure(url)
    from fastapi.testclient import TestClient

    from apps.backend.app.main import app

    with TestClient(app) as test_client:
        yield test_client
