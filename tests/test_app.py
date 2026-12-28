import pytest
from fastapi.testclient import TestClient

from app import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VENDOR_DB", str(tmp_path / "v.db"))
    return TestClient(app)


def test_add_and_list(client):
    assert client.post("/vendors", json={"name": "Acme", "email": "a@x.com"}).status_code == 201
    assert [v["name"] for v in client.get("/vendors").json()] == ["Acme"]


@pytest.mark.parametrize("body", [{"name": "", "email": "a@x.com"}, {"name": "A", "email": "ax.com"}, {}])
def test_rejects_bad_input(client, body):
    response = client.post("/vendors", json=body)
    assert response.status_code == 400 and "required" in response.json()["error"]
    assert client.get("/vendors").json() == []


def test_health_has_commit(client):
    assert "commit" in client.get("/health").json()
