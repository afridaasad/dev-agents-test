"""Sidebar layout, design system and sign-in screens.

Checks the page and files as served. How they look and behave in a browser is checked by hand and by QA.
Needs DATABASE_URL and DB_SCHEMA. Writes no rows.
"""
import posixpath
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import pytest
from fastapi.testclient import TestClient

import app as app_module

STATIC = Path(__file__).parent.parent / "static"
TYPES = {".css": "text/css", ".js": "javascript"}
# The SVG namespace is a name, not something the browser loads.
OUTSIDE = re.compile(r"""(?:\b(?:https?|wss?):)?//(?!www\.w3\.org/)[\w-]+\.[\w.-]+""", re.I)


@pytest.fixture(scope="module")
def client():
    with TestClient(app_module.app, raise_server_exceptions=False) as client:
        yield client


class Page(HTMLParser):
    """Every tag with its attributes, and which form it sits in."""

    def __init__(self, text):
        super().__init__()
        self.tags = []
        self._form = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = {name: value or "" for name, value in attrs}
        if tag == "form":
            self._form = attrs.get("id")
        self.tags.append((tag, attrs, self._form))

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None

    def all(self, tag):
        return [attrs for name, attrs, _ in self.tags if name == tag]


@pytest.fixture(scope="module")
def page(client):
    response = client.get("/")
    assert response.status_code == 200, "the app must serve its page without a login"
    assert response.headers["content-type"].startswith("text/html")
    return Page(response.text)


