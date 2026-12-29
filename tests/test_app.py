import os
import re
import sqlite3
from contextlib import closing
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

from app import app


class Tags(HTMLParser):
    """Collects each start tag with its attributes and the text that follows it."""

    def __init__(self, html):
        super().__init__()
        self.found = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.found.append({"tag": tag, "text": "", **dict(attrs)})

    def handle_data(self, data):
        if self.found:
            self.found[-1]["text"] += data.strip()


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


def test_old_database_vendors_get_an_empty_phone(client):
    with closing(sqlite3.connect(os.environ["VENDOR_DB"])) as conn, conn:  # the table as it was before phone
        conn.execute("CREATE TABLE vendors (id INTEGER PRIMARY KEY, name TEXT, email TEXT, trade TEXT)")
        conn.execute("INSERT INTO vendors (name, email, trade) VALUES ('Old Co', 'old@x.com', 'Roofing')")
    old = {"id": 1, "name": "Old Co", "email": "old@x.com", "trade": "Roofing", "phone": ""}
    assert client.get("/vendors").json() == [old]
    assert client.post("/vendors", json={"name": "New Co", "email": "new@x.com"}).status_code == 201
    response = client.get("/vendors")  # opens the database again, with the column already there
    assert response.status_code == 200
    assert response.json() == [old, {"id": 2, "name": "New Co", "email": "new@x.com", "trade": "", "phone": ""}]


def test_phone_is_trimmed_saved_and_returned(client):
    body = {"name": "Acme", "email": "a@x.com", "trade": "Roofing", "phone": "  (555) 010-2000 ext. 7  "}
    saved = {"id": 1, "name": "Acme", "email": "a@x.com", "trade": "Roofing", "phone": "(555) 010-2000 ext. 7"}
    response = client.post("/vendors", json=body)
    assert response.status_code == 201
    assert response.json() == saved
    assert client.get("/vendors").json() == [saved]


@pytest.mark.parametrize("phone", [{}, {"phone": None}, {"phone": ""}, {"phone": "   "}])
def test_missing_null_or_blank_phone_is_saved_as_empty_text(client, phone):
    response = client.post("/vendors", json={"name": "Acme", "email": "a@x.com", **phone})
    assert response.status_code == 201
    assert response.json()["phone"] == ""
    assert [v["phone"] for v in client.get("/vendors").json()] == [""]


def test_page_has_phone_box_after_trade_and_lists_phone(client):
    # Source check only: saving, showing and clearing the boxes need a UI check.
    tags = Tags(client.get("/").text).found
    boxes = [t for t in tags if t["tag"] == "input"]
    assert [t.get("name") for t in boxes] == ["name", "email", "trade", "phone"]
    assert boxes[-1].get("placeholder") == "Phone (optional)"
    assert "required" not in boxes[-1]
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    assert "`${v.name} | ${v.email} | ${v.trade} | ${v.phone}`" in script


def test_health_has_commit(client):
    assert "commit" in client.get("/health").json()


@pytest.mark.parametrize("a, b, body", [("2", "2", '{"result":4}'), ("0.1", "0.2", '{"result":0.3}')])
def test_add_returns_rounded_sum(client, a, b, body):
    response = client.get("/add", params={"a": a, "b": b})
    assert response.status_code == 200 and response.text == body  # text, so 4.0 does not pass as 4


@pytest.mark.parametrize("params", [
    {}, {"b": "2"}, {"a": "2"},  # missing
    {"a": "", "b": "2"}, {"a": "x", "b": "2"}, {"a": "2", "b": "x"},  # not a number
    {"a": "nan", "b": "2"}, {"a": "2", "b": "nan"},
    {"a": "inf", "b": "2"}, {"a": "2", "b": "-inf"},
    {"a": "1e400", "b": "2"}, {"a": "2", "b": "1e400"},  # too large
    {"a": "1e308", "b": "1e308"}, {"a": "-1e308", "b": "-1e308"},  # sum overflows
])
def test_add_rejects_bad_input(client, params):
    response = client.get("/add", params=params)
    assert response.status_code == 400
    assert response.json() == {"error": "a and b must be numbers"}


