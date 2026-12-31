"""Invite links: an Admin makes one for a vendor, it lasts 7 days and works once.

Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
import secrets
from datetime import datetime, timedelta, timezone

import pytest

import auth
import db
from test_auth import (PASSWORD, add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_in, sign_up, stored_users)
from test_pages import Page
from test_team import company, set_password, signed_in  # noqa: F401 (fixture)
from test_vendor_edit import edit, remove, vendor_login
from test_vendors import added, history

PREFIX = "#/invite/"  # relative, because the app is published under a path prefix


def make_link(client, vendor_id):
    return client.post(f"/api/vendors/{vendor_id}/invite-link", json={})


def invite(client, vendor_id):
    """A new invite link's token."""
    response = make_link(client, vendor_id)
    assert response.status_code == 200, response.text
    link = response.json()["link"]
    assert link.startswith(PREFIX), link
    return link[len(PREFIX):]


def check(client, token):
    # The token goes in the body, so it is never in an address that gets logged.
    return client.post("/api/invite/check", json={"token": token})


def accept(client, token, password=PASSWORD):
    return client.post("/api/invite/accept", json={"token": token, "password": password})


def invites_of(vendor_id):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM password_links WHERE vendor_id = %s", (vendor_id,)).fetchall()


def expires_in(vendor_id, seconds):
    with db.connect() as conn:
        conn.execute("UPDATE password_links SET expires_at = now() + make_interval(secs => %s)"
                     " WHERE vendor_id = %s", (seconds, vendor_id))


def logins_of(vendor_id):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM users WHERE vendor_id = %s", (vendor_id,)).fetchall()


def assert_dead(new_client, token):
    """The link is refused both when opened and when used, with a message that says what to do."""
    for response in (check(new_client(), token), accept(new_client(), token, secrets.token_urlsafe(12))):
        assert response.status_code == 400, response.text
        assert "admin" in response.json()["error"].lower()
        assert "Pipes" not in response.text


# A valid link

def test_an_admin_gets_a_link_that_lasts_7_days_and_is_stored_hashed(company, domain):
    admin = company[0]
    vendor = added(admin, domain)

    token = invite(admin, vendor["id"])

    assert len(token) >= 32
    [link] = invites_of(vendor["id"])
    assert (link["kind"], link["user_id"], link["used_at"]) == ("invite", None, None)
    assert link["token_hash"] == auth.hash_token(token) != token
    assert link["expires_at"] - link["created_at"] == timedelta(days=7)


def test_opening_the_link_shows_who_it_is_for_and_does_not_use_it_up(company, new_client, domain):
    admin = company[0]
    vendor = added(admin, domain)
    token = invite(admin, vendor["id"])
    visitor = new_client()

    for _ in range(2):
        response = check(visitor, token)
        assert response.status_code == 200, response.text
        assert response.json() == {"company": "Acme Build", "company_name": "Pipes Ltd",
                                   "contact_name": "Vic Vendor", "email": f"vic@{domain}"}

    assert accept(visitor, token).status_code == 200


def test_using_the_link_gives_the_vendor_a_login(company, new_client, domain):
    admin, _, company_id = company
    vendor = added(admin, domain)
    token = invite(admin, vendor["id"])

    response = accept(new_client(), token)

    assert response.status_code == 200, response.text
    [user] = logins_of(vendor["id"])
    assert (user["company_id"], user["role"], user["email"], user["name"]) == (
        company_id, "vendor", f"vic@{domain}", "Vic Vendor")
    assert user["password_hash"] != PASSWORD
    signed = sign_in(new_client(), f"vic@{domain}", PASSWORD)
    assert signed.status_code == 200, signed.text
    assert signed.json()["role"] == "vendor"


def test_the_login_uses_the_email_as_corrected_after_the_link_was_made(company, new_client, domain):
    admin = company[0]
    vendor = added(admin, domain)
    token = invite(admin, vendor["id"])
    assert edit(admin, domain, vendor["id"], email=f"right@{domain}").status_code == 200

    assert accept(new_client(), token).status_code == 200

    assert sign_in(new_client(), f"right@{domain}", PASSWORD).status_code == 200


def test_making_and_using_a_link_are_recorded_with_who_and_when(company, new_client, domain):
    admin, admin_id, company_id = company
    vendor = added(admin, domain)
    before = datetime.now(timezone.utc) - timedelta(minutes=1)

    token = invite(admin, vendor["id"])
    assert accept(new_client(), token).status_code == 200

    [_, made, used] = history(company_id)
    [user] = logins_of(vendor["id"])
    assert (made["vendor_id"], made["user_id"], made["who"]) == (vendor["id"], admin_id, "Ada Admin")
    assert "invite" in made["what"].lower()
    assert (used["vendor_id"], used["user_id"], used["who"]) == (vendor["id"], user["id"], "Vic Vendor")
    assert "password" in used["what"].lower()
    for entry in (made, used):
        assert token not in entry["what"]
        assert before < entry["at"] < datetime.now(timezone.utc) + timedelta(minutes=1)


# The limits: 7 days, once, replaced

def test_the_link_still_works_just_before_it_expires(company, new_client, domain):
    admin = company[0]
    vendor = added(admin, domain)
    token = invite(admin, vendor["id"])
    expires_in(vendor["id"], 60)

    assert check(new_client(), token).status_code == 200
    assert accept(new_client(), token).status_code == 200


def test_an_expired_link_is_refused(company, new_client, domain):
    admin = company[0]
    vendor = added(admin, domain)
    token = invite(admin, vendor["id"])
    expires_in(vendor["id"], -1)

    assert_dead(new_client, token)
    assert logins_of(vendor["id"]) == []


