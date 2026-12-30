"""Password reset for a vendor: an Admin makes the link on the vendor's page, it lasts 24 hours and works once.

Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
from datetime import timedelta

import pytest

from test_auth import (PASSWORD, add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_in, sign_up)
from test_pages import Page
from test_team import (NEW_PASSWORD, company, links_of, set_password, signed_in,  # noqa: F401 (fixture)
                       token_of)
from test_vendor_edit import remove, vendor_login
from test_vendors import added, history


def make_reset(client, vendor_id):
    return client.post(f"/api/vendors/{vendor_id}/reset-link", json={})


def test_an_admin_resets_a_vendors_password_with_a_link(company, new_client, domain):
    admin, admin_id, company_id = company
    vendor_id, user_id = vendor_login(company_id, f"vic@{domain}")
    old_session = signed_in(new_client, f"vic@{domain}")

    response = make_reset(admin, vendor_id)

    assert response.status_code == 200, response.text
    token = token_of(response.json()["link"])
    [link] = links_of(user_id)
    assert (link["kind"], link["used_at"]) == ("reset", None)
    assert link["token_hash"] != token
    assert link["expires_at"] - link["created_at"] == timedelta(hours=24)
    [made] = history(company_id)
    assert (made["vendor_id"], made["user_id"], made["who"]) == (vendor_id, admin_id, "Ada Admin")
    assert "reset link" in made["what"] and token not in made["what"]

    assert set_password(new_client(), token).status_code == 200

    assert old_session.get("/api/auth/me").status_code == 401
    assert sign_in(new_client(), f"vic@{domain}", PASSWORD).status_code == 401
    assert sign_in(new_client(), f"vic@{domain}", NEW_PASSWORD).status_code == 200
    [_, used] = history(company_id)
    assert (used["vendor_id"], used["user_id"], used["who"]) == (vendor_id, user_id, "Sam")
    assert "password" in used["what"]
    assert set_password(new_client(), token).status_code == 400  # works once


def test_a_new_reset_link_replaces_the_earlier_one(company, new_client, domain):
    admin, _, company_id = company
    vendor_id, _ = vendor_login(company_id, f"vic@{domain}")
    first = token_of(make_reset(admin, vendor_id).json()["link"])
    second = token_of(make_reset(admin, vendor_id).json()["link"])

    assert set_password(new_client(), first).status_code == 400
    assert set_password(new_client(), second).status_code == 200


def test_a_vendor_with_no_password_yet_needs_an_invite_instead(company, domain):
    admin, _, company_id = company
    vendor_id = added(admin, domain)["id"]

    response = make_reset(admin, vendor_id)

    assert response.status_code == 409
    assert "invite" in response.json()["error"].lower()
    assert len(history(company_id)) == 1  # only the adding


@pytest.mark.parametrize("which", ["removed", "unknown", "another company's"])
def test_no_reset_link_for_a_vendor_that_is_not_yours_to_see(company, new_client, domain, which):
    admin, _, company_id = company
    vendor_id, user_id = vendor_login(company_id, f"vic@{domain}")
    client, asked = admin, vendor_id
    if which == "removed":
        assert remove(admin, vendor_id).status_code == 200
    elif which == "unknown":
        asked = 2**62
    else:
        client = new_client()
        sign_up(client, domain, email=f"bea@{domain}")
    before = history(company_id)

    response = make_reset(client, asked)

    assert response.status_code == 404
    assert "Pipes" not in response.text
    assert links_of(user_id) == []
    assert history(company_id) == before


@pytest.mark.parametrize("role, status", [("reviewer", 403), ("vendor", 403), (None, 401)])
def test_only_an_admin_can_make_a_reset_link(company, new_client, domain, role, status):
    company_id = company[2]
    vendor_id, user_id = vendor_login(company_id, f"vic@{domain}")
    if role:
        add_user(company_id, f"sam@{domain}", role)
        client = signed_in(new_client, f"sam@{domain}")
    else:
        client = new_client()

    assert make_reset(client, vendor_id).status_code == status
    assert links_of(user_id) == []
    assert history(company_id) == []


def test_the_vendor_page_can_make_and_copy_a_reset_link(client):
    page = Page(client.get("/").text)
    elements = {attrs["id"]: (tag, attrs) for tag, attrs, _ in page.tags if "id" in attrs}
    for name in ("vendor-reset", "reset-copy"):
        tag, attrs = elements[name]
        assert (tag, attrs.get("type")) == ("button", "button")
    tag, attrs = elements["reset-url"]
    assert tag == "input" and "readonly" in attrs
    assert [label for label in page.all("label") if label.get("for") == "reset-url"]
    assert elements["reset-copy-result"][1].get("role") == "status"
    assert "/reset-link" in client.get("/static/js/vendors.js").text
