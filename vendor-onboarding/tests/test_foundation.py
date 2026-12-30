"""App foundation: database, health check and safe errors.

Needs DATABASE_URL and DB_SCHEMA. Writes no rows and never drops the schema.
"""
import os
import threading

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

import app as app_module
import db

TABLES = {"companies", "users", "sessions", "password_links", "vendors", "documents", "history"}
SECRET = "relation users_secret does not exist"


@pytest.fixture
def client():
    with TestClient(app_module.app, raise_server_exceptions=False) as client:  # "with" runs start-up
        yield client


@pytest.fixture
def add_route():
    """Adds a route for one test only, then removes it."""
    routes = app_module.app.router.routes
    before = list(routes)
    yield app_module.app.add_api_route
    routes[:] = before


def test_health_answers_without_login(client):
    commit = app_module.HERE / "COMMIT"
    expected = commit.read_text().strip() if commit.exists() else "dev"
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"commit": expected}


@pytest.mark.parametrize("content, expected", [(None, "dev"), ("abc123\n", "abc123")])
def test_health_reports_the_commit_file(client, monkeypatch, tmp_path, content, expected):
    if content is not None:
        (tmp_path / "COMMIT").write_text(content)
    monkeypatch.setattr(app_module, "HERE", tmp_path)
    assert client.get("/health").json() == {"commit": expected}


def test_start_up_creates_the_tables_in_the_app_schema(client):
    with db.connect() as conn:
        rows = conn.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = %s",
                            (os.environ["DB_SCHEMA"],)).fetchall()
    assert TABLES <= {row["table_name"] for row in rows}


def test_start_up_can_run_again(client):
    with TestClient(app_module.app) as again:
        assert again.get("/health").status_code == 200


def test_every_connection_uses_the_app_schema(client):
    for _ in range(2):
        with db.connect() as conn:
            assert conn.execute("SELECT current_schema() AS name").fetchone()["name"] == os.environ["DB_SCHEMA"]


def test_connection_is_closed_after_use(client):
    with db.connect() as conn:
        pass
    assert conn.closed


def test_failed_work_closes_the_connection_and_frees_its_place(client):
    for _ in range(4):  # one more than the limit, so a place that is not freed would block
        with pytest.raises(RuntimeError):
            with db.connect() as conn:
                raise RuntimeError("boom")
        assert conn.closed


def test_a_fourth_connection_waits_for_a_free_place(client):
    release = threading.Event()
    entered = [threading.Event() for _ in range(4)]

    def hold(mine):
        with db.connect():
            mine.set()
            release.wait(10)

    threads = [threading.Thread(target=hold, args=(event,), daemon=True) for event in entered]
    try:
        for thread, event in zip(threads[:3], entered[:3]):
            thread.start()
            assert event.wait(5), "three connections must be allowed at once"
        threads[3].start()
        assert not entered[3].wait(0.5), "a fourth connection must wait"
    finally:
        release.set()
    assert entered[3].wait(5), "the fourth connection must go ahead once a place is free"
    for thread in threads:
        thread.join(5)


def test_unexpected_error_gives_a_plain_message_and_is_logged(client, add_route, caplog):
    def fail():
        raise RuntimeError(SECRET)

    add_route("/test-fail", fail)
    response = client.get("/test-fail")
    assert response.status_code == 500
    assert response.json() == {"error": "Something went wrong. Please try again."}
    assert any(r.exc_info and str(r.exc_info[1]) == SECRET for r in caplog.records
               if r.name != "asyncio"), "the error must be logged"


class Sample(BaseModel):
    count: int


@pytest.mark.parametrize("body", ['{"count": "secret-value"}', "{}", "not json", ""])
def test_invalid_input_is_refused_with_a_plain_message(client, add_route, body):
    def take(sample: Sample):
        return {"count": sample.count}

    add_route("/test-input", take, methods=["POST"])
    response = client.post("/test-input", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 400
    assert response.json() == {"error": "Some details are missing or not valid. Check them and try again."}
