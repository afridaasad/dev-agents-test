"""Chunk 11, requirement 9 and Safety: a customer admin sees their current usage and their past invoices with
their lines, and can print an invoice. They never see another customer's data, and cannot do what an owner does.

The admin has read-only addresses of their own. Which customer they show comes from the sign-in alone.
GET /api/my/summary answers the current-month summary of GET /api/customers/{id}/summary plus "customer_name".
GET /api/my/invoices?search=&month=&status= answers {"invoices": [...]} as the owner's list does.
GET /api/my/invoices/{id} answers one of those invoices plus its "lines".
The owner's addresses stay closed to an admin, whatever id is put in them."""
from datetime import date

import pytest

from test_close_month import (MAY, PLAN_LINE, TODAY, acme, client, clock, closed, line, owner,  # noqa: F401
                              starter, stored, use)
from test_customers import accept, token_of
from test_customers import add as add_customer
from test_history import OTHER, Page, browser, entries, sign_up
from test_plans import add as add_plan
from test_plans import edit as edit_plan
from test_usage import body as usage_body
from test_usage import cancel

JUNE_DAY = "2025-06-05"
DAY_31 = date(2025, 7, 16)  # 31 days after the invoices closed on TODAY


def admin_of(customer):
    """A browser signed in as the customer's admin, through their invite link."""
    visitor = browser()
    response = accept(visitor, token_of(customer))
    assert response.status_code == 200, response.text
    return visitor


