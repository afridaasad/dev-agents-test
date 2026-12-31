"""Chunk 2, requirement 1: an owner creates an account, signs in and signs out.
Passwords are never shown or stored as plain text."""
import hashlib
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

import app as application
import db

EMAIL = "owner@example.com"
PASSWORD = "correct horse 42"
ACCOUNT = {"email": EMAIL, "password": PASSWORD}


@pytest.fixture
def client(schema):
    with TestClient(application.app) as client:
        yield client


def browser(**options):
    """Another visitor with their own cookies. The tables already exist."""
    return TestClient(application.app, **options)


def sign_up(client, email=EMAIL, password=PASSWORD):
    return client.post("/api/signup", json={"email": email, "password": password})


def sign_in(client, email=EMAIL, password=PASSWORD):
    return client.post("/api/signin", json={"email": email, "password": password})


def sign_out(client):
    return client.post("/api/signout", json={})


def rows(table):
    """Every stored row as one piece of text each."""
    with db.connect() as connection:
        return [row[0] for row in connection.execute(f"SELECT t::text FROM {table} t").fetchall()]


def assert_plain_message(response):
    message = response.json()["detail"]
    assert isinstance(message, str) and message


def assert_signed_out(client):
    response = client.get("/api/me")
    assert response.status_code == 401
    assert_plain_message(response)


# The full cycle

def test_owner_signs_up_signs_out_and_signs_in_again(client):
    assert_signed_out(client)

    created = sign_up(client)
    assert created.status_code == 201
    me = client.get("/api/me")
    assert me.status_code == 200
    assert me.json()["email"] == EMAIL and me.json()["role"] == "owner"

    assert sign_out(client).status_code == 200
    assert not client.cookies
    assert_signed_out(client)

    assert sign_in(client).status_code == 200
    assert client.get("/api/me").json()["email"] == EMAIL


def test_email_is_not_case_or_space_sensitive(client):
    sign_up(client, email="  Owner@Example.com ")
    visitor = browser()
    assert sign_in(visitor, email="OWNER@example.COM").status_code == 200
    assert visitor.get("/api/me").json()["email"] == EMAIL


def test_each_owner_sees_only_their_own_account(client):
    other = browser()
    sign_up(client)
    sign_up(other, email="second@example.com")
    assert client.get("/api/me").json()["email"] == EMAIL
    assert other.get("/api/me").json()["email"] == "second@example.com"


# Refused

