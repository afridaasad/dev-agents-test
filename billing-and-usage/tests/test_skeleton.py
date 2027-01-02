"""Chunk 1: platform rules, and money exact to the cent."""
import re
import threading
from html.parser import HTMLParser
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

import app as application
import billing
import db

FOLDER = Path(__file__).resolve().parents[1]


class Tags(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.found = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.found.append((tag, dict(attrs)))


@pytest.fixture
def client():
    return TestClient(application.app)


def table_exists(connection, schema, table):
    query = "SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s"
    return connection.execute(query, (schema, table)).fetchone() is not None


# Health

def test_health_answers_without_sign_in(client, monkeypatch, tmp_path):
    monkeypatch.setattr(application, "COMMIT_FILE", tmp_path / "COMMIT")
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"commit": "dev"}


def test_health_shows_the_commit_file(client, monkeypatch, tmp_path):
    (tmp_path / "COMMIT").write_text("abc123\n")
    monkeypatch.setattr(application, "COMMIT_FILE", tmp_path / "COMMIT")
    assert client.get("/health").json() == {"commit": "abc123"}


def test_commit_file_is_in_the_app_folder():
    assert Path(application.COMMIT_FILE).resolve() == FOLDER / "COMMIT"


# Database

def test_start_up_can_run_twice_and_keeps_data(schema):
    with TestClient(application.app):
        with db.connect() as connection:
            connection.execute("CREATE TABLE kept (n int)")
            connection.execute("INSERT INTO kept VALUES (1)")
    with TestClient(application.app) as client:
        assert client.get("/health").status_code == 200
    with db.connect() as connection:
        assert connection.execute("SELECT n FROM kept").fetchall() == [(1,)]


def test_every_connection_uses_the_app_schema(schema):
    db.init()
    with db.connect() as connection:
        assert connection.execute("SELECT current_schema()").fetchone()[0] == schema
        connection.execute("CREATE TABLE placed (n int)")
    with db.connect() as connection:
        assert table_exists(connection, schema, "placed")
        assert not table_exists(connection, "public", "placed")


def test_a_failed_change_is_not_saved(schema):
    db.init()
    with db.connect() as connection:
        connection.execute("CREATE TABLE changes (n int)")
    with pytest.raises(RuntimeError):
        with db.connect() as connection:
            connection.execute("INSERT INTO changes VALUES (1)")
            raise RuntimeError("stopped half way")
    with db.connect() as connection:
        assert connection.execute("SELECT count(*) FROM changes").fetchone()[0] == 0


def test_at_most_three_connections_and_all_are_closed(schema, monkeypatch):
    db.init()
    real_connect = psycopg.connect
    opened, open_at_once, failures = [], [], []
    lock = threading.Lock()

    def counting_connect(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        with lock:
            opened.append(connection)
            open_at_once.append(sum(not c.closed for c in opened))
        return connection

    monkeypatch.setattr(psycopg, "connect", counting_connect)

    def work():
        try:
            with db.connect() as connection:
                connection.execute("SELECT pg_sleep(0.2)")
        except Exception as error:
            failures.append(error)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert failures == []
    assert len(opened) == 8
    assert max(open_at_once) <= 3
    assert all(c.closed for c in opened)


def test_a_failure_does_not_use_up_a_connection_slot(schema):
    db.init()
    for _ in range(4):
        with pytest.raises(psycopg.Error):
            with db.connect() as connection:
                connection.execute("SELECT * FROM no_such_table")
    done = []

    def work():
        with db.connect() as connection:
            done.append(connection.execute("SELECT 1").fetchone()[0])

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(timeout=10)
    assert done == [1]


# Money

@pytest.mark.parametrize("value, cents", [
    ("0", 0),
    ("0.01", 1),
    ("0.1", 10),
    ("0.29", 29),
    ("1.15", 115),
    ("19.99", 1999),
    ("49", 4900),
    (" 12.50 ", 1250),
    (49, 4900),
    (0.29, 29),
    (1.15, 115),
    ("1000000.00", 100000000),
])
def test_money_converts_to_exact_cents(value, cents):
    result = billing.to_cents(value)
    assert result == cents and type(result) is int


@pytest.mark.parametrize("value", [
    "", "  ", "abc", "1,50", "$5", "-1", "-0.01", "0.001", "1.005", 0.001,
    "NaN", "Infinity", "1e30", None, True, [], {},
])
def test_money_that_is_not_an_exact_amount_is_refused(value):
    with pytest.raises(ValueError):
        billing.to_cents(value)


@pytest.mark.parametrize("cents, text", [
    (0, "0.00"), (1, "0.01"), (10, "0.10"), (115, "1.15"), (4900, "49.00"), (100000001, "1000000.01"),
])
def test_cents_are_written_with_two_decimals(cents, text):
    assert billing.from_cents(cents) == text


# Page shell

def test_page_has_the_product_name_logo_and_sidebar(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Billing and Usage" in response.text
    tags = [tag for tag, _ in Tags(response.text).found]
    assert "svg" in tags and "nav" in tags and "main" in tags


def test_page_fits_a_phone(client):
    metas = [a for tag, a in Tags(client.get("/").text).found if tag == "meta"]
    assert any(a.get("name") == "viewport" and "width=device-width" in a.get("content", "") for a in metas)


def test_page_loads_only_its_own_files_by_relative_address(client):
    found = Tags(client.get("/").text).found
    addresses = [a[key] for _, a in found for key in ("href", "src", "action") if a.get(key)]
    assert "static/style.css" in addresses and "static/app.js" in addresses
    for address in addresses:
        assert not address.startswith("/") and "://" not in address, address
    for address in addresses:
        if not address.startswith("#"):
            assert client.get(f"/{address}").status_code == 200, address


@pytest.mark.parametrize("address", ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"])
def test_there_are_no_documentation_pages(client, address):
    assert client.get(address).status_code == 404


def test_long_names_cannot_widen_a_phone_screen(client):
    """A choice list is as wide as its longest name, and a long word does not wrap, unless told to."""
    style = client.get("/static/style.css").text

    def rule(selector):
        return re.search(rf"^{selector} \{{([^}}]*)\}}", style, re.MULTILINE).group(1)

    assert "max-width: 100%" in rule("select") and "min-width: 0" in rule("select")
    assert "overflow-wrap: anywhere" in rule("body")


def test_every_table_row_is_built_by_the_shared_helper():
    builders = [script.name for script in sorted((FOLDER / "static").glob("*.js"))
                if 'createElement("tr")' in script.read_text()]
    assert builders == ["app.js"]


def test_styles_and_scripts_use_nothing_from_outside(client):
    style = client.get("/static/style.css").text
    assert "@import" not in style and "://" not in style
    script = client.get("/static/app.js").text
    assert not re.search(r"""["'`]/""", script)
    assert "https://" not in script