def get(visitor, address, **params):
    response = visitor.get(address, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def my_summary(visitor, **params):
    return get(visitor, "/api/my/summary", **params)


def my_invoices(visitor, **filters):
    return get(visitor, "/api/my/invoices", **filters)["invoices"]


def my_invoice(visitor, invoice_id):
    return get(visitor, f"/api/my/invoices/{invoice_id}")


def months(visitor, **filters):
    return [each["month"] for each in my_invoices(visitor, **filters)]


@pytest.fixture
def beta(owner, starter):
    """A second customer of the same owner."""
    return add_customer(owner, starter, name="Beta Co", email="b@beta.example", customer_since="2025-04-01")


@pytest.fixture
def invoices(owner, acme, beta):
    """May closed for both, with extra use by each, and some use in June."""
    use(owner, acme, "calls", 1003)
    use(owner, beta, "minutes", 507)
    made = {each["customer_name"]: each for each in closed(owner)}
    use(owner, acme, "calls", 800, JUNE_DAY)
    use(owner, beta, "calls", 7, JUNE_DAY)
    return made


@pytest.fixture
def stranger(client):
    """Another owner with a customer and an invoice of their own."""
    other = browser()
    sign_up(other, OTHER)
    plan = add_plan(other, name="Elsewhere")
    customer = add_customer(other, plan, name="Other Co", email="c@other.example", customer_since="2025-05-01")
    [made] = closed(other)
    return {"customer": customer, "invoice": made}


# Own data

def test_an_admin_sees_their_own_current_usage(acme, invoices):
    nothing = {"used": 0, "included": 500, "remaining": 500, "extra": 0, "extra_cost": "0.00", "warning": ""}

    assert my_summary(admin_of(acme)) == {
        "customer_name": "Acme Builders", "month": "2025-06", "plan_name": "Starter",
        "calls": {"used": 800, "included": 1000, "remaining": 200, "extra": 0, "extra_cost": "0.00",
                  "warning": "Near limit"},
        "minutes": nothing, "extra_cost": "0.00",
    }


def test_current_usage_has_the_extra_cost_and_leaves_out_cancelled_entries(owner, acme):
    use(owner, acme, "calls", 1003, JUNE_DAY)
    wrong = use(owner, acme, "calls", 5000, JUNE_DAY)
    assert cancel(owner, wrong["id"]).status_code == 200

    summary = my_summary(admin_of(acme))

    assert (summary["calls"]["used"], summary["calls"]["warning"]) == (1003, "Limit reached")
    assert summary["extra_cost"] == "0.15"


def test_an_admin_lists_only_their_own_invoices(acme, beta, invoices, stranger):
    for customer, total in ((acme, "49.15"), (beta, "51.03")):
        made = invoices[customer["name"]]
        assert my_invoices(admin_of(customer)) == [{
            "id": made["id"], "customer_id": customer["id"], "customer_name": customer["name"], "month": MAY,
            "invoice_date": TODAY.isoformat(), "plan_name": "Starter", "total": total, "status": "unpaid",
        }]


def test_an_admin_sees_an_invoice_with_its_lines(acme, invoices):
    made = invoices["Acme Builders"]

    assert my_invoice(admin_of(acme), made["id"]) == {
        **made, "status": "unpaid",
        "lines": [PLAN_LINE, line("Extra AI calls", 3, "0.05", "0.15")],
    }


def test_a_later_price_change_leaves_the_admins_invoice_as_it_was(owner, acme, starter, invoices):
    admin = admin_of(acme)
    before = my_invoice(admin, invoices["Acme Builders"]["id"])

    assert edit_plan(owner, starter["id"], monthly_price="99.00", name="Dearer").status_code == 200

    assert my_invoice(admin, before["id"]) == before


def test_an_admin_sees_paid_and_overdue(owner, clock, acme, invoices):
    admin, invoice_id = admin_of(acme), invoices["Acme Builders"]["id"]
    clock(DAY_31)
    assert my_invoice(admin, invoice_id)["status"] == "overdue"

    assert owner.post(f"/api/invoices/{invoice_id}/paid", json={"paid": True}).status_code == 200

    assert my_invoice(admin, invoice_id)["status"] == "paid"
    assert my_invoices(admin)[0]["status"] == "paid"


@pytest.mark.parametrize("filters, expected", [
    ({}, ["2025-05", "2025-04"]),
    ({"month": "2025-04"}, ["2025-04"]),
    ({"status": "paid"}, ["2025-04"]),
    ({"status": "unpaid"}, ["2025-05"]),
    ({"search": " STARTER "}, ["2025-05", "2025-04"]),
    ({"search": "beta"}, []),
    ({"search": "' OR '1'='1"}, []),
])
def test_an_admin_can_search_and_filter_their_invoices(owner, acme, beta, filters, expected):
    [april, _] = closed(owner, "2025-04")
    closed(owner, MAY)
    assert owner.post(f"/api/invoices/{april['id']}/paid", json={"paid": True}).status_code == 200

    assert months(admin_of(acme), **filters) == expected


def test_a_new_customers_admin_has_no_invoices_and_no_usage(acme):
    admin = admin_of(acme)

    assert my_invoices(admin) == []
    summary = my_summary(admin)
    assert (summary["calls"]["used"], summary["minutes"]["used"], summary["extra_cost"]) == (0, 0, "0.00")


# Another customer's data

def test_another_customers_invoice_is_not_found(acme, invoices, stranger):
    admin = admin_of(acme)
    for invoice_id in (invoices["Beta Co"]["id"], stranger["invoice"]["id"]):
        response = admin.get(f"/api/my/invoices/{invoice_id}")
        assert response.status_code == 404, response.text
        assert "not found" in response.json()["detail"].lower()
        assert "Beta" not in response.text and "Other Co" not in response.text


@pytest.mark.parametrize("invoice_id", ["999999999", "0", "abc", "-1", "9" * 30])
def test_an_invoice_that_does_not_exist_is_not_found(acme, invoices, invoice_id):
    response = admin_of(acme).get(f"/api/my/invoices/{invoice_id}")
    assert response.status_code == 404, response.text
    assert "invoice" in response.json()["detail"].lower()


def test_naming_another_customer_in_the_address_changes_nothing(acme, beta, invoices):
    admin = admin_of(acme)
    other = {"customer": beta["id"], "customer_id": beta["id"], "id": beta["id"]}

    assert my_summary(admin, **other) == my_summary(admin)
    assert my_invoices(admin, **other) == my_invoices(admin)


@pytest.mark.parametrize("address", ["/api/customers/{}", "/api/customers/{}/summary"])
def test_the_owners_address_tells_an_admin_nothing_about_any_customer(acme, beta, invoices, stranger, address):
    admin = admin_of(acme)
    answers = {(response.status_code, response.text) for response in (
        admin.get(address.format(customer_id))
        for customer_id in (acme["id"], beta["id"], stranger["customer"]["id"], 999999999))}

    [(status, text)] = answers  # the same for their own, another's and one that does not exist
    assert status == 403
    assert "Beta" not in text and "Other Co" not in text


# Owner actions are refused

def test_owner_actions_are_refused_and_change_nothing(owner, acme, beta, starter, invoices):
    admin = admin_of(acme)
    invoice_id = invoices["Acme Builders"]["id"]

    def everything():
        return ([get(owner, address) for address in
                 ("/api/plans", "/api/customers", "/api/usage", "/api/invoices")],
                entries(owner), stored())

    before = everything()
    entry_id = before[0][2]["usage"][0]["id"]
    responses = [admin.get(address) for address in (
        "/api/plans", "/api/customers", "/api/usage", "/api/invoices", "/api/invoices/export.csv",
        "/api/history")]
    responses += [admin.post(address, json=sent) for address, sent in (
        ("/api/plans", {}),
        (f"/api/plans/{starter['id']}", {}),
        (f"/api/plans/{starter['id']}/delete", {}),
        ("/api/customers", {}),
        (f"/api/customers/{acme['id']}/plan", {"plan_id": starter["id"]}),
        (f"/api/customers/{beta['id']}/invite", {}),
        ("/api/usage", usage_body(acme, date=JUNE_DAY)),
        (f"/api/usage/{entry_id}/cancel", {"reason": "mine"}),
        ("/api/invoices/close", {"month": "2025-04"}),
        (f"/api/invoices/{invoice_id}/paid", {"paid": True}),
    )]

    assert [response.status_code for response in responses] == [403] * len(responses)
    assert everything() == before


def test_the_admins_addresses_are_read_only(acme, invoices):
    admin = admin_of(acme)
    for address in ("/api/my/summary", "/api/my/invoices", f"/api/my/invoices/{invoices['Acme Builders']['id']}"):
        assert admin.post(address, json={}).status_code == 405, address


@pytest.mark.parametrize("who, status", [("nobody", 401), ("owner", 403)])
def test_the_admins_addresses_are_for_a_signed_in_admin(owner, acme, invoices, who, status):
    visitor = owner if who == "owner" else browser()
    for address in ("/api/my/summary", "/api/my/invoices", f"/api/my/invoices/{invoices['Acme Builders']['id']}"):
        response = visitor.get(address)
        assert response.status_code == status, address
        assert "Acme" not in response.text


# Screen

def test_page_has_the_admins_usage_invoices_and_print_button(client):
    page = Page(client.get("/").text)

    def has(tag, **wanted):
        return any(name == tag and all(a.get(key) == value for key, value in wanted.items())
                   for name, a in page.tags)

    assert has("a", id="my-invoices-link", href="#/my-invoices")
    assert has("section", id="my-usage-page")
    assert has("table", id="my-summary-table")
    assert has("section", id="my-invoices-page")
    assert has("form", id="my-invoice-filters", role="search")
    assert has("table", id="my-invoices-table")
    assert has("section", id="my-invoice-page")
    assert has("h1", id="my-invoice-heading")
    assert has("button", id="my-invoice-print")
    assert has("table", id="my-invoice-lines")
    for words in ("Print invoice", "Description", "Quantity", "Unit price", "Amount"):
        assert words in page.words, words


def test_printing_leaves_out_the_menu_and_buttons(client):
    assert "window.print()" in client.get("/static/my.js").text
    assert "@media print" in client.get("/static/style.css").text