@pytest.mark.parametrize("a, b, result", [("-1.5", "0.25", -1.25), ("-2", "-3", -5), ("2.5", "-0.5", 2)])
def test_add_accepts_decimals_and_negatives(client, a, b, result):
    response = client.get("/add", params={"a": a, "b": b})
    assert response.status_code == 200 and response.json() == {"result": result}


@pytest.mark.parametrize("a, b, body", [
    ("2", "3", '{"result":6}'),
    ("0.1", "0.2", '{"result":0.02}'),  # rounded to 10 places
    ("-1.5", "2", '{"result":-3}'),
    ("2.5", "0.5", '{"result":1.25}'),
])
def test_multiply_returns_rounded_product(client, a, b, body):
    response = client.get("/multiply", params={"a": a, "b": b})
    assert response.status_code == 200 and response.text == body  # text, so 6.0 does not pass as 6


@pytest.mark.parametrize("params", [
    {}, {"b": "2"}, {"a": "2"},  # missing
    {"a": "", "b": "2"}, {"a": "2", "b": ""},  # empty
    {"a": "x", "b": "2"}, {"a": "2", "b": "x"},  # not a number
    {"a": "nan", "b": "2"}, {"a": "2", "b": "nan"},
    {"a": "inf", "b": "2"}, {"a": "2", "b": "inf"},
    {"a": "-inf", "b": "2"}, {"a": "2", "b": "-inf"},
    {"a": "1e400", "b": "2"}, {"a": "2", "b": "1e400"},  # too large
    {"a": "1e308", "b": "10"},  # product overflows
])
def test_multiply_rejects_bad_input(client, params):
    response = client.get("/multiply", params=params)
    assert response.status_code == 400
    assert response.text == '{"error":"a and b must be numbers"}'


def test_calculator_page_has_boxes_button_and_result_line(client):
    response = client.get("/calculator")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    tags = Tags(response.text).found
    assert [t.get("type") for t in tags if t["tag"] == "input"] == ["number", "number"]
    buttons = [t for t in tags if t["tag"] == "button"]
    assert [t["text"] for t in buttons] == ["Add", "Multiply", "New"]  # Add first, so Enter still adds
    assert [t.get("value") for t in buttons] == ["add", "multiply", None]
    assert [t.get("type", "submit") for t in buttons] == ["submit", "submit", "reset"]
    form = re.search(r"<form\b.*?</form>", response.text, re.DOTALL).group()
    assert [t["text"] for t in Tags(form).found if t["tag"] == "button"] == ["Add", "Multiply", "New"]  # reset needs the form
    assert len([t for t in tags if t.get("id") == "result"]) == 1


def test_calculator_page_script_clears_result_on_reset(client):
    # Source check only: clearing the boxes and ignoring a late answer need a UI check.
    tags = Tags(client.get("/calculator").text).found
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    # The clearing must be inside the reset handler: the submit handler also empties the result.
    assert re.search(
        r"""(?:\bonreset\s*=|addEventListener\(\s*["'`]reset["'`]\s*,)"""
        r"""[^{};]*(?:\{[^{}]*?)?result\.textContent\s*=\s*(["'`])\1""",
        script,
    )


def test_calculator_page_script_calls_add_or_multiply_and_has_both_messages(client):
    # Source check only: there is no browser test tool, so the clicks themselves need a UI check.
    tags = Tags(client.get("/calculator").text).found
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    assert "event.submitter" in script
    assert re.search(r"""["'`]add["'`]""", script)  # fallback when there is no submitter
    assert re.search(r"fetch\(\s*`\$\{[^}]+\}\?", script)  # relative URL: starts with the operation
    assert "URLSearchParams" in script
    assert "Result: " in script and "Enter two numbers" in script
