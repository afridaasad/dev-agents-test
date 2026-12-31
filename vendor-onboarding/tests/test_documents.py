"""The vendor's three documents: uploading them, keeping old versions and who may open a file.

Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
import pytest

import db
from test_auth import (add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_up)
from test_pages import Page
from test_portal import vendor  # noqa: F401 (fixture)
from test_team import company, signed_in  # noqa: F401 (fixture)
from test_vendor_edit import remove, vendor_login
from test_vendors import history

LIMIT = 10 * 1024 * 1024
PDF = b"%PDF-1.7\n1 0 obj << >> endobj\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
KINDS = ("insurance", "w9", "safety")
EXPIRES = "2027-05-01"


def upload(client, kind="w9", name="form.pdf", content=PDF, expires_on=None, sent_as="application/pdf"):
    """Sends the form as the page does. With content None, no file is chosen."""
    return client.post(f"/api/portal/documents/{kind}",
                       files=None if content is None else {"file": (name, content, sent_as)},
                       data={} if expires_on is None else {"expires_on": expires_on})


def uploaded(client, kind="w9", **changes):
    if kind == "insurance":
        changes.setdefault("expires_on", EXPIRES)
    response = upload(client, kind, **changes)
    assert response.status_code == 201, response.text
    return response.json()["document"]


def listed(client):
    response = client.get("/api/portal/documents")
    assert response.status_code == 200, response.text
    return response.json()["documents"]


def download(client, document_id):
    return client.get(f"/api/documents/{document_id}/file")


def stored_documents(vendor_id):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM documents WHERE vendor_id = %s ORDER BY id", (vendor_id,)).fetchall()


# Upload

@pytest.mark.parametrize("kind", KINDS)
def test_each_of_the_three_documents_can_be_uploaded_and_opened_again(vendor, kind):
    client, vendor_id, user_id = vendor

    document = uploaded(client, kind)

    expires = EXPIRES if kind == "insurance" else None
    assert (document["kind"], document["file_name"], document["expires_on"]) == (kind, "form.pdf", expires)
    assert document["uploaded_at"]
    assert listed(client) == [document]
    [row] = stored_documents(vendor_id)
    assert (row["id"], row["uploaded_by"], bytes(row["content"])) == (document["id"], user_id, PDF)
    assert download(client, document["id"]).content == PDF


@pytest.mark.parametrize("name, content, content_type", [
    ("a.pdf", PDF, "application/pdf"), ("a.png", PNG, "image/png"), ("a.jpg", JPG, "image/jpeg"),
    ("a.jpeg", JPG, "image/jpeg"), ("SCAN.PDF", PDF, "application/pdf"),
])
def test_pdf_jpg_and_png_are_accepted_and_served_safely(vendor, name, content, content_type):
    client = vendor[0]

    # What the browser calls the file is not trusted.
    document = uploaded(client, name=name, content=content, sent_as="text/html")
    response = download(client, document["id"])

    assert response.status_code == 200, response.text
    assert response.content == content
    assert response.headers["content-type"] == content_type
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert name in response.headers["content-disposition"]
    assert "no-store" in response.headers["cache-control"]


@pytest.mark.parametrize("name", ["../../etc/pass.pdf", "C:\\Users\\vic\\form.pdf", "Müller 保険.pdf",
                                  'a"; filename="x.exe.pdf', "a" * 300 + ".pdf"],
                         ids=["path", "windows path", "other letters", "quotes", "very long"])
def test_an_awkward_file_name_is_made_safe(vendor, name):
    client = vendor[0]

    document = uploaded(client, name=name)
    response = download(client, document["id"])

    assert response.status_code == 200, response.text
    assert "/" not in document["file_name"] and "\\" not in document["file_name"]
    assert document["file_name"].lower().endswith(".pdf") and len(document["file_name"]) <= 200
    header = response.headers["content-disposition"]
    assert header.startswith("attachment;")
    assert "../" not in header and "%2f" not in header.lower() and "%5c" not in header.lower()
    assert 'filename="x.exe' not in header


@pytest.mark.parametrize("name, content", [
    ("notes.txt", b"hello"), ("page.html", b"<script>alert(1)</script>"), ("form.docx", b"PK\x03\x04"),
    ("form.exe", PDF), ("form", PDF),  # right content, wrong or no ending
    ("virus.pdf", b"MZ\x90\x00"), ("page.png", b"<html></html>"), ("photo.pdf", PNG), ("scan.jpg", PDF),
    ("empty.pdf", b""),
])
def test_other_and_disguised_files_are_refused_and_nothing_is_saved(company, vendor, name, content):
    client, vendor_id, _ = vendor

    response = upload(client, name=name, content=content)

    assert response.status_code == 400, response.text
    assert list(response.json()["fields"]) == ["file"]
    assert "PDF" in response.json()["fields"]["file"] or content == b""
    assert stored_documents(vendor_id) == [] and history(company[2]) == []


def test_a_file_of_exactly_10_mb_is_accepted(vendor):
    client = vendor[0]
    content = PDF + b"0" * (LIMIT - len(PDF))

    document = uploaded(client, content=content)

    assert download(client, document["id"]).content == content


def test_a_file_one_byte_over_10_mb_is_refused(company, vendor):
    client, vendor_id, _ = vendor

    response = upload(client, content=PDF + b"0" * (LIMIT + 1 - len(PDF)))

    assert response.status_code == 400, response.text
    assert "10 MB" in response.json()["fields"]["file"]
    assert stored_documents(vendor_id) == [] and history(company[2]) == []


def test_sending_no_file_is_refused_beside_the_field(vendor):
    client, vendor_id, _ = vendor

    response = upload(client, content=None)

    assert response.status_code == 400, response.text
    assert list(response.json()["fields"]) == ["file"]
    assert stored_documents(vendor_id) == []


@pytest.mark.parametrize("expires_on", [None, "", "soon", "2027-02-30", "01/05/2027"])
def test_an_insurance_certificate_needs_a_real_expiry_date(vendor, expires_on):
    client, vendor_id, _ = vendor

    response = upload(client, "insurance", expires_on=expires_on)

    assert response.status_code == 400, response.text
    assert list(response.json()["fields"]) == ["expires_on"]
    assert stored_documents(vendor_id) == []


def test_a_past_expiry_date_is_accepted(vendor):
    assert uploaded(vendor[0], "insurance", expires_on="2020-01-31")["expires_on"] == "2020-01-31"


@pytest.mark.parametrize("kind", ["w9", "safety"])
def test_only_insurance_keeps_an_expiry_date(vendor, kind):
    assert uploaded(vendor[0], kind, expires_on=EXPIRES)["expires_on"] is None


def test_an_unknown_kind_of_document_is_refused(vendor):
    client, vendor_id, _ = vendor

    response = upload(client, "passport")

    assert response.status_code == 404, response.text
    assert response.json()["error"]
    assert stored_documents(vendor_id) == []


def test_an_upload_without_the_app_header_is_refused(vendor):
    client, vendor_id, _ = vendor
    del client.headers["X-Requested-With"]

    assert upload(client).status_code == 403
    assert stored_documents(vendor_id) == []


# Versions and history

def test_a_new_version_keeps_the_old_one(vendor):
    client = vendor[0]
    old = uploaded(client, "insurance", name="old.pdf", expires_on="2026-01-01")
    newer = PDF + b"newer"

    new = uploaded(client, "insurance", name="new.pdf", content=newer)

    assert listed(client) == [new, old]  # newest first
    assert download(client, old["id"]).content == PDF
    assert download(client, new["id"]).content == newer


def test_each_upload_is_recorded_with_who_and_which_document(company, vendor):
    client, vendor_id, user_id = vendor

    for kind in KINDS:
        uploaded(client, kind)

    entries = history(company[2])
    assert [(entry["vendor_id"], entry["user_id"], entry["who"]) for entry in entries] == [
        (vendor_id, user_id, "Sam")] * 3
    for entry, label in zip(entries, ("insurance", "w-9", "safety")):
        assert label in entry["what"].lower()


# Who may upload and open

@pytest.mark.parametrize("role", ["admin", "reviewer"])
def test_staff_of_the_same_company_can_open_a_vendors_file(company, vendor, new_client, domain, role):
    admin, _, company_id = company
    document = uploaded(vendor[0])
    staff = admin
    if role == "reviewer":
        add_user(company_id, f"rae@{domain}", role)
        staff = signed_in(new_client, f"rae@{domain}")

    response = download(staff, document["id"])

    assert response.status_code == 200, response.text
    assert response.content == PDF


def test_another_vendor_cannot_see_or_open_the_file(company, vendor, new_client, domain):
    document = uploaded(vendor[0])
    vendor_login(company[2], f"nel@{domain}")
    neighbour = signed_in(new_client, f"nel@{domain}")

    response = download(neighbour, document["id"])

    assert response.status_code == 404, response.text
    assert PDF not in response.content and "form.pdf" not in response.text
    assert listed(neighbour) == []


@pytest.mark.parametrize("role", ["admin", "reviewer", "vendor"])
def test_another_company_cannot_open_the_file(vendor, new_client, domain, role):
    document = uploaded(vendor[0])
    other = new_client()
    other_id = sign_up(other, domain, company_name="Other Build", email=f"bea@{domain}")["company"]["id"]
    if role == "reviewer":
        add_user(other_id, f"rex@{domain}", role)
        other = signed_in(new_client, f"rex@{domain}")
    elif role == "vendor":
        vendor_login(other_id, f"sol@{domain}")
        other = signed_in(new_client, f"sol@{domain}")

    response = download(other, document["id"])

    assert response.status_code == 404, response.text
    assert PDF not in response.content and "form.pdf" not in response.text
    # The same answer as for a file that does not exist, so it gives nothing away.
    assert response.json() == download(other, 999_999_999).json()


def test_a_signed_out_person_cannot_upload_list_or_open(vendor, new_client):
    document = uploaded(vendor[0])
    stranger = new_client()

    for response in (upload(stranger), stranger.get("/api/portal/documents"), download(stranger, document["id"])):
        assert response.status_code == 401, response.text
        assert PDF not in response.content


@pytest.mark.parametrize("role", ["admin", "reviewer"])
def test_staff_cannot_upload_as_a_vendor(company, new_client, domain, role):
    admin, _, company_id = company
    staff = admin
    if role == "reviewer":
        add_user(company_id, f"rae@{domain}", role)
        staff = signed_in(new_client, f"rae@{domain}")

    for response in (upload(staff), staff.get("/api/portal/documents")):
        assert response.status_code == 403, response.text
    assert history(company_id) == []


def test_a_removed_vendor_can_no_longer_upload_or_open(company, vendor):
    client, vendor_id, _ = vendor
    document = uploaded(client)
    assert remove(company[0], vendor_id).status_code == 200

    assert upload(client).status_code == 401
    assert download(client, document["id"]).status_code == 401
    assert len(stored_documents(vendor_id)) == 1


# The screen

@pytest.mark.parametrize("kind", KINDS)
def test_the_portal_has_a_labelled_upload_form_for_each_document(client, kind):
    page = Page(client.get("/").text)
    inside = [(tag, attrs) for tag, attrs, owner in page.tags if owner == f"upload-{kind}"]
    assert inside, f"upload-{kind} is missing"
    labelled = {attrs.get("for") for tag, attrs in inside if tag == "label"}
    ids = {attrs.get("id") for _, attrs in inside}
    controls = {attrs.get("name"): attrs for tag, attrs in inside if tag == "input"}
    assert set(controls) == ({"file", "expires_on"} if kind == "insurance" else {"file"})
    assert controls["file"]["type"] == "file"
    assert set(controls["file"]["accept"].split(",")) >= {".pdf", ".jpg", ".jpeg", ".png"}
    if kind == "insurance":
        assert controls["expires_on"]["type"] == "date"
    for attrs in controls.values():
        assert attrs["id"] in labelled
        assert set(attrs["aria-describedby"].split()) <= ids
    assert [attrs for tag, attrs in inside if tag == "button" and attrs.get("type", "submit") == "submit"]


def test_the_portal_script_uploads_and_lists_the_documents(client):
    script = client.get("/static/js/portal.js").text

    assert "portal/documents" in script
    assert "versionItem(" in script
    assert "/file" in client.get("/static/js/shared.js").text  # each version can be opened
