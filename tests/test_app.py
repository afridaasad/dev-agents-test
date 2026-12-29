import re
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


@pytest.mark.parametrize("saved, again", [
    ("a@x.com", "a@x.com"),
    ("a@x.com", "A@x.com"),
    ("A@x.com", "a@x.com"),
    ("a@x.com", "  A@X.COM  "),  # surrounding spaces
    ("é@x.com", "É@x.com"),  # capitals outside A-Z
])
def test_refuses_email_that_already_exists(client, saved, again):
    assert client.post("/vendors", json={"name": "Acme", "email": saved}).status_code == 201
    before = client.get("/vendors").json()
    response = client.post("/vendors", json={"name": "Other", "email": again})
    assert response.status_code == 409
    assert response.json() == {"error": "This email already exists"}
    assert client.get("/vendors").json() == before


def test_saves_new_email_as_typed(client):
    assert client.post("/vendors", json={"name": "Acme", "email": "a@x.com"}).status_code == 201
    assert client.post("/vendors", json={"name": "Bolt", "email": "New.Person@X.com"}).status_code == 201
    assert [v["email"] for v in client.get("/vendors").json()] == ["a@x.com", "New.Person@X.com"]


def test_page_shows_server_error_in_alert_line(client):
    # Source check only: there is no browser test tool, so the message on screen needs a UI check.
    tags = Tags(client.get("/").text).found
    assert [t.get("id") for t in tags if t.get("role") == "alert"] == ["message"]
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    assert re.search(r"""\bmessage\s*=\s*document\.getElementById\(\s*["'`]message["'`]\s*\)""", script)
    assert re.search(r"\bmessage\.textContent\s*=[^;]*\(\s*await\s+response\.json\(\)\s*\)\.error\b", script)


def test_page_list_line_shows_name_email_and_trade(client):
    # Source check only: there is no browser test tool, so the line on screen needs a UI check.
    tags = Tags(client.get("/").text).found
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    assert re.search(r"\bitem\.textContent\s*=\s*`\$\{v\.name\} \| \$\{v\.email\} \| \$\{v\.trade\}`", script)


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
