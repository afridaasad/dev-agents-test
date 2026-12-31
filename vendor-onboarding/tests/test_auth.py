"""Sign up, sign in, sign out and role checks.

Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
import secrets
import uuid

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

import app as app_module
import auth
import db

COOKIE = "vendor_onboarding_session"
HEADERS = {"X-Requested-With": "vendor-onboarding"}  # required on every write
# Made afresh on every run, so that none is written in the code.
PASSWORD = secrets.token_urlsafe(12)
OTHER_PASSWORD = secrets.token_urlsafe(12)


@pytest.fixture
def domain():
    """An email domain for one test; its companies are deleted afterwards."""
    domain = f"{uuid.uuid4().hex}.test"
    yield domain
    with db.connect() as conn:  # users, sessions and vendors go with the company
        conn.execute("DELETE FROM companies WHERE id IN (SELECT company_id FROM users WHERE lower(email) LIKE %s)",
                     (f"%@{domain}",))


@pytest.fixture
def new_client():
    """Makes separate browsers, each with its own cookies."""
    clients = []

    def make(base_url="http://testserver"):
        client = TestClient(app_module.app, base_url=base_url, headers=HEADERS, raise_server_exceptions=False)
        client.__enter__()  # runs start-up
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(new_client):
    return new_client()


@pytest.fixture
def add_route():
    """Adds a route for one test only, then removes it."""
    routes = app_module.app.router.routes
    before = list(routes)
    yield app_module.app.add_api_route
    routes[:] = before


def details(domain, **changes):
    return {"company_name": "Acme Build", "name": "Ada Admin", "email": f"ada@{domain}",
            "password": PASSWORD, **changes}


def sign_up(client, domain, **changes):
    response = client.post("/api/auth/signup", json=details(domain, **changes))
    assert response.status_code == 201, response.text
    return response.json()


def sign_in(client, email, password=PASSWORD, **more):
    return client.post("/api/auth/signin", json={"email": email, "password": password, **more})


def add_user(company_id, email, role, password=PASSWORD):
    """A reviewer or vendor login, put straight into the database."""
    with db.connect() as conn:
        vendor_id = None
        if role == "vendor":
            vendor_id = conn.execute(
                "INSERT INTO vendors (company_id, company_name, contact_name, email, phone, trade)"
                " VALUES (%s, 'Pipes Ltd', 'Vic', %s, '555', 'Plumbing') RETURNING id",
                (company_id, email)).fetchone()["id"]
        return conn.execute(
            "INSERT INTO users (company_id, vendor_id, name, email, role, password_hash)"
            " VALUES (%s, %s, 'Sam', %s, %s, %s) RETURNING id",
            (company_id, vendor_id, email, role, password and auth.hash_password(password))).fetchone()["id"]


def stored_users(domain):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM users WHERE lower(email) LIKE %s ORDER BY id",
                            (f"%@{domain}",)).fetchall()


# Sign up

def test_sign_up_creates_a_company_and_its_first_admin_and_signs_in(client, domain):
    body = sign_up(client, domain)
    assert body["name"] == "Ada Admin"
    assert body["email"] == f"ada@{domain}"
    assert body["role"] == "admin"
    assert body["company"]["name"] == "Acme Build"
    assert client.get("/api/auth/me").json() == body
    [user] = stored_users(domain)
    assert (user["company_id"], user["role"]) == (body["company"]["id"], "admin")


def test_sign_up_trims_spaces(client, domain):
    body = sign_up(client, domain, company_name="  Acme Build ", name=" Ada ", email=f"  ada@{domain} ")
    assert (body["company"]["name"], body["name"], body["email"]) == ("Acme Build", "Ada", f"ada@{domain}")


@pytest.mark.parametrize("field, value", [
    ("company_name", ""), ("company_name", "   "), ("name", ""), ("email", ""),
    ("email", "no-at-sign"), ("email", "a@b"), ("password", ""), ("password", "x" * 7),
])
def test_sign_up_refuses_bad_details_beside_the_field_and_saves_nothing(client, domain, field, value):
    response = client.post("/api/auth/signup", json=details(domain, **{field: value}))
    assert response.status_code == 400
    assert response.json()["error"]
    assert list(response.json()["fields"]) == [field]
    assert stored_users(domain) == []
    assert COOKIE not in client.cookies


def test_password_of_exactly_8_characters_is_accepted(client, domain):
    sign_up(client, domain, password="x" * 8)


def test_the_same_email_can_sign_up_a_second_company(new_client, domain):
    first = sign_up(new_client(), domain)
    second = sign_up(new_client(), domain, company_name="Other Build")
    assert first["company"]["id"] != second["company"]["id"]


# Stored secrets

def test_passwords_are_stored_hashed_with_their_own_salt(new_client, domain):
    sign_up(new_client(), domain)
    sign_up(new_client(), domain, email=f"bea@{domain}")
    hashes = [user["password_hash"] for user in stored_users(domain)]
    assert all(value and PASSWORD not in value for value in hashes)
    assert hashes[0] != hashes[1]


def test_the_session_token_is_stored_hashed(client, domain):
    sign_up(client, domain)
    token = client.cookies[COOKIE]
    [user] = stored_users(domain)
    with db.connect() as conn:
        [session] = conn.execute("SELECT token_hash FROM sessions WHERE user_id = %s", (user["id"],)).fetchall()
    assert session["token_hash"] != token


# Sign in

def test_sign_in_with_the_right_password(new_client, domain):
    created = sign_up(new_client(), domain)
    client = new_client()
    response = sign_in(client, f"  ADA@{domain.upper()} ")  # case and spaces do not matter
    assert response.status_code == 200
    assert response.json() == created
    assert client.get("/api/auth/me").json() == created


def test_wrong_password_and_unknown_email_get_the_same_refusal(new_client, domain):
    sign_up(new_client(), domain)
    client = new_client()
    wrong = sign_in(client, f"ada@{domain}", OTHER_PASSWORD)
    unknown = sign_in(client, f"nobody@{domain}")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]
    assert COOKIE not in client.cookies


def test_a_login_without_a_password_yet_cannot_sign_in(new_client, domain):
    company = sign_up(new_client(), domain)["company"]
    add_user(company["id"], f"new@{domain}", "reviewer", password=None)
    assert sign_in(new_client(), f"new@{domain}").status_code == 401


def test_a_removed_login_cannot_sign_in_or_keep_its_session(new_client, domain):
    client = new_client()
    sign_up(client, domain)
    with db.connect() as conn:
        conn.execute("UPDATE users SET removed_at = now() WHERE email = %s", (f"ada@{domain}",))
    assert client.get("/api/auth/me").status_code == 401
    assert sign_in(new_client(), f"ada@{domain}").status_code == 401


def test_sign_in_asks_which_company_when_the_password_fits_more_than_one(new_client, domain):
    first = sign_up(new_client(), domain)["company"]
    second = sign_up(new_client(), domain, company_name="Other Build")["company"]
    client = new_client()

    response = sign_in(client, f"ada@{domain}")
    assert response.status_code == 409
    assert response.json()["error"]
    assert sorted(response.json()["companies"], key=lambda c: c["id"]) == [first, second]
    assert COOKIE not in client.cookies

    response = sign_in(client, f"ada@{domain}", company_id=second["id"])
    assert response.status_code == 200
    assert response.json()["company"] == second


def test_sign_in_picks_the_only_company_the_password_fits(new_client, domain):
    first = sign_up(new_client(), domain)["company"]
    sign_up(new_client(), domain, company_name="Other Build", password=OTHER_PASSWORD)
    assert sign_in(new_client(), f"ada@{domain}").json()["company"] == first


def test_choosing_a_company_does_not_skip_the_password(new_client, domain):
    sign_up(new_client(), domain)
    other = sign_up(new_client(), domain, company_name="Other Build", password=OTHER_PASSWORD)["company"]
    assert sign_in(new_client(), f"ada@{domain}", company_id=other["id"]).status_code == 401


# Sign out and signed-out requests

def test_sign_out_ends_the_session_on_the_server(new_client, domain):
    client = new_client()
    sign_up(client, domain)
    token = client.cookies[COOKIE]

    assert client.post("/api/auth/signout").status_code == 200
    assert COOKIE not in client.cookies
    assert client.get("/api/auth/me").status_code == 401

    replay = new_client()
    replay.cookies.set(COOKIE, token)
    assert replay.get("/api/auth/me").status_code == 401


def test_sign_out_leaves_other_sign_ins_alone(new_client, domain):
    first, second = new_client(), new_client()
    sign_up(first, domain)
    sign_in(second, f"ada@{domain}")
    first.post("/api/auth/signout")
    assert second.get("/api/auth/me").status_code == 200


@pytest.mark.parametrize("token", [None, "made-up-token"])
def test_signed_out_requests_are_refused(client, token):
    if token:
        client.cookies.set(COOKIE, token)
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]


def test_an_expired_session_is_refused(client, domain):
    sign_up(client, domain)
    [user] = stored_users(domain)
    with db.connect() as conn:
        conn.execute("UPDATE sessions SET expires_at = now() - interval '1 second' WHERE user_id = %s",
                     (user["id"],))
    assert client.get("/api/auth/me").status_code == 401


# Cookie and forged requests

@pytest.mark.parametrize("base_url, secure", [("http://testserver", False), ("https://testserver", True)])
def test_session_cookie_settings(new_client, domain, base_url, secure):
    response = new_client(base_url).post("/api/auth/signup", json=details(domain))
    parts = [part.strip().lower() for part in response.headers["set-cookie"].split(";")]
    assert parts[0].startswith(COOKIE + "=")
    assert {"httponly", "samesite=lax", "path=/"} <= set(parts)
    assert ("secure" in parts) is secure


@pytest.mark.parametrize("path", ["/api/auth/signup", "/api/auth/signin", "/api/auth/signout"])
def test_writes_without_the_app_header_are_refused(client, domain, path):
    del client.headers["X-Requested-With"]
    response = client.post(path, json=details(domain))
    assert response.status_code == 403
    assert response.json()["error"]
    assert stored_users(domain) == []


# Role and company checks, on routes that exist only for these tests

@pytest.mark.parametrize("role, admin_only, staff", [
    ("admin", 200, 200), ("reviewer", 403, 200), ("vendor", 403, 403), (None, 401, 401),
])
def test_role_is_checked_on_the_server(new_client, add_route, domain, role, admin_only, staff):
    def reply(user=Depends(auth.require("admin"))):
        return {}

    def staff_reply(user=Depends(auth.require("admin", "reviewer"))):
        return {}

    add_route("/test-admin", reply)
    add_route("/test-staff", staff_reply)
    owner, client = new_client(), new_client()
    company = sign_up(owner, domain)["company"]
    if role == "admin":
        client = owner
    elif role:
        add_user(company["id"], f"sam@{domain}", role)
        assert sign_in(client, f"sam@{domain}").status_code == 200

    for path, expected in [("/test-admin", admin_only), ("/test-staff", staff)]:
        response = client.get(path)
        assert response.status_code == expected
        if expected != 200:
            assert response.json()["error"]


def test_each_session_carries_only_its_own_company(new_client, add_route, domain):
    def whose(user=Depends(auth.require("admin"))):
        return {"company_id": user["company_id"]}

    add_route("/test-company", whose)
    first, second = new_client(), new_client()
    first_company = sign_up(first, domain)["company"]["id"]
    second_company = sign_up(second, domain, email=f"bea@{domain}")["company"]["id"]
    assert first.get("/test-company").json() == {"company_id": first_company}
    assert second.get("/test-company").json() == {"company_id": second_company}
