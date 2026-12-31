"""Chunk 3, requirement 12: who added, changed or cancelled what, and when."""
from datetime import datetime, timedelta
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

import app as application
import auth
import db
import history

EMAIL = "owner@example.com"
OTHER = "second@example.com"
PASSWORD = "correct horse 42"


@pytest.fixture
def client(schema):
    with TestClient(application.app) as client:
        yield client


def browser():
    """Another visitor with their own cookies. The tables already exist."""
    return TestClient(application.app)


def user_for(email):
    with db.connect() as connection:
        row = connection.execute("SELECT id, email, role FROM users WHERE email = %s", (email,)).fetchone()
    return {"id": row[0], "email": row[1], "role": row[2]}


def sign_up(client, email=EMAIL):
    assert client.post("/api/signup", json={"email": email, "password": PASSWORD}).status_code == 201
    return user_for(email)


def record(owner, action, what, actor=None):
    with db.connect() as connection:
        history.record(connection, owner["id"], actor or owner, action, what)


def add_customer_admin(client, email="admin@customer.example"):
    """Invites come in a later chunk, so the account and its session are made directly."""
    with db.connect() as connection:
        user_id = connection.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'customer_admin') RETURNING id",
            (email, auth.hash_password(PASSWORD))).fetchone()[0]
        token = auth.start_session(connection, user_id)
    client.cookies.set(auth.COOKIE, token)
    return {"id": user_id, "email": email, "role": "customer_admin"}


def entries(client, **filters):
    response = client.get("/api/history", params=filters)
    assert response.status_code == 200
    return response.json()["entries"]


def whats(client, **filters):
    return [entry["what"] for entry in entries(client, **filters)]


def database_time():
    with db.connect() as connection:
        return connection.execute("SELECT clock_timestamp()").fetchone()[0]


# Writing an entry

def test_an_entry_has_who_what_and_when(client):
    owner = sign_up(client)
    before = database_time()
    record(owner, "added", "Plan Starter")
    after = database_time()

    [entry] = entries(client)
    assert entry["who"] == EMAIL
    assert entry["action"] == "added"
    assert entry["what"] == "Plan Starter"
    at = datetime.fromisoformat(entry["at"])
    assert at.utcoffset() == timedelta(0)
    assert before <= at <= after


def test_the_person_who_acted_is_shown_even_when_it_is_not_the_owner(client):
    owner = sign_up(client)
    admin = add_customer_admin(browser())
    record(owner, "changed", "Password for Acme", actor=admin)
    [entry] = entries(client)
    assert entry["who"] == admin["email"]


def test_newest_entries_come_first(client):
    owner = sign_up(client)
    record(owner, "added", "first")
    record(owner, "changed", "second")
    record(owner, "cancelled", "third")
    assert whats(client) == ["third", "second", "first"]


def test_entries_written_in_one_change_keep_their_order(client):
    owner = sign_up(client)
    with db.connect() as connection:
        history.record(connection, owner["id"], owner, "added", "first")
        history.record(connection, owner["id"], owner, "added", "second")
    assert whats(client) == ["second", "first"]


def test_an_entry_is_not_kept_if_its_change_fails(client):
    owner = sign_up(client)
    with pytest.raises(RuntimeError):
        with db.connect() as connection:
            history.record(connection, owner["id"], owner, "added", "Plan Starter")
            raise RuntimeError("the change failed")
    assert entries(client) == []


def test_a_new_owner_has_an_empty_history(client):
    sign_up(client)
    assert entries(client) == []


# Who may see it

def test_another_owner_cannot_see_the_entry(client):
    owner = sign_up(client)
    visitor = browser()
    other = sign_up(visitor, OTHER)
    record(owner, "added", "Plan Starter")
    record(other, "added", "Plan Other")

    assert whats(client) == ["Plan Starter"]
    assert whats(visitor) == ["Plan Other"]
    assert whats(visitor, search="Starter") == []
    assert whats(visitor, search=EMAIL) == []
    assert whats(visitor, action="added") == ["Plan Other"]
    assert whats(visitor, owner_id=owner["id"]) == ["Plan Other"]


def test_history_needs_a_sign_in(client):
    response = client.get("/api/history")
    assert response.status_code == 401
    assert response.json()["detail"]


def test_a_customer_admin_is_refused(client):
    owner = sign_up(client)
    record(owner, "added", "Plan Starter")
    visitor = browser()
    add_customer_admin(visitor)
    response = visitor.get("/api/history")
    assert response.status_code == 403
    assert response.json()["detail"]
    assert "Plan Starter" not in response.text


def test_history_cannot_be_written_or_removed_from_outside(client):
    owner = sign_up(client)
    record(owner, "added", "Plan Starter")
    assert client.post("/api/history", json={"what": "made up"}).status_code == 405
    assert client.delete("/api/history").status_code == 405
    assert whats(client) == ["Plan Starter"]


# Search and filter

@pytest.fixture
def filled(client):
    owner = sign_up(client)
    record(owner, "added", "Plan Starter")
    record(owner, "changed", "Customer Acme Builders")
    record(owner, "cancelled", "Usage for Acme Builders")
    return client


@pytest.mark.parametrize("filters, found", [
    ({"search": "acme"}, ["Usage for Acme Builders", "Customer Acme Builders"]),
    ({"search": "  STARTER  "}, ["Plan Starter"]),
    ({"search": "cancelled"}, ["Usage for Acme Builders"]),
    ({"search": "nothing like this"}, []),
    ({"action": "changed"}, ["Customer Acme Builders"]),
    ({"search": "acme", "action": "cancelled"}, ["Usage for Acme Builders"]),
    ({"search": "starter", "action": "changed"}, []),
    ({"search": "", "action": ""}, ["Usage for Acme Builders", "Customer Acme Builders", "Plan Starter"]),
])
def test_history_can_be_searched_and_filtered(filled, filters, found):
    assert whats(filled, **filters) == found


def test_search_finds_the_person(filled):
    assert len(entries(filled, search="OWNER@")) == 3


@pytest.mark.parametrize("search, found", [
    ("%", ["Discount 10% note"]),
    ("_", ["file_a"]),
    ("\\", ["back\\slash"]),
    ("' OR '1'='1", []),
])
def test_search_text_is_taken_literally(client, search, found):
    owner = sign_up(client)
    for what in ("Discount 10% note", "file_a", "back\\slash", "plain"):
        record(owner, "added", what)
    assert whats(client, search=search) == found


# Screen

class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags, self.words = [], []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.words.append(data.strip())


def test_page_has_a_searchable_history_table(client):
    page = Page(client.get("/").text)
    assert any(tag == "a" and a.get("href") == "#/history" for tag, a in page.tags)
    assert any(tag == "input" and a.get("type") == "search" for tag, a in page.tags)
    assert any(tag == "select" for tag, _ in page.tags)
    assert any(tag == "table" for tag, _ in page.tags)
    for words in ("History", "When", "Who", "Action", "What"):
        assert words in page.words, words
