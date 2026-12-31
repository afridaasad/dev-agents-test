"""Editing and removing a vendor, with each change recorded in history.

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
from test_vendors import FIELDS, added, details, history, stored_vendors


def view(client, vendor_id):
    return client.get(f"/api/vendors/{vendor_id}")


def edit(client, domain, vendor_id, **changes):
    """Sends the whole form, as the page does: the details of `added` with these changes."""
    return client.post(f"/api/vendors/{vendor_id}", json=details(domain, **changes))


def remove(client, vendor_id):
    return client.post(f"/api/vendors/{vendor_id}/remove", json={})


def vendor_login(company_id, email):
    """A vendor who has set a password, so is no longer just invited. Returns (vendor id, user id)."""
    user_id = add_user(company_id, email, "vendor")
    with db.connect() as conn:
        vendor_id = conn.execute("SELECT vendor_id FROM users WHERE id = %s", (user_id,)).fetchone()["vendor_id"]
    return vendor_id, user_id


def stored(vendor_id):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM vendors WHERE id = %s", (vendor_id,)).fetchone()


# Seeing the details to edit

def test_an_admin_sees_the_details_of_a_vendor(company, domain):
    admin = company[0]
    vendor = added(admin, domain)

    response = view(admin, vendor["id"])

    assert response.status_code == 200, response.text
    shown = response.json()["vendor"]
    assert {key: shown[key] for key in vendor} == vendor
    assert shown["email_editable"] is True


def test_the_email_is_marked_fixed_once_the_vendor_has_a_password(company, domain):
    admin, _, company_id = company
    vendor_id, _ = vendor_login(company_id, f"vic@{domain}")
    assert view(admin, vendor_id).json()["vendor"]["email_editable"] is False


# Edit

def test_an_admin_edits_every_detail_of_an_invited_vendor(company, domain):
    admin, _, company_id = company
    vendor = added(admin, domain)
    changes = {"company_name": "Wires Ltd", "contact_name": "Wes Wire", "email": f"wes@{domain}",
               "phone": "+1 555 0199", "trade": "Electrical"}

    response = edit(admin, domain, vendor["id"], **changes)

    assert response.status_code == 200, response.text
    assert response.json()["vendor"] == {"id": vendor["id"], **changes}
    [row] = stored_vendors(company_id)
    assert {field: row[field] for field in FIELDS} == changes


def test_edited_details_are_trimmed_and_may_be_200_characters(company, domain):
    admin = company[0]
    vendor = added(admin, domain)

    response = edit(admin, domain, vendor["id"], company_name=f"  {'x' * 200} ")

    assert response.status_code == 200, response.text
    assert stored(vendor["id"])["company_name"] == "x" * 200


def test_an_edit_records_who_what_and_when(company, domain):
    admin, admin_id, company_id = company
    vendor = added(admin, domain)
    before = datetime.now(timezone.utc) - timedelta(minutes=1)

    assert edit(admin, domain, vendor["id"], phone="+1 555 0199", trade="Electrical").status_code == 200

    [_, entry] = history(company_id)
    assert (entry["vendor_id"], entry["user_id"], entry["who"]) == (vendor["id"], admin_id, "Ada Admin")
    what = entry["what"].lower()
    assert "phone" in what and "trade" in what
    assert "email" not in what and "contact" not in what  # only what changed
    assert before < entry["at"] < datetime.now(timezone.utc) + timedelta(minutes=1)


def test_saving_without_a_change_records_nothing(company, domain):
    admin, _, company_id = company
    vendor = added(admin, domain)

    assert edit(admin, domain, vendor["id"]).status_code == 200

    assert len(history(company_id)) == 1


@pytest.mark.parametrize("field, value", [
    ("company_name", "   "), ("company_name", "x" * 201), ("contact_name", ""), ("contact_name", "Vic\x00"),
    ("email", "a@b"), ("phone", "5" * 201), ("trade", "Dragon taming"),
])
def test_a_bad_edit_is_refused_beside_the_field_and_saves_nothing(company, domain, field, value):
    admin, _, company_id = company
    vendor = added(admin, domain)
    before = stored(vendor["id"])

    response = edit(admin, domain, vendor["id"], **{field: value})

    assert response.status_code == 400
    assert list(response.json()["fields"]) == [field]
    assert stored(vendor["id"]) == before
    assert len(history(company_id)) == 1


@pytest.mark.parametrize("again", [str, str.upper], ids=["same", "capitals"])
def test_an_edit_cannot_take_another_vendors_email(company, domain, again):
    admin, _, company_id = company
    added(admin, domain, email=f"taken@{domain}")
    vendor = added(admin, domain)

    response = edit(admin, domain, vendor["id"], email=again(f"taken@{domain}"))

    assert response.status_code == 409
    message = response.json()["error"]
    assert "vendor" in message.lower() and "email" in message.lower()
    assert response.json()["fields"] == {"email": message}
    assert stored(vendor["id"])["email"] == f"vic@{domain}"
    assert len(history(company_id)) == 2  # the two adds only


def test_the_email_cannot_be_changed_once_the_vendor_has_a_password(company, domain):
    admin, _, company_id = company
    vendor_id, _ = vendor_login(company_id, f"vic@{domain}")
    before = stored(vendor_id)

    response = edit(admin, domain, vendor_id, email=f"new@{domain}")

    assert response.status_code == 409
    assert list(response.json()["fields"]) == ["email"]
    assert "email" in response.json()["error"].lower()
    assert stored(vendor_id) == before
    assert history(company_id) == []


def test_other_details_can_still_be_changed_once_the_vendor_has_a_password(company, domain):
    admin, _, company_id = company
    vendor_id, _ = vendor_login(company_id, f"vic@{domain}")

    response = edit(admin, domain, vendor_id, phone="+1 555 0199")

    assert response.status_code == 200, response.text
    assert stored(vendor_id)["phone"] == "+1 555 0199"
    assert len(history(company_id)) == 1


# Remove

def test_removing_a_vendor_keeps_the_records_and_records_who_and_when(company, domain):
    admin, admin_id, company_id = company
    vendor = added(admin, domain)
    before = datetime.now(timezone.utc) - timedelta(minutes=1)

    response = remove(admin, vendor["id"])

    assert response.status_code == 200, response.text
    row = stored(vendor["id"])
    assert row["removed_at"] is not None
    assert {field: row[field] for field in FIELDS} == details(domain)
    [_, entry] = history(company_id)
    assert (entry["vendor_id"], entry["user_id"], entry["who"]) == (vendor["id"], admin_id, "Ada Admin")
    assert "removed" in entry["what"].lower()
    assert before < entry["at"] < datetime.now(timezone.utc) + timedelta(minutes=1)


def test_a_removed_vendor_is_signed_out_and_cannot_sign_in(company, new_client, domain):
    admin, _, company_id = company
    vendor_id, _ = vendor_login(company_id, f"vic@{domain}")
    vendor = signed_in(new_client, f"vic@{domain}")

    assert remove(admin, vendor_id).status_code == 200

    assert vendor.get("/api/auth/me").status_code == 401
    assert sign_in(new_client(), f"vic@{domain}", PASSWORD).status_code == 401


def test_a_removed_vendors_unused_password_link_stops_working(company, new_client, domain):
    admin, _, company_id = company
    vendor_id, user_id = vendor_login(company_id, f"vic@{domain}")
    token = secrets.token_urlsafe()
    with db.connect() as conn:
        conn.execute("INSERT INTO password_links (token_hash, kind, user_id, expires_at)"
                     " VALUES (%s, 'reset', %s, now() + interval '1 hour')", (auth.hash_token(token), user_id))

    assert remove(admin, vendor_id).status_code == 200

    assert set_password(new_client(), token).status_code == 400


def test_removing_one_vendor_leaves_the_others_alone(company, new_client, domain):
    admin, _, company_id = company
    vendor = added(admin, domain, email=f"gone@{domain}")
    kept_id, _ = vendor_login(company_id, f"kept@{domain}")

    assert remove(admin, vendor["id"]).status_code == 200

    assert stored(kept_id)["removed_at"] is None
    assert signed_in(new_client, f"kept@{domain}").get("/api/auth/me").status_code == 200
    assert admin.get("/api/auth/me").status_code == 200


def test_the_email_of_a_removed_vendor_is_free_again(company, domain):
    admin = company[0]
    vendor = added(admin, domain)
    assert remove(admin, vendor["id"]).status_code == 200
    assert added(admin, domain)["id"] != vendor["id"]


@pytest.mark.parametrize("action", ["view", "edit", "remove"])
@pytest.mark.parametrize("which", ["removed", "unknown"])
def test_a_removed_or_unknown_vendor_is_not_found(company, domain, action, which):
    admin, _, company_id = company
    vendor = added(admin, domain)
    vendor_id = vendor["id"]
    if which == "removed":
        assert remove(admin, vendor_id).status_code == 200
    else:
        vendor_id = 2**62
    before = stored_vendors(company_id), history(company_id)

    response = {"view": lambda: view(admin, vendor_id),
                "edit": lambda: edit(admin, domain, vendor_id, phone="1"),
                "remove": lambda: remove(admin, vendor_id)}[action]()

    assert response.status_code == 404
    assert response.json()["error"]
    assert (stored_vendors(company_id), history(company_id)) == before


# Who may do this

def test_another_company_cannot_see_edit_or_remove_the_vendor(company, new_client, domain):
    admin, _, company_id = company
    vendor = added(admin, domain)
    other = new_client()
    other_id = sign_up(other, domain, email=f"bea@{domain}")["company"]["id"]
    before = stored(vendor["id"])

    for response in (view(other, vendor["id"]), edit(other, domain, vendor["id"], phone="1"),
                     remove(other, vendor["id"])):
        assert response.status_code == 404
        assert "Pipes" not in response.text

    assert stored(vendor["id"]) == before
    assert len(history(company_id)) == 1
    assert history(other_id) == []


@pytest.mark.parametrize("role, status", [("reviewer", 403), ("vendor", 403), (None, 401)])
def test_only_an_admin_can_edit_or_remove_a_vendor(company, new_client, domain, role, status):
    admin, _, company_id = company
    vendor = added(admin, domain)
    if role:
        add_user(company_id, f"sam@{domain}", role)
        client = signed_in(new_client, f"sam@{domain}")
    else:
        client = new_client()
    before = stored(vendor["id"])

    for response in (edit(client, domain, vendor["id"], phone="1"), remove(client, vendor["id"])):
        assert response.status_code == status
        assert response.json()["error"]

    assert stored(vendor["id"]) == before
    assert len(history(company_id)) == 1


@pytest.mark.parametrize("role, status", [("vendor", 403), (None, 401)])
def test_vendors_and_signed_out_people_cannot_see_vendor_details(company, new_client, domain, role, status):
    admin, _, company_id = company
    vendor = added(admin, domain)
    if role:
        add_user(company_id, f"sam@{domain}", role)
        client = signed_in(new_client, f"sam@{domain}")
    else:
        client = new_client()

    assert view(client, vendor["id"]).status_code == status


def test_editing_and_removing_without_the_app_header_are_refused(company, domain):
    admin = company[0]
    vendor = added(admin, domain)
    before = stored(vendor["id"])
    del admin.headers["X-Requested-With"]

    assert edit(admin, domain, vendor["id"], phone="1").status_code == 403
    assert remove(admin, vendor["id"]).status_code == 403
    assert stored(vendor["id"]) == before


# The screen

def test_the_edit_form_has_labels_places_for_errors_and_the_same_trades(client):
    page = Page(client.get("/").text)
    inside = [(tag, attrs) for tag, attrs, owner in page.tags if owner == "vendor-edit-form"]
    assert inside, "vendor-edit-form is missing"
    controls = {attrs.get("name"): (tag, attrs) for tag, attrs in inside if tag in ("input", "select")}
    labelled = {attrs.get("for") for tag, attrs in inside if tag == "label"}
    ids = {attrs.get("id") for _, attrs in inside}
    assert set(controls) == set(FIELDS)
    for name, (tag, attrs) in controls.items():
        assert tag == ("select" if name == "trade" else "input")
        assert attrs["id"] in labelled
        assert set(attrs["aria-describedby"].split()) <= ids
    assert [attrs for tag, attrs in inside if tag == "button" and attrs.get("type", "submit") == "submit"]

    def trades(form):
        return [attrs["value"] for tag, attrs, owner in page.tags if owner == form and tag == "option"]

    assert trades("vendor-edit-form") == trades("vendor-form")


def test_the_page_has_a_remove_button_and_asks_before_removing(client):
    buttons = Page(client.get("/").text).all("button")
    assert [button for button in buttons if button.get("id") == "vendor-remove" and button.get("type") == "button"]
    code = client.get("/static/js/vendors.js").text
    assert "confirm(" in code and "/remove" in code
