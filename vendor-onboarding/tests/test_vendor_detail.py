"""One vendor's page: the profile, status, every document version and the change history.

The detail request answers {"vendor": {...}, "documents": [...], "history": [...]}, both lists newest first.
Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
from datetime import datetime

import pytest

from test_auth import (add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_up)
from test_documents import listed, uploaded
from test_invite import accept, invite
from test_pages import Page
from test_portal import FULL, saved, vendor  # noqa: F401 (fixture)
from test_review import REASON, approve, reject, reviewer  # noqa: F401 (fixture)
from test_team import company, signed_in  # noqa: F401 (fixture)
from test_vendor_edit import edit, vendor_login, view
from test_vendors import added, details, history

UNKNOWN = 2**62


def detail(staff, vendor_id):
    response = view(staff, vendor_id)
    assert response.status_code == 200, response.text
    return response.json()


def shown_history(entries):
    return [(entry["who"], entry["what"], datetime.fromisoformat(entry["at"])) for entry in entries]


def saved_history(company_id, vendor_id):
    """What is stored for this vendor, newest first."""
    return [(row["who"], row["what"], row["at"]) for row in reversed(history(company_id))
            if row["vendor_id"] == vendor_id]


@pytest.fixture
def worked_on(company, reviewer, new_client, domain):
    """A vendor who was added, invited, filled in the profile, had a W-9 rejected and uploaded a newer one.

    Returns (vendor id, the vendor's client).
    """
    admin = company[0]
    vendor_id = added(admin, domain)["id"]
    assert accept(new_client(), invite(admin, vendor_id)).status_code == 200
    client = signed_in(new_client, f"vic@{domain}")
    saved(client, **FULL)
    old = uploaded(client, "w9", name="first.pdf")
    assert reject(reviewer[0], old["id"]).status_code == 200
    uploaded(client, "w9", name="second.pdf")
    insurance = uploaded(client, "insurance")
    assert approve(reviewer[0], insurance["id"]).status_code == 200
    return vendor_id, client


@pytest.mark.parametrize("role", ["admin", "reviewer"])
def test_staff_see_the_whole_profile_and_the_status(company, reviewer, worked_on, domain, role):
    staff = company[0] if role == "admin" else reviewer[0]
    vendor_id = worked_on[0]

    shown = detail(staff, vendor_id)["vendor"]

    assert shown == {"id": vendor_id, **details(domain), **FULL, "status": "In progress", "email_editable": False}


def test_an_invited_vendor_has_an_empty_profile_no_documents_and_only_the_adding_in_history(company, domain):
    admin, _, company_id = company
    vendor_id = added(admin, domain)["id"]

    body = detail(admin, vendor_id)

    assert body["vendor"] == {"id": vendor_id, **details(domain), "address": "", "tax_id": "", "trades": [],
                              "status": "Invited", "email_editable": True}
    assert body["documents"] == []
    assert shown_history(body["history"]) == saved_history(company_id, vendor_id)
    assert [entry["what"] for entry in body["history"]] == ["Added the vendor"]


@pytest.mark.parametrize("role", ["admin", "reviewer"])
def test_every_version_is_shown_newest_first_with_its_decision(company, reviewer, worked_on, role):
    staff = company[0] if role == "admin" else reviewer[0]
    vendor_id, client = worked_on

    documents = detail(staff, vendor_id)["documents"]

    assert [(d["kind"], d["file_name"], d["decision"], d["reason"]) for d in documents] == [
        ("insurance", "form.pdf", "approved", None),
        ("w9", "second.pdf", None, None),
        ("w9", "first.pdf", "rejected", REASON),
    ]
    assert documents == listed(client)  # the same facts the vendor sees, and no file contents
    for document in documents:
        assert staff.get(f"/api/documents/{document['id']}/file").status_code == 200


def test_history_shows_who_what_and_when_newest_first(company, worked_on):
    admin, _, company_id = company
    vendor_id = worked_on[0]

    entries = detail(admin, vendor_id)["history"]

    assert all(set(entry) == {"who", "what", "at"} for entry in entries)
    assert shown_history(entries) == saved_history(company_id, vendor_id)
    assert entries[-1]["what"] == "Added the vendor"
    assert "approved" in entries[0]["what"].lower()
    assert {"Ada Admin", "Vic Vendor"} <= {entry["who"] for entry in entries}


def test_a_long_history_is_shown_in_full(company, domain):
    admin, _, company_id = company
    vendor_id = added(admin, domain)["id"]
    for number in range(30):
        assert edit(admin, domain, vendor_id, phone=str(number)).status_code == 200

    entries = detail(admin, vendor_id)["history"]

    assert len(entries) == 31
    assert shown_history(entries) == saved_history(company_id, vendor_id)


def test_nothing_of_another_vendor_is_mixed_in(company, vendor, new_client, domain):
    admin, _, company_id = company
    client, vendor_id, _ = vendor
    other_id, _ = vendor_login(company_id, f"nel@{domain}")
    mine = uploaded(client)
    uploaded(signed_in(new_client, f"nel@{domain}"))
    assert edit(admin, domain, other_id, email=f"nel@{domain}", phone="1").status_code == 200

    body = detail(admin, vendor_id)

    assert [document["id"] for document in body["documents"]] == [mine["id"]]
    assert shown_history(body["history"]) == saved_history(company_id, vendor_id)
    assert len(body["history"]) == 1


@pytest.mark.parametrize("role", ["admin", "reviewer"])
def test_another_company_gets_nothing(worked_on, new_client, domain, role):
    vendor_id = worked_on[0]
    other = new_client()
    other_id = sign_up(other, domain, company_name="Other Build", email=f"bea@{domain}")["company"]["id"]
    if role == "reviewer":
        add_user(other_id, f"rex@{domain}", role)
        other = signed_in(new_client, f"rex@{domain}")

    response = view(other, vendor_id)

    assert response.status_code == 404, response.text
    # The same answer as for a vendor that does not exist, so it gives nothing away.
    assert response.json() == view(other, UNKNOWN).json()
    assert set(response.json()) == {"error"}


def test_the_vendor_cannot_read_their_own_history(worked_on):
    vendor_id, client = worked_on

    response = view(client, vendor_id)

    assert response.status_code == 403, response.text
    assert "history" not in response.json()


# The screen

def test_the_vendor_page_has_places_for_the_profile_documents_and_history(client):
    page = Page(client.get("/").text)
    ids = {attrs["id"] for _, attrs, _ in page.tags if "id" in attrs}

    for name in ("vendor-profile", "vendor-documents", "vendor-documents-empty", "vendor-history",
                 "vendor-history-empty", "vendor-admin"):  # vendor-admin: what a Reviewer does not get
        assert name in ids, name


def test_the_vendor_script_shows_documents_and_history_and_the_review_queue_leads_there(client):
    script = client.get("/static/js/vendors.js").text

    for word in (".documents", ".history", "versionItem(", "tax_id", "vendor-admin"):
        assert word in script, word
    shared = client.get("/static/js/shared.js").text
    assert "/file" in shared and ".reason" in shared
    assert "#/vendor/" in client.get("/static/js/review.js").text
