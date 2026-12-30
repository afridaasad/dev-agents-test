"""The vendor list: search, filter, sort, pages of 25, and the certificates expiring in 30 days.

GET api/vendors?search=&status=&trade=&expiring=soon&sort=&order=&page=
answers {"vendors": [...], "total": rows that match, "page": n, "pages": n}.
Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
import pytest

import db
from test_auth import (add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_up)
from test_documents import KINDS
from test_pages import Page
from test_status import STATUSES, day
from test_team import company, signed_in  # noqa: F401 (fixture)

PAGE = 25


def insert(company_id, name, *, contact="Vic Vendor", trade="Plumbing", trades=(), joined=False, address="",
           documents=(), removed=False):
    """A vendor put straight into the database, which is quicker than going through the screens.

    documents are (kind, expiry day counted from today or None, decision or None), oldest first.
    """
    with db.connect() as conn:
        vendor_id = conn.execute(
            "INSERT INTO vendors (company_id, company_name, contact_name, email, phone, trade, address, tax_id,"
            " trades, removed_at) VALUES (%s, %s, %s, 'v' || gen_random_uuid() || '@vendor.test', '555', %s,"
            " %s, %s, %s, CASE WHEN %s THEN now() END) RETURNING id",
            (company_id, name, contact, trade, address, address and "12-345", list(trades), removed)).fetchone()["id"]
        if joined:  # a password is what moves a vendor past Invited
            conn.execute("INSERT INTO users (company_id, vendor_id, name, email, role, password_hash)"
                         " SELECT company_id, id, contact_name, email, 'vendor', 'unused' FROM vendors WHERE id = %s",
                         (vendor_id,))
        for kind, expires, decision in documents:
            conn.execute(
                "INSERT INTO documents (vendor_id, kind, file_name, content_type, content, expires_on, decision)"
                " VALUES (%s, %s, 'a.pdf', 'application/pdf', ''::bytea, %s, %s)",
                (vendor_id, kind, None if expires is None else day(expires), decision))
    return vendor_id


def with_status(company_id, name, status, **more):
    """A vendor whose saved details work out to this status."""
    expires = -1 if status == "Expired" else 365
    decision = {"Approved": "approved", "Changes needed": "rejected", "Expired": "approved"}.get(status)
    documents = [(kind, expires if kind == "insurance" else None, decision) for kind in KINDS]
    if status in ("Invited", "In progress"):
        documents = []
    return insert(company_id, name, joined=status != "Invited", address="1 Main St", trades=["Plumbing"],
                  documents=documents, **more)


def certificate(company_id, name, expires, decision=None):
    return insert(company_id, name, joined=True, documents=[("insurance", expires, decision)])


def listed(client, **query):
    response = client.get("/api/vendors", params=query)
    assert response.status_code == 200, response.text
    return response.json()


def names(client, **query):
    return [vendor["company_name"] for vendor in listed(client, **query)["vendors"]]


# What is listed

def test_each_row_shows_the_vendor_with_its_status_and_expiry_date(company):
    admin, _, company_id = company
    vendor_id = with_status(company_id, "Pipes Ltd", "Approved")

    body = listed(admin)

    assert (body["total"], body["page"], body["pages"]) == (1, 1, 1)
    [row] = body["vendors"]
    assert {key: row[key] for key in ("id", "company_name", "contact_name", "trade", "status", "expires_on")} == {
        "id": vendor_id, "company_name": "Pipes Ltd", "contact_name": "Vic Vendor", "trade": "Plumbing",
        "status": "Approved", "expires_on": day(365)}
    assert row["email"] and row["phone"] == "555"
    assert "tax_id" not in row  # not needed on the list


def test_an_empty_list_is_one_empty_page(company):
    assert listed(company[0]) == {"vendors": [], "total": 0, "page": 1, "pages": 1}


def test_removed_vendors_are_not_listed(company):
    admin, _, company_id = company
    insert(company_id, "Gone Ltd", removed=True)

    assert listed(admin)["total"] == 0


@pytest.mark.parametrize("query", [
    {}, {"search": "Secret"}, {"status": "Invited"}, {"trade": "Roofing"}, {"expiring": "soon"},
    {"sort": "status", "order": "desc"},
])
def test_only_the_own_companys_vendors_are_listed(company, new_client, domain, query):
    admin, _, company_id = company
    other = new_client()
    other_id = sign_up(other, domain, email=f"bea@{domain}")["company"]["id"]
    insert(other_id, "Secret Roofing", trade="Roofing")
    insert(other_id, "Secret Cover", documents=[("insurance", 5, None)])

    body = listed(admin, **query)

    assert (body["vendors"], body["total"]) == ([], 0)
    assert listed(other, **query)["total"] > 0


def test_a_reviewer_can_read_the_list(company, new_client, domain):
    insert(company[2], "Pipes Ltd")
    add_user(company[2], f"rae@{domain}", "reviewer")

    assert names(signed_in(new_client, f"rae@{domain}")) == ["Pipes Ltd"]


@pytest.mark.parametrize("role, code", [("vendor", 403), (None, 401)])
def test_vendors_and_signed_out_people_cannot_read_the_list(company, new_client, domain, role, code):
    if role:
        add_user(company[2], f"sam@{domain}", role)
        client = signed_in(new_client, f"sam@{domain}")
    else:
        client = new_client()

    response = client.get("/api/vendors")

    assert response.status_code == code
    assert "vendors" not in response.json()


# Search by name

@pytest.mark.parametrize("search, found", [
    ("Acme", ["Acme Pipes"]), ("aCmE", ["Acme Pipes"]), ("pip", ["Acme Pipes"]), ("  acme  ", ["Acme Pipes"]),
    ("nora", ["Bolt Electric"]),  # the contact's name
    ("", ["Acme Pipes", "Bolt Electric"]), ("zzz", []),
])
def test_search_finds_part_of_the_company_or_contact_name(company, search, found):
    admin, _, company_id = company
    insert(company_id, "Acme Pipes")
    insert(company_id, "Bolt Electric", contact="Nora Watts")

    body = listed(admin, search=search)

    assert [vendor["company_name"] for vendor in body["vendors"]] == found
    assert body["total"] == len(found)


@pytest.mark.parametrize("search, found", [
    ("%", ["100% Paint"]), ("_", ["A_B Steel"]), ("\\", ["C\\D Roofing"]), ("O'Neil", ["O'Neil Masonry"]),
])
def test_search_text_is_taken_literally(company, search, found):
    admin, _, company_id = company
    for name in ("100% Paint", "A_B Steel", "C\\D Roofing", "O'Neil Masonry"):
        insert(company_id, name)

    assert names(admin, search=search) == found


# Filters

@pytest.mark.parametrize("status", STATUSES)
def test_filter_by_status(company, status):
    admin, _, company_id = company
    for each in STATUSES:
        with_status(company_id, f"{each} Ltd", each)

    body = listed(admin, status=status)

    assert [(v["company_name"], v["status"]) for v in body["vendors"]] == [(f"{status} Ltd", status)]
    assert body["total"] == 1


def test_filter_by_trade_finds_the_main_trade_and_the_trades_the_vendor_chose(company):
    admin, _, company_id = company
    insert(company_id, "Main Ltd", trade="Roofing")
    insert(company_id, "Chosen Ltd", trade="Plumbing", trades=["Steel", "Roofing"])
    insert(company_id, "Other Ltd", trade="Plumbing", trades=["Steel"])

    assert names(admin, trade="Roofing") == ["Chosen Ltd", "Main Ltd"]


def test_search_and_filters_work_together(company):
    admin, _, company_id = company
    with_status(company_id, "Acme Roofing", "Approved", trade="Roofing")
    with_status(company_id, "Acme Plumbing", "Approved")
    with_status(company_id, "Bolt Roofing", "Approved", trade="Roofing")
    with_status(company_id, "Acme Invited", "Invited", trade="Roofing")

    assert names(admin, search="acme", status="Approved", trade="Roofing") == ["Acme Roofing"]


# Certificates expiring in 30 days

@pytest.mark.parametrize("expires, soon", [(-1, False), (0, True), (1, True), (30, True), (31, False)])
def test_expiring_soon_runs_from_today_to_30_days_ahead(company, expires, soon):
    admin, _, company_id = company
    certificate(company_id, "Pipes Ltd", expires)

    assert names(admin, expiring="soon") == (["Pipes Ltd"] if soon else [])


def test_expiring_soon_goes_by_the_newest_certificate_that_was_not_rejected(company):
    admin, _, company_id = company
    insert(company_id, "Renewed Ltd", documents=[("insurance", 5, "approved"), ("insurance", 365, None)])
    insert(company_id, "Refused Renewal Ltd", documents=[("insurance", 5, "approved"),
                                                         ("insurance", 365, "rejected")])
    certificate(company_id, "Refused Ltd", 5, "rejected")
    insert(company_id, "Nothing Ltd")

    body = listed(admin, expiring="soon")

    assert [(v["company_name"], v["expires_on"]) for v in body["vendors"]] == [("Refused Renewal Ltd", day(5))]


# Sort

def sortable(company_id):
    """Three vendors that come out in a different order for each column."""
    certificate(company_id, "beta", 10)
    with_status(company_id, "Alpha", "Invited", contact="Zed", trade="Steel")
    insert(company_id, "gamma", contact="amy", trade="Concrete", joined=True, address="1 Main St",
           trades=["Concrete"], documents=[("insurance", -5, None)])


@pytest.mark.parametrize("sort, ascending", [
    ("company_name", ["Alpha", "beta", "gamma"]),  # capitals make no difference
    ("contact_name", ["gamma", "beta", "Alpha"]),
    ("trade", ["gamma", "beta", "Alpha"]),
    ("status", ["gamma", "beta", "Alpha"]),  # Expired, In progress, Invited
])
def test_sort_by_each_column_both_ways(company, sort, ascending):
    admin, _, company_id = company
    sortable(company_id)

    assert names(admin, sort=sort) == ascending
    assert names(admin, sort=sort, order="asc") == ascending
    assert names(admin, sort=sort, order="desc") == ascending[::-1]


def test_sort_by_expiry_date_puts_vendors_without_one_last(company):
    admin, _, company_id = company
    sortable(company_id)

    assert names(admin, sort="expires_on") == ["gamma", "beta", "Alpha"]
    assert names(admin, sort="expires_on", order="desc") == ["beta", "gamma", "Alpha"]


def test_the_list_is_sorted_by_company_name_unless_asked_otherwise(company):
    admin, _, company_id = company
    sortable(company_id)

    assert names(admin) == ["Alpha", "beta", "gamma"]


# Pages of 25

def many(company_id, count):
    return [insert(company_id, f"Vendor {number:02}") for number in range(1, count + 1)]


@pytest.mark.parametrize("count, sizes", [(PAGE, [PAGE]), (PAGE + 1, [PAGE, 1])])
def test_a_page_holds_25_vendors(company, count, sizes):
    admin, _, company_id = company
    ids = many(company_id, count)

    pages = [listed(admin, page=number) for number in range(1, len(sizes) + 1)]

    assert [len(body["vendors"]) for body in pages] == sizes
    assert [(body["total"], body["page"], body["pages"]) for body in pages] == [
        (count, number, len(sizes)) for number in range(1, len(sizes) + 1)]
    assert [vendor["id"] for body in pages for vendor in body["vendors"]] == ids


def test_vendors_that_sort_the_same_are_never_repeated_or_skipped_between_pages(company):
    admin, _, company_id = company
    ids = [insert(company_id, "Same Ltd") for _ in range(PAGE + 1)]

    seen = [vendor["id"] for number in (1, 2) for vendor in listed(admin, sort="status", page=number)["vendors"]]

    assert sorted(seen) == ids


def test_a_page_past_the_end_is_empty_but_still_says_how_many_there_are(company):
    admin, _, company_id = company
    many(company_id, 2)

    assert listed(admin, page=3) == {"vendors": [], "total": 2, "page": 3, "pages": 1}


def test_filters_apply_before_the_list_is_split_into_pages(company):
    admin, _, company_id = company
    many(company_id, PAGE)
    insert(company_id, "Zulu Roofing", trade="Roofing")

    body = listed(admin, trade="Roofing")

    assert ([v["company_name"] for v in body["vendors"]], body["total"], body["pages"]) == (["Zulu Roofing"], 1, 1)


# Input checked on the server

@pytest.mark.parametrize("query", [
    {"status": "Done"}, {"trade": "Dragon taming"}, {"expiring": "later"}, {"sort": "tax_id"},
    {"sort": "company_name; DROP TABLE vendors"}, {"order": "sideways"}, {"page": "0"}, {"page": "-1"},
    {"page": "two"}, {"page": "9" * 30}, {"search": "x" * 201}, {"search": "a\x00"},
])
def test_a_choice_that_does_not_exist_is_refused_plainly(company, query):
    response = company[0].get("/api/vendors", params=query)

    assert response.status_code == 400
    assert response.json()["error"]


# The screen

def test_the_search_and_filters_have_labels_and_offer_every_choice(client):
    page = Page(client.get("/").text)
    inside = [(tag, attrs) for tag, attrs, owner in page.tags if owner == "vendor-filters"]
    assert inside, "vendor-filters is missing"
    controls = {attrs.get("name"): attrs for tag, attrs in inside if tag in ("input", "select")}
    labelled = {attrs.get("for") for tag, attrs in inside if tag == "label"}
    assert set(controls) == {"search", "status", "trade", "expiring", "sort", "order"}
    assert all(attrs["id"] in labelled for attrs in controls.values())
    offered = {attrs.get("value") for tag, attrs in inside if tag == "option"}
    assert set(STATUSES) <= offered
    assert {"Plumbing", "Roofing", "Other", "company_name", "contact_name", "trade", "status", "expires_on",
            "asc", "desc"} <= offered


def test_the_list_has_loading_empty_error_and_page_controls(client):
    page = Page(client.get("/").text)
    by_id = {attrs["id"]: attrs for _, attrs, _ in page.tags if "id" in attrs}

    for name in ("vendor-list", "vendor-list-loading", "vendor-list-empty", "vendor-list-error",
                 "vendor-list-retry", "vendor-page-info", "vendor-previous", "vendor-next"):
        assert name in by_id, name
    assert by_id["vendor-list-error"].get("role") == "alert"
    assert "not available yet" not in client.get("/").text


def test_the_script_loads_the_list_and_links_to_each_vendor(client):
    script = client.get("/static/js/vendors.js").text

    for word in ("vendors?", "#/vendor/", "status-", "vendor-list-empty", "vendor-next"):
        assert word in script, word
