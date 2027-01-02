"""Chunk 13, Safety: a customer never sees another's data and one owner never sees another's, even by
changing an address. APP_GUIDE.md tells an outsider how to use the app and set up test data.

The guide's "## Test data" section gives its steps in order, each written as `POST api/...` with `{json}`."""
import json
import re
import secrets
from datetime import date
from pathlib import Path

import pytest

import app as application
from test_auth import rows
from test_close_month import MAY, acme, client, clock, closed, owner, starter, use  # noqa: F401
from test_customers import accept, token_of
from test_customers import add as add_customer
from test_history import OTHER, Page, browser, sign_up
from test_plans import STARTER
from test_plans import add as add_plan
from test_usage import body as usage_body

JUNE_DAY = "2025-06-05"
NOWHERE = 999999999
GUIDE = Path(__file__).resolve().parents[1] / "APP_GUIDE.md"
KEPT = ("plans", "customers", "customer_plans", "invites", "usage_entries", "invoices", "invoice_lines",
        "history")
# Every address that names a record: the kind of record, and something valid to send where it is a change.
RECORD_ADDRESSES = {
    ("get", "/api/customers/{customer_id}"): ("customer", None),
    ("get", "/api/customers/{customer_id}/summary"): ("customer", None),
    ("post", "/api/customers/{customer_id}/plan"): ("customer", "other plan"),
    ("post", "/api/customers/{customer_id}/invite"): ("customer", {}),
    ("post", "/api/plans/{plan_id}"): ("plan", STARTER),
    ("post", "/api/plans/{plan_id}/delete"): ("plan", {}),
    ("post", "/api/usage/{entry_id}/cancel"): ("entry", {"reason": "not mine"}),
    ("get", "/api/invoices/{invoice_id}"): ("invoice", None),
    ("post", "/api/invoices/{invoice_id}/paid"): ("invoice", {"paid": True}),
    ("get", "/api/my/invoices/{invoice_id}"): ("invoice", None),
}


def everything():
    return {table: sorted(rows(table)) for table in KEPT}


def admin_of(customer):
    visitor = browser()
    assert accept(visitor, token_of(customer)).status_code == 200
    return visitor


@pytest.fixture
def mine(owner, acme, starter):
    """The first owner's records: May invoiced, and some use in June that could still be cancelled."""
    use(owner, acme, "calls", 1003)
    [invoice] = closed(owner)
    entry = use(owner, acme, "calls", 800, JUNE_DAY)
    return {"plan": starter, "customer": acme, "entry": entry, "invoice": invoice}


@pytest.fixture
def second_owner(mine):
    """Another owner with a plan and a customer of their own."""
    visitor = browser()
    sign_up(visitor, OTHER)
    plan = add_plan(visitor, name="Elsewhere")
    customer = add_customer(visitor, plan, name="Other Co", email="c@other.example",
                            customer_since="2025-05-01")
    return {"browser": visitor, "plan": plan, "customer": customer}


@pytest.fixture
def second_customer(owner, starter, mine):
    """The admin of another customer of the same owner."""
    customer = add_customer(owner, starter, name="Beta Co", email="b@beta.example",
                            customer_since="2025-05-01")
    return admin_of(customer)


def send(visitor, address, record_id, sent):
    method, path = address
    url = re.sub(r"\{\w+\}", str(record_id), path)
    return visitor.get(url) if method == "get" else visitor.post(url, json=sent)


def tried(visitor, mine, address, other_plan=None):
    """The answers for the first owner's record and for one that does not exist."""
    kind, sent = RECORD_ADDRESSES[address]
    if sent == "other plan":
        sent = {"plan_id": (other_plan or mine["plan"])["id"]}
    return [send(visitor, address, record_id, sent) for record_id in (mine[kind]["id"], NOWHERE)]


def assert_tells_nothing(answers, status):
    """Refused, and worded the same whether or not the record exists."""
    real, missing = answers
    assert (real.status_code, missing.status_code) == (status, status), real.text
    assert real.json() == missing.json()
    assert "Acme" not in real.text and "Starter" not in real.text


def test_every_address_that_names_a_record_is_checked_here():
    named = {(method, path) for path, methods in application.app.openapi()["paths"].items() if "{" in path
             for method in methods}

    assert named == set(RECORD_ADDRESSES)


@pytest.mark.parametrize("address", RECORD_ADDRESSES, ids=" ".join)
def test_a_second_owner_gets_nothing_from_a_record_address(mine, second_owner, address):
    before = everything()

    answers = tried(second_owner["browser"], mine, address, second_owner["plan"])

    # The admin's addresses are closed to every owner.
    assert_tells_nothing(answers, 403 if address[1].startswith("/api/my/") else 404)
    assert everything() == before


@pytest.mark.parametrize("address", RECORD_ADDRESSES, ids=" ".join)
def test_a_second_customer_gets_nothing_from_a_record_address(mine, second_customer, address):
    before = everything()

    answers = tried(second_customer, mine, address)

    assert_tells_nothing(answers, 404 if address[1].startswith("/api/my/") else 403)
    assert everything() == before


