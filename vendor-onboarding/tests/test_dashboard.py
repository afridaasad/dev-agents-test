"""The dashboard: counts by status, documents waiting for review and certificates expiring soon.

GET api/dashboard answers {"statuses": {every status: vendors}, "waiting_for_review": documents,
"expiring_soon": vendors}. On the page each number is a link marked data-count="<status>",
"waiting_for_review" or "expiring_soon", and its address is the list that the number counts.
Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
from urllib.parse import parse_qs, urlsplit

import pytest

from test_auth import (add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_up)
from test_pages import Page
from test_review import queue
from test_status import STATUSES
from test_team import company, signed_in  # noqa: F401 (fixture)
from test_vendor_list import PAGE, certificate, insert, listed, with_status

NOTHING = {"statuses": dict.fromkeys(STATUSES, 0), "waiting_for_review": 0, "expiring_soon": 0}


def dashboard(client):
    response = client.get("/api/dashboard")
    assert response.status_code == 200, response.text
    return response.json()


def seed(company_id):
    """Vendors of every status, with the cases that are easy to count wrongly."""
    for status in STATUSES:
        with_status(company_id, f"{status} Ltd", status)
    for number in range(PAGE + 1):  # more than one page of the list
        insert(company_id, f"Invited {number:02}")
    for expires in (0, 30, 31):  # either side of the 30 days
        certificate(company_id, f"Expires in {expires}", expires)
    # Only the newest version counts.
    insert(company_id, "Renewed Ltd", joined=True,
           documents=[("insurance", 5, None), ("insurance", 365, None)])
    insert(company_id, "Removed Ltd", joined=True, removed=True, documents=[("insurance", 5, None)])


SEEDED = {
    "statuses": {"Invited": PAGE + 2, "In progress": 5, "Waiting for review": 1, "Changes needed": 1,
                 "Approved": 1, "Expired": 1},
    "waiting_for_review": 7,
    "expiring_soon": 2,
}


def number_links(client):
    """{what is counted: (list it opens, choices for that list)}, as the page links them."""
    links = {}
    for tag, attrs, _ in Page(client.get("/").text).tags:
        if "data-count" in attrs:
            assert tag == "a", "each number has to open its list, by mouse or keyboard"
            assert attrs["data-count"] not in links
            assert attrs["href"].startswith("#/")
            address = urlsplit(attrs["href"][2:])
            links[attrs["data-count"]] = (address.path, {k: v for k, [v] in parse_qs(address.query).items()})
    return links


# The numbers

def test_a_new_company_sees_zero_for_everything(company):
    assert dashboard(company[0]) == NOTHING


def test_the_numbers_count_vendors_and_waiting_documents(company):
    admin, _, company_id = company
    seed(company_id)

    assert dashboard(admin) == SEEDED


def test_each_number_equals_the_length_of_the_list_it_links_to(company):
    admin, _, company_id = company
    seed(company_id)
    shown = dashboard(admin)
    counts = {**shown["statuses"], "waiting_for_review": shown["waiting_for_review"],
              "expiring_soon": shown["expiring_soon"]}
    links = number_links(admin)

    assert set(links) == set(counts)
    for name, (page, choices) in links.items():
        if page == "review":
            length = len(queue(admin))
        else:
            assert page == "vendors", name
            length = listed(admin, **choices)["total"]
        assert counts[name] == length, name


def test_each_number_links_to_its_own_list(client):
    expected = {status: ("vendors", {"status": status}) for status in STATUSES}
    expected["waiting_for_review"] = ("review", {})
    expected["expiring_soon"] = ("vendors", {"expiring": "soon"})

    assert number_links(client) == expected


# Who sees them

def test_another_companys_vendors_and_documents_are_not_counted(company, new_client, domain):
    other = new_client()
    other_id = sign_up(other, domain, email=f"bea@{domain}")["company"]["id"]
    seed(other_id)

    assert dashboard(company[0]) == NOTHING
    assert dashboard(other) == SEEDED


def test_a_reviewer_sees_the_same_numbers(company, new_client, domain):
    seed(company[2])
    add_user(company[2], f"rae@{domain}", "reviewer")

    assert dashboard(signed_in(new_client, f"rae@{domain}")) == SEEDED


@pytest.mark.parametrize("role, code", [("vendor", 403), (None, 401)])
def test_vendors_and_signed_out_people_cannot_read_the_dashboard(company, new_client, domain, role, code):
    if role:
        add_user(company[2], f"sam@{domain}", role)
        client = signed_in(new_client, f"sam@{domain}")
    else:
        client = new_client()

    response = client.get("/api/dashboard")

    assert response.status_code == code
    assert "statuses" not in response.json()


# The screen

def test_the_dashboard_has_loading_empty_and_error_states(client):
    page = Page(client.get("/").text)
    by_id = {attrs["id"]: attrs for _, attrs, _ in page.tags if "id" in attrs}

    for name in ("dashboard-loading", "dashboard-error", "dashboard-retry", "dashboard-empty",
                 "dashboard-counts"):
        assert name in by_id, name
        if name != "dashboard-retry":
            assert "hidden" in by_id[name], name  # the script shows the one that fits
    assert by_id["dashboard-error"].get("role") == "alert"


def test_the_script_loads_the_numbers(client):
    response = client.get("/static/js/dashboard.js")

    assert response.status_code == 200
    assert 'api("dashboard")' in response.text
