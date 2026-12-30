"""Adding a vendor, with the change recorded in history.

Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
from datetime import datetime, timedelta, timezone

import pytest

import db
from test_auth import (add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_up, stored_users)
from test_pages import Page
from test_team import company, signed_in  # noqa: F401 (fixture)

FIELDS = ("company_name", "contact_name", "email", "phone", "trade")


def details(domain, **changes):
    return {"company_name": "Pipes Ltd", "contact_name": "Vic Vendor", "email": f"vic@{domain}",
            "phone": "+1 555 0100", "trade": "Plumbing", **changes}


def add_vendor(client, domain, **changes):
    return client.post("/api/vendors", json=details(domain, **changes))


def added(client, domain, **changes):
    response = add_vendor(client, domain, **changes)
    assert response.status_code == 201, response.text
    return response.json()["vendor"]


def stored_vendors(company_id):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM vendors WHERE company_id = %s ORDER BY id", (company_id,)).fetchall()


def history(company_id):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM history WHERE company_id = %s ORDER BY id", (company_id,)).fetchall()


# Add

def test_an_admin_adds_a_vendor(company, domain):
    admin, _, company_id = company

    vendor = added(admin, domain)

    assert vendor == {"id": vendor["id"], **details(domain)}
    [stored] = stored_vendors(company_id)
    assert stored["id"] == vendor["id"]
    assert {field: stored[field] for field in FIELDS} == details(domain)
    assert len(stored_users(domain)) == 1  # no login until the vendor is invited and sets a password


def test_spaces_around_the_details_are_trimmed(company, domain):
    admin = company[0]
    padded = {field: f"  {value} " for field, value in details(domain).items()}
    response = admin.post("/api/vendors", json=padded)
    assert response.status_code == 201, response.text
    assert response.json()["vendor"] == {"id": response.json()["vendor"]["id"], **details(domain)}


@pytest.mark.parametrize("field", ["company_name", "contact_name", "phone"])
def test_text_of_200_characters_is_accepted(company, domain, field):
    assert added(company[0], domain, **{field: "5" * 200})[field] == "5" * 200


@pytest.mark.parametrize("field, value", [
    ("company_name", ""), ("company_name", "   "), ("company_name", "x" * 201),
    ("contact_name", ""), ("contact_name", "x" * 201), ("contact_name", "Vic\x00"),
    ("email", ""), ("email", "no-at-sign"), ("email", "a@b"),
    ("phone", ""), ("phone", "5" * 201),
    ("trade", ""), ("trade", "Dragon taming"),
])
def test_bad_details_are_refused_beside_the_field_and_save_nothing(company, domain, field, value):
    admin, _, company_id = company

    response = add_vendor(admin, domain, **{field: value})

    assert response.status_code == 400
    assert response.json()["error"]
    assert list(response.json()["fields"]) == [field]
    assert stored_vendors(company_id) == []
    assert history(company_id) == []


def test_an_empty_request_marks_every_field(company):
    response = company[0].post("/api/vendors", json={})
    assert response.status_code == 400
    assert set(response.json()["fields"]) == set(FIELDS)


# Duplicate email

@pytest.mark.parametrize("again", [str, str.upper, lambda email: f"  {email} "],
                         ids=["same", "capitals", "spaces"])
def test_a_duplicate_email_in_the_same_company_is_refused_clearly(company, domain, again):
    admin, _, company_id = company
    added(admin, domain)

    response = add_vendor(admin, domain, company_name="Other Pipes", email=again(f"vic@{domain}"))

    assert response.status_code == 409
    message = response.json()["error"]
    assert "vendor" in message.lower() and "email" in message.lower()
    assert response.json()["fields"] == {"email": message}
    assert len(stored_vendors(company_id)) == 1
    assert len(history(company_id)) == 1  # a refused add is not a change


def test_the_same_email_is_allowed_in_another_company(company, new_client, domain):
    admin, _, company_id = company
    added(admin, domain)
    other = new_client()
    other_id = sign_up(other, domain, email=f"bea@{domain}")["company"]["id"]

    added(other, domain)

    assert len(stored_vendors(company_id)) == 1
    assert len(stored_vendors(other_id)) == 1
    assert len(history(company_id)) == 1
    assert len(history(other_id)) == 1


def test_a_removed_vendors_email_can_be_used_again(company, domain):
    admin, _, company_id = company
    vendor = added(admin, domain)
    with db.connect() as conn:
        conn.execute("UPDATE vendors SET removed_at = now() WHERE id = %s", (vendor["id"],))
    assert added(admin, domain)["id"] != vendor["id"]


# Change history

def test_adding_records_who_what_and_when(company, domain):
    admin, admin_id, company_id = company
    before = datetime.now(timezone.utc) - timedelta(minutes=1)

    vendor = added(admin, domain)

    [entry] = history(company_id)
    assert (entry["vendor_id"], entry["user_id"], entry["who"]) == (vendor["id"], admin_id, "Ada Admin")
    assert "added" in entry["what"].lower()
    assert before < entry["at"] < datetime.now(timezone.utc) + timedelta(minutes=1)


# Who may do this

@pytest.mark.parametrize("role, status", [("reviewer", 403), ("vendor", 403), (None, 401)])
def test_only_an_admin_can_add_a_vendor(company, new_client, domain, role, status):
    company_id = company[2]
    if role:
        add_user(company_id, f"sam@{domain}", role)
        client = signed_in(new_client, f"sam@{domain}")
    else:
        client = new_client()
    before = stored_vendors(company_id)  # a vendor login comes with its own vendor

    response = add_vendor(client, domain, email=f"new@{domain}")

    assert response.status_code == status
    assert response.json()["error"]
    assert stored_vendors(company_id) == before
    assert history(company_id) == []


def test_the_company_comes_from_the_sign_in_not_the_request(company, new_client, domain):
    admin, _, company_id = company
    other = new_client()
    other_id = sign_up(other, domain, email=f"bea@{domain}")["company"]["id"]

    added(admin, domain, company_id=other_id)

    assert len(stored_vendors(company_id)) == 1
    assert stored_vendors(other_id) == []


def test_adding_without_the_app_header_is_refused(company, domain):
    admin, _, company_id = company
    del admin.headers["X-Requested-With"]
    assert add_vendor(admin, domain).status_code == 403
    assert stored_vendors(company_id) == []


# The screen

def test_the_vendors_page_is_in_the_menu(client):
    page = Page(client.get("/").text)
    assert "#/vendors" in {link.get("href") for link in page.all("a")}


def test_the_add_vendor_form_has_labels_and_a_place_for_errors(client):
    page = Page(client.get("/").text)
    inside = [(tag, attrs) for tag, attrs, owner in page.tags if owner == "vendor-form"]
    assert inside, "vendor-form is missing"
    controls = {attrs.get("name"): (tag, attrs) for tag, attrs in inside if tag in ("input", "select")}
    labelled = {attrs.get("for") for tag, attrs in inside if tag == "label"}
    ids = {attrs.get("id") for _, attrs in inside}
    assert set(controls) == set(FIELDS)
    for name, (tag, attrs) in controls.items():
        assert tag == ("select" if name == "trade" else "input")
        assert attrs["id"] in labelled
        assert set(attrs["aria-describedby"].split()) <= ids
    assert [attrs for tag, attrs in inside if tag == "button" and attrs.get("type", "submit") == "submit"]


def test_every_trade_offered_on_the_form_is_accepted(company, domain):
    admin = company[0]
    page = Page(admin.get("/").text)
    trades = [attrs["value"] for tag, attrs, owner in page.tags
              if owner == "vendor-form" and tag == "option" and attrs.get("value")]
    assert {"Plumbing", "Electrical"} <= set(trades)
    for number, trade in enumerate(trades):
        added(admin, domain, email=f"v{number}@{domain}", trade=trade)
