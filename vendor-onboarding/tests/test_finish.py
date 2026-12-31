"""Phone and keyboard finish, and the app guide.

Checks the files. How the pages look and behave on a phone and by keyboard is checked by hand and by QA.
"""
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

import auth
import dashboard
import documents
import portal
import team
import vendors

HERE = Path(__file__).parent.parent
HTML = (HERE / "static" / "index.html").read_text(encoding="utf-8")
# Line breaks in the guide must not split a name.
GUIDE = " ".join((HERE / "APP_GUIDE.md").read_text(encoding="utf-8").split())
ROUTERS = [auth.router, team.router, vendors.router, portal.router, portal.profile_router, documents.router,
           dashboard.router]
# Buttons and fields that the scripts make, so they are not in the page as served.
MADE_BY_SCRIPTS = ["Approve", "Reject", "Reason for rejecting (the vendor sees it)", "Save role",
                   "Reset password link", "Remove", "Role"]


class Names(HTMLParser):
    """The text of every button and label, the form controls, and which of them sit inside a label."""

    def __init__(self, text):
        super().__init__()
        self.buttons, self.labels, self.controls, self.tags = [], {}, [], []
        self._open = None  # (tag, attributes, text so far)
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag in ("button", "label"):
            self._open = (tag, attrs, [])
        elif tag in ("input", "select", "textarea") and attrs.get("type") != "hidden":
            self.controls.append((attrs, bool(self._open and self._open[0] == "label")))

    def handle_data(self, data):
        if self._open:
            self._open[2].append(data)

    def handle_endtag(self, tag):
        if self._open and self._open[0] == tag:
            _, attrs, parts = self._open
            text = " ".join("".join(parts).split())
            if tag == "button":
                self.buttons.append(text)
            else:
                self.labels[attrs.get("for")] = text
            self._open = None


PAGE = Names(HTML)


# The app guide

def test_every_request_the_app_answers_is_in_the_guide():
    def shape(method, path):
        return method + " " + re.sub(r"\{[^}]*\}", "{}", path.strip("/").rstrip("."))

    described = {shape(*found) for found in re.findall(r"\b(GET|POST) (api/[\w./{}-]*|health)", GUIDE)}
    answered = {shape(method, route.path) for router in ROUTERS for route in router.routes
                for method in route.methods}
    assert answered
    assert sorted(answered - described) == []


def test_every_page_address_is_in_the_guide():
    names = [attrs["id"].removeprefix("view-") for tag, attrs in PAGE.tags
             if tag == "section" and attrs.get("id", "").startswith("view-")]
    assert names
    assert [name for name in names if f"#/{name}" not in GUIDE] == []


def test_every_button_and_field_name_is_in_the_guide():
    trades = [key for key in PAGE.labels if key and key.startswith("profile-trade-")]
    fields = [text for key, text in PAGE.labels.items() if key not in trades]
    names = set(PAGE.buttons) | set(fields) | set(MADE_BY_SCRIPTS)
    assert sorted(name for name in names if f'"{name}"' not in GUIDE) == []
    assert [PAGE.labels[key] for key in trades if PAGE.labels[key] not in GUIDE] == []


def test_the_guide_describes_a_finished_app():
    assert "being built" not in GUIDE


# Labels, keyboard and states

def test_every_form_field_has_a_label():
    assert PAGE.controls
    unlabelled = [attrs.get("id") or attrs.get("name") for attrs, wrapped in PAGE.controls
                  if not wrapped and not PAGE.labels.get(attrs.get("id"))]
    assert unlabelled == []


def test_the_keyboard_order_is_the_reading_order():
    assert [attrs["tabindex"] for _, attrs in PAGE.tags if attrs.get("tabindex") not in (None, "0", "-1")] == []
    headings = [attrs for tag, attrs in PAGE.tags if tag == "h1"]
    assert headings and all(attrs.get("tabindex") == "-1" for attrs in headings)  # focus moves here on a new page


@pytest.mark.parametrize("name", ["dashboard", "vendor-list", "vendor", "review", "team", "portal", "invite"])
def test_every_page_that_loads_something_has_loading_and_error_states(name):
    ids = {attrs.get("id") for _, attrs in PAGE.tags}
    assert {f"{name}-loading", f"{name}-error", f"{name}-retry"} <= ids


# What two pages show or do the same way is written once, in shared.js

@pytest.mark.parametrize("text, users", [
    ("clipboard.writeText", ("team", "vendors")),
    ("Link copied.", ("team", "vendors")),
    ("Earlier version", ("portal", "vendors")),
    ('"Reason: "', ("portal", "vendors")),
    (", uploaded ", ("portal", "vendors", "review")),
    ("Signed safety form", ()),
    ("signed safety form", ("portal", "vendors", "review")),
])
def test_shared_screen_code_is_written_once(text, users):
    scripts = {path.stem: path.read_text(encoding="utf-8") for path in (HERE / "static" / "js").glob("*.js")}
    found = [name for name, code in scripts.items() if text in code]
    assert found == (["shared"] if users else [])
    for name in users:
        assert 'from "./shared.js"' in scripts[name]


# Saved actions are confirmed

def test_making_a_password_reset_link_is_confirmed():
    code = (HERE / "static" / "js" / "team.js").read_text(encoding="utf-8")
    action = re.search(r'button\("Reset password link".*?\n  \}\);', code, re.S)
    assert action, "the reset link button is missing"
    assert "app.notify(" in action.group()
