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


def test_vendor_page_button_reads_save_supplier(client):
    response = client.get("/")
    assert response.status_code == 200
    form = re.search(r"<form\b.*?</form>", response.text, re.DOTALL).group()
    buttons = [t for t in Tags(form).found if t["tag"] == "button"]
    assert [(t["text"], t.get("type", "submit")) for t in buttons] == [("Save supplier", "submit")]


def test_vendor_page_has_search_box_above_list(client):
    # Source check only: that it shows, and that Enter in it saves nothing, need a UI check.
    html = client.get("/").text
    tags = Tags(html).found
    boxes = [t for t in tags if t["tag"] == "input" and t.get("type") == "search"]
    assert len(boxes) == 1
    box = boxes[0]
    assert (box.get("id"), box.get("placeholder"), box.get("aria-label")) == ("search", "Search vendors", "Search vendors")
    # Outside the add form, and not tied to it, so Enter in the box never saves a vendor.
    form = re.search(r"<form\b.*?</form>", html, re.DOTALL).group()
    assert not [t for t in Tags(form).found if t.get("type") == "search"]
    assert "form" not in box
    ids = [t.get("id") for t in tags]
    assert ids.index("add") < ids.index("message") < ids.index("search") < ids.index("list")


def test_vendor_page_search_filters_list_by_name_as_you_type(client):
    # Source check only: what typing actually shows and hides needs a UI check.
    tags = Tags(client.get("/").text).found
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    # Typing redraws the list from what is already loaded: the handler is render, not load.
    assert re.search(
        r"""(?:\boninput\s*=|addEventListener\(\s*["'`]input["'`]\s*,)\s*(?:\(\s*\)\s*=>\s*)?render\b""",
        script,
    )
    # Capitals and outer spaces in the typed text do not matter.
    assert re.search(r"\.value(?=(?:\.\w+\(\))*\.trim\(\))(?=(?:\.\w+\(\))*\.toLowerCase\(\))", script)
    # The match is on the lower-cased name and nothing else, so email and trade never match.
    assert re.search(
        r"\.filter\(\s*\(?\s*(\w+)\s*\)?\s*=>\s*\1\.name\.toLowerCase\(\)\.includes\(\s*\w+\s*\)\s*\)",
        script,
    )
    assert [t["text"] for t in tags if t["tag"] == "button"] == ["Save supplier"]  # no search button


def test_vendor_page_cleared_search_redraws_all_loaded_vendors(client):
    # Source check only: deleting the text and the box's clear control need a UI check.
    tags = Tags(client.get("/").text).found
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    # The loaded list is only ever set by loading, so a search never narrows it for good.
    values = re.findall(r"\bvendors\s*=(?!=)\s*([^;\n]+)", script)
    assert len(values) == 2 and values[0] == "[]" and 'fetch("vendors")' in values[1]
    # Each redraw filters that full list and replaces what is on screen with the result.
    shown = re.search(r"\b(\w+)\s*=\s*vendors\.filter\(", script)
    assert shown and re.search(rf"list\.replaceChildren\(\s*\.\.\.{shown[1]}\.map\(", script)


def test_vendor_page_says_when_no_vendor_matches(client):
    # Source check only: when the message appears and disappears, and that it stays away
    # until the vendors have loaded, need a UI check.
    tags = Tags(client.get("/").text).found
    lines = [t for t in tags if t.get("id") == "none"]
    # An empty status line, so a screen reader is told when the message appears.
    assert [(t["tag"], t.get("role"), t["text"]) for t in lines] == [("p", "status", "")]
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    line = re.search(r"""\b(\w+)\s*=\s*document\.getElementById\(\s*["']none["']\s*\)""", script)
    typed = re.search(r"\b(\w+)\s*=\s*search\.value\b", script)
    shown = re.search(r"\b(\w+)\s*=\s*vendors\.filter\(", script)
    assert line and typed and shown
    # Each redraw either writes the message or empties the line.
    message = re.search(
        rf"""\b{line[1]}\.textContent\s*=\s*([^;?]+?)\s*\?\s*(["'`])No vendors found\2\s*:\s*(["'`])\3""",
        script,
    )
    assert message
    condition = message[1]
    # Only with some trimmed text AND nothing to show: not for a match, nor for an empty box.
    assert re.search(rf"\b{typed[1]}\b", condition)
    assert re.search(rf"!\s*{shown[1]}\.length\b|\b{shown[1]}\.length\s*={{2,3}}\s*0\b", condition)
    assert "&&" in condition and "||" not in condition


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
