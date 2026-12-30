"""A vendor's status, worked out from what is saved and never typed.

The first that fits wins: Invited, Expired, Changes needed, In progress, Waiting for review, Approved.
Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
from datetime import datetime, timedelta, timezone

import pytest

import db
from test_auth import (add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_up)
from test_documents import KINDS, uploaded
from test_pages import Page
from test_portal import FULL, saved, vendor  # noqa: F401 (fixture)
from test_team import company, signed_in  # noqa: F401 (fixture)
from test_vendor_edit import edit, vendor_login, view
from test_vendors import added

STATUSES = ("Invited", "In progress", "Waiting for review", "Changes needed", "Approved", "Expired")


def day(from_today=0):
    """A date counted from today in UTC, as the form sends it."""
    return (datetime.now(timezone.utc).date() + timedelta(days=from_today)).isoformat()


def status(staff, vendor_id):
    response = view(staff, vendor_id)
    assert response.status_code == 200, response.text
    return response.json()["vendor"]["status"]


def decide(document, decision):
    """A reviewer's decision, put straight into the database."""
    with db.connect() as conn:
        conn.execute("UPDATE documents SET decision = %s, reason = %s, decided_at = now() WHERE id = %s",
                     (decision, "Not signed" if decision == "rejected" else None, document["id"]))


def complete(client, expires_on=None, decision=None):
    """Fills in the profile and uploads all three documents. Returns them by kind."""
    saved(client, **FULL)
    documents = {kind: uploaded(client, kind, **({"expires_on": expires_on or day(365)}
                                                 if kind == "insurance" else {}))
                 for kind in KINDS}
    if decision:
        for document in documents.values():
            decide(document, decision)
    return documents


# One case per status

def test_a_vendor_who_has_not_set_a_password_is_invited(company, domain):
    admin = company[0]
    vendor_id = added(admin, domain)["id"]
    assert status(admin, vendor_id) == "Invited"

    assert admin.post(f"/api/vendors/{vendor_id}/invite-link", json={}).status_code == 200

    assert status(admin, vendor_id) == "Invited"


def test_a_vendor_who_has_only_set_a_password_is_in_progress(company, vendor):
    assert status(company[0], vendor[1]) == "In progress"


@pytest.mark.parametrize("missing", list(FULL))
def test_a_missing_part_of_the_profile_keeps_the_vendor_in_progress(company, vendor, missing):
    client, vendor_id, _ = vendor
    complete(client, decision="approved")

    saved(client, **{field: value for field, value in FULL.items() if field != missing})

    assert status(company[0], vendor_id) == "In progress"


@pytest.mark.parametrize("missing", KINDS)
def test_a_missing_document_keeps_the_vendor_in_progress(company, vendor, missing):
    client, vendor_id, _ = vendor
    saved(client, **FULL)

    for kind in KINDS:
        if kind != missing:
            decide(uploaded(client, kind), "approved")

    assert status(company[0], vendor_id) == "In progress"


def test_a_complete_vendor_is_waiting_for_review_until_every_document_is_approved(company, vendor):
    client, vendor_id, _ = vendor
    documents = complete(client)

    for kind in KINDS:
        assert status(company[0], vendor_id) == "Waiting for review"
        decide(documents[kind], "approved")

    assert status(company[0], vendor_id) == "Approved"


@pytest.mark.parametrize("kind", KINDS)
def test_a_rejected_document_means_changes_needed_until_a_new_version_is_uploaded(company, vendor, kind):
    client, vendor_id, _ = vendor
    documents = complete(client, decision="approved")
    decide(documents[kind], "rejected")
    assert status(company[0], vendor_id) == "Changes needed"

    newer = uploaded(client, kind)

    assert status(company[0], vendor_id) == "Waiting for review"
    decide(newer, "approved")
    assert status(company[0], vendor_id) == "Approved"


def test_changes_needed_comes_before_in_progress(company, vendor):
    client, vendor_id, _ = vendor

    decide(uploaded(client, "w9"), "rejected")

    assert status(company[0], vendor_id) == "Changes needed"


# Expiry