@pytest.mark.parametrize("address", RECORD_ADDRESSES, ids=" ".join)
def test_nobody_signed_in_gets_nothing_from_a_record_address(mine, address):
    before = everything()

    assert_tells_nothing(tried(browser(), mine, address), 401)
    assert everything() == before


def test_a_second_owner_cannot_use_the_first_owners_records_in_what_they_send(mine, second_owner):
    visitor = second_owner["browser"]
    before = everything()

    responses = [
        visitor.post("/api/customers", json={"name": "Sneaky", "email": "s@other.example",
                                             "plan_id": mine["plan"]["id"]}),
        visitor.post(f"/api/customers/{second_owner['customer']['id']}/plan",
                     json={"plan_id": mine["plan"]["id"]}),
        visitor.post("/api/usage", json=usage_body(mine["customer"], date=JUNE_DAY)),
    ]

    assert [response.status_code for response in responses] == [404, 404, 404]
    assert everything() == before


def test_a_second_owners_lists_and_figures_hold_only_their_own(mine, second_owner):
    visitor = second_owner["browser"]
    addresses = [
        "/api/plans", "/api/customers", f"/api/customers?plan={mine['plan']['id']}", "/api/usage",
        f"/api/usage?customer={mine['customer']['id']}", "/api/invoices", f"/api/invoices?month={MAY}",
        "/api/invoices/export.csv", "/api/history", "/api/dashboard",
    ]

    for address in addresses:
        response = visitor.get(address)
        assert response.status_code == 200, address
        for theirs in ("Acme", "Starter", "owner@example.com"):
            assert theirs not in response.text, (address, theirs)
    assert visitor.get("/api/dashboard").json()["overdue_total"] == "0.00"


def test_a_second_owner_closing_a_month_invoices_only_their_own_customers(owner, mine, second_owner):
    before = owner.get("/api/invoices").json()

    made = closed(second_owner["browser"])

    assert [each["customer_name"] for each in made] == ["Other Co"]
    assert owner.get("/api/invoices").json() == before


# The guide

def guide_section(title):
    text = GUIDE.read_text(encoding="utf-8")
    assert f"\n## {title}\n" in text, f"APP_GUIDE.md has no '{title}' section"
    return text.split(f"\n## {title}\n")[1].split("\n## ")[0]


def test_the_guide_lists_every_address():
    text = GUIDE.read_text(encoding="utf-8")
    for path, methods in application.app.openapi()["paths"].items():
        if path == "/":
            continue
        written = re.escape(re.sub(r"\{\w+\}", "{id}", path.lstrip("/")))
        for method in methods:
            assert re.search(rf"`{method.upper()} {written}[`?]", text), f"{method.upper()} {path}"


def test_the_guide_names_every_field_button_and_column(client):
    text = GUIDE.read_text(encoding="utf-8")
    html = client.get("/").text
    names = {" ".join(name.split()) for name in re.findall(r"<(?:label|button|th)\b[^>]*>([^<]+)<", html)}
    links = {attrs["href"] for tag, attrs in Page(html).tags
             if tag == "a" and attrs.get("href", "").startswith("#/")}

    assert [name for name in sorted(names) if name not in text] == []
    assert [link for link in sorted(links) if f"`{link}`" not in text and link != "#/"] == []


def test_the_guide_says_what_another_account_gets():
    section = guide_section("Who can see what").lower()

    for words in ("second owner", "second customer", "not found", "403", "401"):
        assert words in section, words


def test_following_the_guides_test_data_steps_works(client, clock):
    """Two owners, two customers, a signed-in admin and an overdue invoice, from the guide alone."""
    clock(date(2026, 12, 31))
    steps = re.findall(r"`POST (api/[a-z/]+)`\s+with\s+`(\{[^`]*\})`", guide_section("Test data"))
    owners, admins, plan_id, customer = [], [], None, None
    customers = []

    for address, written in steps:
        sent = json.loads(written)
        assert "password" not in sent, "the guide must not hold a password"
        if address in ("api/signup", "api/invite"):
            sent["password"] = secrets.token_urlsafe(12)  # the reader chooses their own
        if address == "api/signup":
            owners.append(browser())
            visitor = owners[-1]
        elif address == "api/invite":
            admins.append(browser())
            visitor = admins[-1]
            sent["token"] = token_of(customer)
        else:
            visitor = owners[0]
        if "plan_id" in sent:
            sent["plan_id"] = plan_id
        if "customer_id" in sent:
            sent["customer_id"] = customers[0]["id"]
        response = visitor.post(f"/{address}", json=sent)
        assert response.status_code in (200, 201), (address, response.text)
        if address == "api/plans":
            plan_id = response.json()["id"]
        if address == "api/customers":
            customer = response.json()
            customers.append(customer)

    assert len(owners) >= 2, "the guide needs a second owner"
    assert len(customers) >= 2, "the guide needs a second customer"
    assert admins, "the guide needs a signed-in customer admin"
    invoices = owners[0].get("/api/invoices").json()["invoices"]
    assert "overdue" in [each["status"] for each in invoices]
    assert owners[1].get("/api/invoices").json()["invoices"] == []