def test_wrong_password_and_unknown_email_are_refused_alike(client):
    sign_up(client)
    visitor = browser()
    wrong = sign_in(visitor, password=PASSWORD + "x")
    unknown = sign_in(visitor, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert_plain_message(wrong)
    assert wrong.json() == unknown.json()
    assert not visitor.cookies
    assert_signed_out(visitor)


def test_an_email_can_have_only_one_account(client):
    sign_up(client)
    visitor = browser()
    again = sign_up(visitor, email=EMAIL.upper(), password="another password")
    assert again.status_code == 409
    assert_plain_message(again)
    assert not visitor.cookies
    assert len(rows("users")) == 1
    assert sign_in(visitor, password="another password").status_code == 401
    assert sign_in(visitor).status_code == 200


@pytest.mark.parametrize("body", [
    {},
    {"email": EMAIL},
    {"password": PASSWORD},
    {"email": "", "password": PASSWORD},
    {"email": "not-an-email", "password": PASSWORD},
    {"email": "a b@example.com", "password": PASSWORD},
    {"email": "a" * 250 + "@example.com", "password": PASSWORD},
    {"email": EMAIL, "password": ""},
    {"email": EMAIL, "password": 12345678},
    {"email": None, "password": PASSWORD},
    [EMAIL, PASSWORD],
])
def test_bad_sign_up_is_refused_in_plain_words(client, body):
    response = client.post("/api/signup", json=body)
    assert response.status_code == 400
    assert_plain_message(response)
    assert rows("users") == []


@pytest.mark.parametrize("path", ["/api/signup", "/api/signin"])
def test_a_refusal_never_repeats_the_password(client, path):
    secret = "s3cret-" * 40
    response = client.post(path, json={"email": "not-an-email", "password": secret})
    assert response.status_code in (400, 401)
    assert "s3cret" not in response.text


@pytest.mark.parametrize("path", ["/api/signup", "/api/signin", "/api/signout"])
def test_changing_requests_must_send_json(client, path):
    sign_up(client, email="first@example.com")
    visitor = browser()
    for options in (
        {"data": ACCOUNT},
        {"content": '{"email": "owner@example.com", "password": "correct horse 42"}',
         "headers": {"Content-Type": "text/plain"}},
    ):
        response = visitor.post(path, **options)
        assert response.status_code == 415
        assert_plain_message(response)
    assert not visitor.cookies
    assert len(rows("users")) == 1
    assert client.get("/api/me").status_code == 200


# Limits

@pytest.mark.parametrize("length, status", [(7, 400), (8, 201), (200, 201), (201, 400)])
def test_password_length_limits(client, length, status):
    assert sign_up(client, password="p" * length).status_code == status


# Passwords and sessions as stored

def test_password_is_stored_only_as_a_salted_scrypt_hash(client, monkeypatch):
    real_scrypt = hashlib.scrypt
    calls = []

    def spy(*args, **kwargs):
        calls.append(1)
        return real_scrypt(*args, **kwargs)

    monkeypatch.setattr(hashlib, "scrypt", spy)
    sign_up(client)
    sign_up(browser(), email="second@example.com")
    assert len(calls) == 2

    with db.connect() as connection:
        hashes = [row[0] for row in connection.execute("SELECT password_hash FROM users").fetchall()]
    assert len(set(hashes)) == 2  # same password, different salt
    for stored in rows("users") + rows("sessions"):
        assert PASSWORD not in stored
        assert PASSWORD.encode().hex() not in stored


def test_password_is_never_sent_back(client):
    with db.connect() as connection:
        assert connection.execute("SELECT count(*) FROM users").fetchone()[0] == 0
    responses = [sign_up(client), client.get("/api/me"), sign_out(client), sign_in(client)]
    with db.connect() as connection:
        stored = connection.execute("SELECT password_hash FROM users").fetchone()[0]
    for response in responses:
        assert PASSWORD not in response.text and str(stored) not in response.text
        assert "password" not in response.text.lower()


def test_session_token_is_stored_only_as_a_hash(client):
    sign_up(client)
    [token] = [cookie.value for cookie in client.cookies.jar]
    assert len(token) >= 32
    stored = rows("sessions")
    assert len(stored) == 1
    assert token not in stored[0]


# Signed-out sessions

def test_a_signed_out_session_is_rejected_even_if_the_cookie_is_kept(client):
    sign_up(client)
    [cookie] = list(client.cookies.jar)
    kept = browser(cookies={cookie.name: cookie.value})
    assert kept.get("/api/me").status_code == 200

    sign_out(client)
    assert_signed_out(kept)


def test_signing_out_leaves_other_devices_signed_in(client):
    sign_up(client)
    phone = browser()
    sign_in(phone)
    sign_out(client)
    assert phone.get("/api/me").status_code == 200


def test_a_made_up_session_is_rejected(client):
    sign_up(client)
    [cookie] = list(client.cookies.jar)
    assert_signed_out(browser(cookies={cookie.name: "made-up-token"}))


# Cookie

@pytest.mark.parametrize("address, secure", [("http://testserver", False), ("https://testserver", True)])
def test_cookie_is_safe_and_works_on_http_and_https(client, address, secure):
    sign_up(client)
    visitor = browser(base_url=address)
    response = sign_in(visitor)
    parts = [part.strip().lower() for part in response.headers["set-cookie"].split(";")]
    assert "httponly" in parts
    assert "samesite=lax" in parts
    assert ("secure" in parts) is secure
    assert visitor.get("/api/me").status_code == 200


# Screens

class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.inputs, self.words = [], []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            self.inputs.append(dict(attrs))

    def handle_data(self, data):
        self.words.append(data.strip())


def test_page_has_the_sign_in_sign_up_and_sign_out_controls(client):
    page = Page(client.get("/").text)
    for words in ("Email", "Password", "Sign in", "Create account", "Sign out"):
        assert words in page.words, words
    passwords = [field for field in page.inputs if "password" in field.get("autocomplete", "")]
    assert passwords
    assert all(field.get("type") == "password" for field in passwords)