def references(path, text):
    """What a served file asks the browser to load or open."""
    if path.endswith(".css"):
        return re.findall(r"""url\(\s*['"]?([^'")]+)""", text) + re.findall(r"""@import\s+['"]([^'"]+)""", text)
    if path.endswith(".js"):
        return re.findall(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)['"]([^'"]+)['"]""", text)
    return [attrs[name] for _, attrs, _ in Page(text).tags for name in ("href", "src", "action", "formaction")
            if name in attrs]


@pytest.fixture(scope="module")
def served(client):
    """The page and every file it leads to, as {path: (response, references)}."""
    found, waiting = {}, ["/"]
    while waiting:
        path = waiting.pop()
        if path in found:
            continue
        response = client.get(path)
        assert response.status_code == 200, f"{path} is linked but not served"
        links = references("/index.html" if path == "/" else path, response.text)
        found[path] = (response, links)
        for link in links:
            if not link.startswith(("#", "data:")) and not urlsplit(link).scheme:
                waiting.append(urlsplit(urljoin(path, link)).path)
    return found


def scripts(served):
    return "\n".join(response.text for path, (response, _) in served.items() if path.endswith(".js"))


def styles(served):
    return "\n".join(response.text for path, (response, _) in served.items() if path.endswith(".css"))


# Served files

def test_the_page_brings_its_own_style_and_script(served):
    for suffix, kind in TYPES.items():
        paths = [path for path in served if path.endswith(suffix)]
        assert paths, f"the page needs a {suffix} file of its own"
        for path in paths:
            assert kind in served[path][0].headers["content-type"]


def test_every_static_file_is_used_by_the_page(served):
    files = {"/static/" + file.relative_to(STATIC).as_posix() for file in STATIC.rglob("*")
             if file.is_file() and file.name != "index.html"}
    assert files
    assert files <= set(served)


def test_every_link_is_relative(served):
    for path, (_, links) in served.items():
        for link in links:
            if link.startswith(("#", "data:")):
                continue
            assert not link.startswith("/") and not urlsplit(link).scheme, f"{link} in {path}"
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path).lstrip("/"), link))
            assert not target.startswith(".."), f"{link} in {path} leaves the app"


def test_scripts_use_no_address_from_the_server_root(served):
    assert scripts(served)
    assert re.findall(r"""['"`]/[\w.-][^'"`\n]*['"`]""", scripts(served)) == []


def test_nothing_comes_from_outside_the_app(served):
    for path, (response, _) in served.items():
        assert OUTSIDE.findall(response.text) == [], path


@pytest.mark.parametrize("path", [
    "/static/nothing.js", "/static/%2e%2e/app.py", "/static/..%2fapp.py", "/static/js/%2e%2e/%2e%2e/db.py",
])
def test_only_the_static_folder_is_served(client, path):
    response = client.get(path)
    assert response.status_code == 404
    assert "import" not in response.text


# Layout and design system

def test_the_page_is_ready_for_phones_and_screen_readers(page):
    assert page.all("html")[0].get("lang")
    viewport = [meta for meta in page.all("meta") if meta.get("name") == "viewport"]
    assert viewport and "width=device-width" in viewport[0]["content"]
    assert "user-scalable=no" not in viewport[0]["content"]
    assert page.all("title")
    assert page.all("main")


def test_the_page_has_a_sidebar(page):
    assert [aside for aside in page.all("aside") if aside.get("id") == "sidebar"]
    assert page.all("nav")


def test_colours_are_set_in_one_place(page, served):
    css = re.sub(r"/\*.*?\*/", "", styles(served), flags=re.S)
    colour = r"#[0-9a-fA-F]{3,8}\b(?![^{}]*\{)|\b(?:rgba?|hsla?)\("
    roots = re.findall(r":root\s*\{[^}]*\}", css)
    assert roots and re.search(r"--[\w-]+\s*:\s*#", roots[0])
    assert re.findall(colour, re.sub(r":root\s*\{[^}]*\}", "", css)) == []
    assert not [attrs for _, attrs, _ in page.tags if "style" in attrs]


def test_the_style_covers_small_screens_focus_and_the_three_states(served):
    css = styles(served)
    assert re.search(r"@media[^{]*max-width", css)
    assert ":focus" in css
    for name in (".loading", ".empty", ".error"):
        assert re.search(re.escape(name) + r"(?![\w])", css), name


def test_the_page_starts_with_a_loading_state_and_has_a_place_for_errors(page):
    by_id = {attrs["id"]: attrs for _, attrs, _ in page.tags if "id" in attrs}
    assert "loading" in by_id and "hidden" not in by_id["loading"]
    assert by_id["page-error"].get("role") == "alert"
    assert page.all("noscript")


# Sign in and sign up

@pytest.mark.parametrize("form, fields", [
    ("signin-form", {"email": "email", "password": "password"}),
    ("signup-form", {"company_name": "text", "name": "text", "email": "email", "password": "password"}),
])
def test_each_field_has_a_label_and_a_place_for_its_error_beside_it(page, form, fields):
    inside = [(tag, attrs) for tag, attrs, owner in page.tags if owner == form]
    assert inside, f"{form} is missing"
    inputs = {attrs.get("name"): attrs for tag, attrs in inside if tag == "input" and attrs.get("type") != "hidden"}
    labelled = {attrs.get("for") for tag, attrs in inside if tag == "label"}
    ids = {attrs.get("id") for _, attrs in inside}
    for name, kind in fields.items():
        assert inputs[name].get("type", "text") == kind
        assert inputs[name]["id"] in labelled
        assert set(inputs[name]["aria-describedby"].split()) <= ids
    assert [attrs for tag, attrs in inside if tag == "button" and attrs.get("type", "submit") == "submit"]


# Team and password links

@pytest.mark.parametrize("form, fields", [
    ("team-form", {"name": ("input", "text"), "email": ("input", "email"), "role": ("select", None)}),
    ("set-password-form", {"password": ("input", "password")}),
])
def test_team_forms_have_labels_and_a_place_for_errors(page, form, fields):
    inside = [(tag, attrs) for tag, attrs, owner in page.tags if owner == form]
    assert inside, f"{form} is missing"
    controls = {attrs.get("name"): (tag, attrs) for tag, attrs in inside if tag in ("input", "select")}
    labelled = {attrs.get("for") for tag, attrs in inside if tag == "label"}
    ids = {attrs.get("id") for _, attrs in inside}
    for name, (tag, kind) in fields.items():
        found, attrs = controls[name]
        assert found == tag
        assert kind is None or attrs.get("type", "text") == kind
        assert attrs["id"] in labelled
        assert set(attrs["aria-describedby"].split()) <= ids


def test_the_team_page_is_in_the_menu(page):
    assert "#/team" in {link.get("href") for link in page.all("a")}


def test_the_scripts_manage_the_team_and_confirm_removal(served):
    code = scripts(served)
    for word in ("set-password", "reset-link", "remove", "confirm"):
        assert word in code, word


def test_clearing_the_company_choice_leaves_other_groups_of_fields_alone(page, served):
    # Signing in or out clears the choice on every form, and the vendor's "Trades" is a fieldset too.
    [owner] = [form for _, attrs, form in page.tags if attrs.get("id") == "signin-companies"]
    assert owner == "signin-form"
    code = served["/static/js/forms.js"][0].text
    for name in ("offerCompanies", "clearCompanies"):
        body = re.search(r"function " + name + r"\(.*?\n\}", code, re.S).group()
        assert 'querySelector("#signin-companies")' in body, name
    assert 'querySelector("fieldset")' not in code


def test_what_the_pages_share_is_written_once(served):
    code = scripts(served)
    for definition in ("function handled(", "function element("):
        assert code.count(definition) == 1, definition
    assert code.count("status === 403") == 1


def test_ids_are_not_repeated(page):
    ids = [attrs["id"] for _, attrs, _ in page.tags if "id" in attrs]
    assert len(ids) == len(set(ids))


def test_sign_in_and_sign_up_link_to_each_other(page):
    assert {"#/signin", "#/signup"} <= {link.get("href") for link in page.all("a")}


def test_the_scripts_call_the_app_the_way_it_accepts(served):
    code = scripts(served)
    for word in ("signin", "signup", "signout", "api/", "X-Requested-With", "vendor-onboarding",
                 "fields", "companies", "company_id"):  # field errors and the choice of company
        assert word in code, word
