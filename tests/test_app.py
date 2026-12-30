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


def test_vendor_page_sort_button_sits_just_above_the_list(client):
    html = client.get("/").text
    tags = Tags(html).found
    buttons = [t for t in tags if t["tag"] == "button" and t["text"] == "Sort by name"]
    assert [t.get("type") for t in buttons] == ["button"]  # a plain button: pressing it saves nothing
    after = tags[tags.index(buttons[0]) + 1]
    assert (after["tag"], after.get("id")) == ("ul", "list")
    form = re.search(r"<form\b.*?</form>", html, re.DOTALL).group()
    assert "Sort by name" not in form
    assert html.index('id="message"') < html.index("Sort by name")


def test_vendor_page_script_sorts_by_name_only_after_the_click(client):
    # Source check only: there is no browser test tool, so the order on screen needs a UI check.
    tags = Tags(client.get("/").text).found
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    assert re.search(r"\blet\s+sorted\s*=\s*false\b", script)  # added order until the button is pressed
    click = re.search(
        r"""(?:\bonclick\s*=|addEventListener\(\s*["'`]click["'`]\s*,)[^{}]*\{([^{}]*)\}""", script
    )
    assert click, "no click handler"
    assert re.search(r"\bsorted\s*=\s*true\b", click[1]) and "show()" in click[1]
    assert "fetch(" not in click[1] and "load()" not in click[1]  # redraws without a new request
    assert re.search(r"\.name\.localeCompare\(\s*\w+\.name\b", script)  # A to Z by name


def test_vendor_page_sort_ignores_capital_letters(client):
    # Source check only: "apex" above "Brix" on screen needs a UI check.
    tags = Tags(client.get("/").text).found
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    assert re.search(
        r"""\.name\.localeCompare\(\s*\w+\.name\s*,\s*(?:undefined|\[\s*\])\s*,"""
        r"""\s*\{\s*sensitivity\s*:\s*(["'`])accent\1\s*,?\s*\}\s*\)""",
        script,
    )


def block(script, opening):
    """Returns what is inside the braces that follow `opening`, including nested braces."""
    start = re.search(opening + r"[^{]*\{", script).end()
    depth = 1
    for end in range(start, len(script)):
        depth += {"{": 1, "}": -1}.get(script[end], 0)
        if depth == 0:
            return script[start:end]
    raise AssertionError(f"no closing brace after {opening}")


def test_vendor_page_redraws_sorted_after_a_save(client):
    # Source check only: where a newly saved vendor lands on screen needs a UI check.
    tags = Tags(client.get("/").text).found
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    assert "load()" in block(script, r"\.onsubmit\s*=")  # saving fetches the list again
    load = block(script, r"function\s+load\s*\(\s*\)")
    assert "show()" in load and "replaceChildren" not in load  # no drawing that skips the sort
    show = block(script, r"function\s+show\s*\(\s*\)")
    assert re.search(r"\bif\s*\(\s*sorted\s*\)[^;]*\.sort\(", show)
    assert show.index(".sort(") < show.index("replaceChildren")  # sorted before it is drawn
    assert script.count("replaceChildren") == 1


def test_vendor_page_sort_choice_is_forgotten_on_reload(client):
    tags = Tags(client.get("/").text).found
    script = "".join(t["text"] for t in tags if t["tag"] == "script")
    # Off at the start, on after the click, and never set from anything saved earlier.
    assert re.findall(r"\bsorted\s*=(?!=)\s*(\w+)", script) == ["false", "true"]
    assert not re.search(r"localStorage|sessionStorage|indexedDB|cookie|location\b|history\b", script)


def test_vendors_are_still_listed_in_the_order_added(client):
    for name in ["Zenith", "Acme", "Bolt"]:
        client.post("/vendors", json={"name": name, "email": "a@x.com"})
    assert [v["name"] for v in client.get("/vendors").json()] == ["Zenith", "Acme", "Bolt"]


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