def test_a_link_works_only_once(company, new_client, domain):
    admin, _, company_id = company
    vendor = added(admin, domain)
    token = invite(admin, vendor["id"])
    assert accept(new_client(), token).status_code == 200
    entries = history(company_id)

    assert_dead(new_client, token)

    assert len(logins_of(vendor["id"])) == 1
    assert sign_in(new_client(), f"vic@{domain}", PASSWORD).status_code == 200
    assert history(company_id) == entries


def test_a_new_link_cancels_the_earlier_one_of_that_vendor_only(company, new_client, domain):
    admin = company[0]
    vendor = added(admin, domain)
    neighbour = added(admin, domain, email=f"other@{domain}")
    neighbours_token = invite(admin, neighbour["id"])
    first = invite(admin, vendor["id"])

    second = invite(admin, vendor["id"])

    assert second != first
    assert_dead(new_client, first)
    assert accept(new_client(), second).status_code == 200
    assert accept(new_client(), neighbours_token).status_code == 200


@pytest.mark.parametrize("token", ["", "not-a-real-token", "x" * 5000, "bad\x00token"])
def test_a_made_up_link_is_refused(new_client, token):
    assert_dead(new_client, token)


@pytest.mark.parametrize("password", ["x" * 7, "x" * 201])
def test_a_bad_password_is_refused_beside_the_field_and_keeps_the_link(company, new_client, domain, password):
    admin = company[0]
    vendor = added(admin, domain)
    token = invite(admin, vendor["id"])

    response = accept(new_client(), token, password)

    assert response.status_code == 400
    assert list(response.json()["fields"]) == ["password"]
    assert logins_of(vendor["id"]) == []
    assert accept(new_client(), token, secrets.token_urlsafe(6)).status_code == 200  # 8 characters


def test_a_removed_vendors_link_stops_working(company, new_client, domain):
    admin = company[0]
    vendor = added(admin, domain)
    token = invite(admin, vendor["id"])
    assert remove(admin, vendor["id"]).status_code == 200

    assert_dead(new_client, token)
    assert logins_of(vendor["id"]) == []


def test_invite_and_password_links_cannot_stand_in_for_each_other(company, new_client, domain):
    admin, admin_id, _ = company
    vendor = added(admin, domain)
    token = invite(admin, vendor["id"])
    reset = admin.post(f"/api/team/{admin_id}/reset-link", json={}).json()["link"].rsplit("/", 1)[1]

    assert set_password(new_client(), token).status_code == 400
    assert accept(new_client(), reset).status_code == 400

    assert accept(new_client(), token).status_code == 200
    assert set_password(new_client(), reset).status_code == 200


# Who may make a link

def test_a_vendor_who_has_a_password_cannot_be_invited_again(company, domain):
    admin, _, company_id = company
    vendor_id, _ = vendor_login(company_id, f"vic@{domain}")

    response = make_link(admin, vendor_id)

    assert response.status_code == 409
    assert "password" in response.json()["error"].lower()
    assert invites_of(vendor_id) == []
    assert history(company_id) == []


@pytest.mark.parametrize("which", ["removed", "unknown", "another company's"])
def test_no_link_for_a_vendor_that_is_not_yours_to_see(company, new_client, domain, which):
    admin = company[0]
    vendor = added(admin, domain)
    client, vendor_id = admin, vendor["id"]
    if which == "removed":
        assert remove(admin, vendor_id).status_code == 200
    elif which == "unknown":
        vendor_id = 2**62
    else:
        client = new_client()
        sign_up(client, domain, email=f"bea@{domain}")

    response = make_link(client, vendor_id)

    assert response.status_code == 404
    assert "Pipes" not in response.text
    assert invites_of(vendor["id"]) == []


@pytest.mark.parametrize("role, status", [("reviewer", 403), ("vendor", 403), (None, 401)])
def test_only_an_admin_can_make_a_link(company, new_client, domain, role, status):
    admin, _, company_id = company
    vendor = added(admin, domain)
    if role:
        add_user(company_id, f"sam@{domain}", role)
        client = signed_in(new_client, f"sam@{domain}")
    else:
        client = new_client()

    assert make_link(client, vendor["id"]).status_code == status
    assert invites_of(vendor["id"]) == []


def test_links_are_not_made_or_used_without_the_app_header(company, new_client, domain):
    admin = company[0]
    vendor = added(admin, domain)
    token = invite(admin, vendor["id"])
    visitor = new_client()
    del visitor.headers["X-Requested-With"]
    del admin.headers["X-Requested-With"]

    assert make_link(admin, vendor["id"]).status_code == 403
    assert accept(visitor, token).status_code == 403
    [link] = invites_of(vendor["id"])
    assert link["token_hash"] == auth.hash_token(token) and link["used_at"] is None


# The screen

def test_the_vendor_page_can_make_and_copy_an_invite_link(client):
    page = Page(client.get("/").text)
    elements = {attrs["id"]: (tag, attrs) for tag, attrs, _ in page.tags if "id" in attrs}
    for name in ("vendor-invite", "invite-copy"):
        tag, attrs = elements[name]
        assert (tag, attrs.get("type")) == ("button", "button")
    tag, attrs = elements["invite-url"]
    assert tag == "input" and "readonly" in attrs
    assert [label for label in page.all("label") if label.get("for") == "invite-url"]
    assert elements["invite-copy-result"][1].get("role") == "status"  # "Link copied." is read out

    code = client.get("/static/js/vendors.js").text
    assert "/invite-link" in code
    assert "copyLink(" in code
    assert "clipboard.writeText" in client.get("/static/js/shared.js").text