@pytest.mark.parametrize("from_today, expected", [(-1, "Expired"), (0, "Approved"), (1, "Approved")])
def test_the_certificate_is_still_valid_on_its_expiry_day(company, vendor, from_today, expected):
    client, vendor_id, _ = vendor

    complete(client, expires_on=day(from_today), decision="approved")

    assert status(company[0], vendor_id) == expected


# Fourteen hours ahead and twelve behind: at any moment one of them is on another date than UTC.
@pytest.mark.parametrize("zone", ["Pacific/Kiritimati", "Etc/GMT+12"])
def test_today_is_the_date_in_utc_whatever_the_database_time_zone(company, vendor, monkeypatch, zone):
    client, vendor_id, _ = vendor
    complete(client, expires_on=day(), decision="approved")
    monkeypatch.setenv("PGTZ", zone)

    assert status(company[0], vendor_id) == "Approved"
    decide(uploaded(client, "insurance", expires_on=day(-1)), "approved")
    assert status(company[0], vendor_id) == "Expired"


def test_expired_comes_before_changes_needed(company, vendor):
    client, vendor_id, _ = vendor
    documents = complete(client, expires_on=day(-1))

    decide(documents["w9"], "rejected")

    assert status(company[0], vendor_id) == "Expired"


def test_expired_comes_before_in_progress(company, vendor):
    client, vendor_id, _ = vendor

    uploaded(client, "insurance", expires_on=day(-1))

    assert status(company[0], vendor_id) == "Expired"


def test_the_newest_certificate_counts(company, vendor):
    client, vendor_id, _ = vendor
    complete(client, expires_on=day(-1), decision="approved")

    newer = uploaded(client, "insurance", expires_on=day(30))
    assert status(company[0], vendor_id) == "Waiting for review"

    decide(newer, "approved")
    uploaded(client, "insurance", expires_on=day(-1))
    assert status(company[0], vendor_id) == "Expired"


def test_a_rejected_certificate_does_not_replace_an_expired_one(company, vendor):
    client, vendor_id, _ = vendor
    complete(client, expires_on=day(-1), decision="approved")

    decide(uploaded(client, "insurance", expires_on=day(365)), "rejected")

    assert status(company[0], vendor_id) == "Expired"


def test_a_rejected_certificate_with_a_past_date_needs_changes_and_is_not_expired(company, vendor):
    client, vendor_id, _ = vendor
    documents = complete(client, expires_on=day(-1))

    decide(documents["insurance"], "rejected")

    assert status(company[0], vendor_id) == "Changes needed"


# Worked out, never typed

def test_one_vendors_documents_do_not_change_anothers_status(company, vendor, new_client, domain):
    complete(vendor[0], expires_on=day(-1))
    other_id, _ = vendor_login(company[2], f"nel@{domain}")

    assert status(company[0], other_id) == "In progress"


def test_a_reviewer_sees_the_same_status(company, vendor, new_client, domain):
    complete(vendor[0])
    add_user(company[2], f"rae@{domain}", "reviewer")

    assert status(signed_in(new_client, f"rae@{domain}"), vendor[1]) == "Waiting for review"


def test_a_status_sent_with_an_edit_is_ignored(company, domain):
    admin = company[0]
    vendor_id = added(admin, domain)["id"]

    assert edit(admin, domain, vendor_id, status="Approved", phone="+1 555 0199").status_code == 200

    assert status(admin, vendor_id) == "Invited"


def test_status_is_not_stored_with_the_vendor(company, domain):
    vendor_id = added(company[0], domain)["id"]

    with db.connect() as conn:
        row = conn.execute("SELECT * FROM vendors WHERE id = %s", (vendor_id,)).fetchone()

    assert "status" not in row


# The screen

def test_the_vendor_page_shows_the_status_in_words(client):
    page = Page(client.get("/").text)

    assert [attrs for _, attrs, _ in page.tags if attrs.get("id") == "vendor-status"]
    assert "vendor.status" in client.get("/static/js/vendors.js").text


@pytest.mark.parametrize("name", STATUSES)
def test_each_status_has_its_own_coloured_label(client, name):
    css = client.get("/static/app.css").text

    assert ".status-" + name.lower().replace(" ", "-") in css
