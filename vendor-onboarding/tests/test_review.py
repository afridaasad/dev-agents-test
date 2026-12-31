"""The review queue: a Reviewer or Admin approves or rejects the newest version of a document, once.

Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
from concurrent.futures import ThreadPoolExecutor

import pytest

from test_auth import (add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_up)
from test_documents import KINDS, listed, stored_documents, uploaded
from test_pages import Page
from test_portal import vendor  # noqa: F401 (fixture)
from test_status import complete, status
from test_team import company, signed_in  # noqa: F401 (fixture)
from test_vendor_edit import remove, stored, vendor_login
from test_vendors import history

REASON = "The form is not signed."


@pytest.fixture
def reviewer(company, new_client, domain):
    """A signed-in Reviewer (client, user id) of the same company as the vendor."""
    user_id = add_user(company[2], f"rae@{domain}", "reviewer")
    return signed_in(new_client, f"rae@{domain}"), user_id


def queue(client):
    response = client.get("/api/review-queue")
    assert response.status_code == 200, response.text
    return response.json()["documents"]


def queued(client):
    return [document["id"] for document in queue(client)]


def approve(client, document_id):
    return client.post(f"/api/documents/{document_id}/approve", json={})


def reject(client, document_id, reason=REASON):
    return client.post(f"/api/documents/{document_id}/reject", json={"reason": reason})


def decisions(vendor_id):
    return [(row["decision"], row["reason"], row["decided_by"]) for row in stored_documents(vendor_id)]


UNDECIDED = (None, None, None)


# The queue

def test_the_queue_lists_documents_waiting_for_a_decision_oldest_first(vendor, reviewer):
    client, vendor_id, _ = vendor
    documents = [uploaded(client, kind) for kind in KINDS]  # the profile need not be complete

    shown = queue(reviewer[0])

    name = stored(vendor_id)["company_name"]
    assert [(d["id"], d["kind"], d["file_name"], d["expires_on"], d["uploaded_at"], d["vendor_id"], d["company_name"])
            for d in shown] == [(d["id"], d["kind"], d["file_name"], d["expires_on"], d["uploaded_at"], vendor_id, name)
                                for d in documents]
    assert all("content" not in document for document in shown)


def test_an_empty_queue_is_an_empty_list(reviewer):
    assert queue(reviewer[0]) == []


def test_only_the_newest_version_is_in_the_queue(vendor, reviewer):
    client = vendor[0]
    uploaded(client, "w9")
    newer = uploaded(client, "w9")

    assert queued(reviewer[0]) == [newer["id"]]


def test_a_removed_vendors_documents_leave_the_queue_and_cannot_be_decided(company, vendor, reviewer):
    client, vendor_id, _ = vendor
    document = uploaded(client)
    assert remove(company[0], vendor_id).status_code == 200

    assert queued(reviewer[0]) == []
    assert approve(reviewer[0], document["id"]).status_code == 404
    assert reject(reviewer[0], document["id"]).status_code == 404
    assert decisions(vendor_id) == [UNDECIDED]


# Deciding

@pytest.mark.parametrize("role", ["admin", "reviewer"])
def test_an_admin_or_reviewer_approves_a_document(company, vendor, reviewer, role):
    admin, admin_id, company_id = company
    staff, staff_id = (admin, admin_id) if role == "admin" else reviewer
    client, vendor_id, _ = vendor
    document = uploaded(client, "w9")
    before = len(history(company_id))

    response = approve(staff, document["id"])

    assert response.status_code == 200, response.text
    shown = response.json()["document"]
    assert (shown["id"], shown["decision"], shown["reason"]) == (document["id"], "approved", None)
    assert decisions(vendor_id) == [("approved", None, staff_id)]
    assert stored_documents(vendor_id)[0]["decided_at"]
    assert queued(staff) == []
    [entry] = history(company_id)[before:]
    assert (entry["vendor_id"], entry["user_id"]) == (vendor_id, staff_id)
    assert "approved" in entry["what"].lower() and "w-9" in entry["what"].lower()


def test_the_vendor_sees_why_a_document_was_rejected(company, vendor, reviewer):
    client, vendor_id, _ = vendor
    document = uploaded(client, "safety")
    assert (listed(client)[0]["decision"], listed(client)[0]["reason"]) == (None, None)
    before = len(history(company[2]))

    response = reject(reviewer[0], document["id"], f"  {REASON} ")

    assert response.status_code == 200, response.text
    [shown] = listed(client)
    assert (shown["decision"], shown["reason"]) == ("rejected", REASON)
    assert decisions(vendor_id) == [("rejected", REASON, reviewer[1])]
    assert status(company[0], vendor_id) == "Changes needed"
    assert queued(reviewer[0]) == []
    [entry] = history(company[2])[before:]
    assert (entry["vendor_id"], entry["user_id"]) == (vendor_id, reviewer[1])
    assert "rejected" in entry["what"].lower() and "safety" in entry["what"].lower()


def test_approving_all_three_documents_makes_the_vendor_approved(company, vendor, reviewer):
    client, vendor_id, _ = vendor
    complete(client)

    for document_id in queued(reviewer[0]):
        assert approve(reviewer[0], document_id).status_code == 200

    assert status(company[0], vendor_id) == "Approved"


def test_a_new_upload_after_a_rejection_returns_to_the_queue(company, vendor, reviewer):
    client, vendor_id, _ = vendor
    documents = complete(client)
    for kind in ("insurance", "safety"):
        assert approve(reviewer[0], documents[kind]["id"]).status_code == 200
    assert reject(reviewer[0], documents["w9"]["id"]).status_code == 200

    newer = uploaded(client, "w9")

    assert queued(reviewer[0]) == [newer["id"]]
    assert status(company[0], vendor_id) == "Waiting for review"
    new, old = [document for document in listed(client) if document["kind"] == "w9"]
    assert (new["decision"], new["reason"]) == (None, None)
    assert (old["decision"], old["reason"]) == ("rejected", REASON)  # history keeps it


@pytest.mark.parametrize("reason", [None, "", "   ", "\n\n", "x" * 501, "bad\x00"],
                         ids=["none", "empty", "spaces", "new lines", "501 characters", "control character"])
def test_rejecting_needs_a_reason(company, vendor, reviewer, reason):
    client, vendor_id, _ = vendor
    document = uploaded(client)
    before = history(company[2])

    response = reject(reviewer[0], document["id"], reason) if reason is not None else reviewer[0].post(
        f"/api/documents/{document['id']}/reject", json={})

    assert response.status_code == 400, response.text
    assert list(response.json()["fields"]) == ["reason"]
    assert decisions(vendor_id) == [UNDECIDED]
    assert history(company[2]) == before
    assert queued(reviewer[0]) == [document["id"]]


@pytest.mark.parametrize("reason", ["x" * 500, "Page 2 is missing.\nPlease send both pages."],
                         ids=["500 characters", "two lines"])
def test_a_long_or_two_line_reason_is_kept(vendor, reviewer, reason):
    client = vendor[0]
    document = uploaded(client)

    assert reject(reviewer[0], document["id"], reason).status_code == 200

    assert listed(client)[0]["reason"] == reason


@pytest.mark.parametrize("first", [approve, reject])
@pytest.mark.parametrize("second", [approve, reject])
def test_a_second_decision_is_refused(company, vendor, reviewer, first, second):
    client, vendor_id, _ = vendor
    document = uploaded(client)
    assert first(reviewer[0], document["id"]).status_code == 200
    saved_decision, saved_history = decisions(vendor_id), history(company[2])

    response = second(company[0], document["id"])

    assert response.status_code == 409, response.text
    assert response.json()["error"]
    assert decisions(vendor_id) == saved_decision
    assert history(company[2]) == saved_history


def test_two_decisions_at_the_same_moment_save_only_one(company, vendor, reviewer):
    client, vendor_id, _ = vendor
    document = uploaded(client)
    before = len(history(company[2]))

    with ThreadPoolExecutor(2) as pool:
        calls = [pool.submit(approve, company[0], document["id"]), pool.submit(reject, reviewer[0], document["id"])]
        codes = sorted(call.result().status_code for call in calls)

    assert codes == [200, 409]
    assert len(history(company[2])) == before + 1


@pytest.mark.parametrize("decide", [approve, reject])
def test_an_old_version_cannot_be_decided(vendor, reviewer, decide):
    client, vendor_id, _ = vendor
    old = uploaded(client)
    uploaded(client)

    response = decide(reviewer[0], old["id"])

    assert response.status_code == 409, response.text
    assert response.json()["error"]
    assert decisions(vendor_id) == [UNDECIDED, UNDECIDED]


# Who may review

@pytest.mark.parametrize("who, code", [("the vendor", 403), ("signed out", 401)])
def test_vendors_and_signed_out_people_cannot_review(vendor, new_client, who, code):
    client, vendor_id, _ = vendor
    document = uploaded(client)
    person = client if who == "the vendor" else new_client()

    for response in (person.get("/api/review-queue"), approve(person, document["id"]),
                     reject(person, document["id"])):
        assert response.status_code == code, response.text
        assert "form.pdf" not in response.text
    assert decisions(vendor_id) == [UNDECIDED]


@pytest.mark.parametrize("role", ["admin", "reviewer"])
def test_another_company_cannot_see_or_decide_the_document(vendor, new_client, domain, role):
    client, vendor_id, _ = vendor
    document = uploaded(client)
    other = new_client()
    other_id = sign_up(other, domain, company_name="Other Build", email=f"bea@{domain}")["company"]["id"]
    if role == "reviewer":
        add_user(other_id, f"rex@{domain}", role)
        other = signed_in(new_client, f"rex@{domain}")

    assert queued(other) == []
    for decide in (approve, reject):
        response = decide(other, document["id"])
        assert response.status_code == 404, response.text
        # The same answer as for a document that does not exist, so it gives nothing away.
        assert response.json() == decide(other, 999_999_999).json()
    assert decisions(vendor_id) == [UNDECIDED]
    assert history(other_id) == []


def test_a_decision_without_the_app_header_is_refused(vendor, reviewer):
    client, vendor_id, _ = vendor
    document = uploaded(client)
    del reviewer[0].headers["X-Requested-With"]

    assert approve(reviewer[0], document["id"]).status_code == 403
    assert reject(reviewer[0], document["id"]).status_code == 403
    assert decisions(vendor_id) == [UNDECIDED]


def test_one_vendors_decision_leaves_anothers_document_waiting(company, vendor, reviewer, new_client, domain):
    vendor_login(company[2], f"nel@{domain}")
    mine = uploaded(vendor[0])
    theirs = uploaded(signed_in(new_client, f"nel@{domain}"))

    assert approve(reviewer[0], mine["id"]).status_code == 200

    assert queued(reviewer[0]) == [theirs["id"]]


# The screens

def test_the_review_queue_page_has_its_states_and_a_menu_link(client):
    page = Page(client.get("/").text)
    by_id = {attrs["id"]: attrs for _, attrs, _ in page.tags if "id" in attrs}

    assert "#/review" in {link.get("href") for link in page.all("a")}
    for name in ("view-review", "review-loading", "review-error", "review-retry", "review-empty", "review-list"):
        assert name in by_id, name
    assert by_id["review-error"].get("role") == "alert"


def test_the_review_script_lists_opens_approves_and_rejects(client):
    script = client.get("/static/js/review.js").text

    for word in ("review-queue", "/file", "/approve", "/reject", "reason"):
        assert word in script, word


def test_the_portal_shows_the_decision_and_the_reason(client):
    assert "versionItem(" in client.get("/static/js/portal.js").text
    shared = client.get("/static/js/shared.js").text

    assert ".decision" in shared
    assert ".reason" in shared
