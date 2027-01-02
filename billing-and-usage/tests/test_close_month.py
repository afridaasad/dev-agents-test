"""Chunk 9, requirement 7: the owner closes a finished month to make one invoice per customer: plan price
plus extra usage. A month cannot be invoiced twice, and an invoice never changes after it is made.

POST /api/invoices/close {"month": "YYYY-MM", "invoice_date": "YYYY-MM-DD" (optional)} answers 201
{"invoices": [...]} with the invoices it made, by customer name. An invoice is {"id", "customer_id",
"customer_name", "month", "invoice_date", "plan_name", "lines", "total"} and a line is
{"description", "quantity", "unit_price", "amount"}. An extra line appears only when there is extra use."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from fastapi.testclient import TestClient

import app as application
import billing
from test_auth import rows
from test_customers import add as add_customer
from test_history import EMAIL, OTHER, Page, add_customer_admin, browser, entries, sign_up
from test_plans import STARTER
from test_plans import add as add_plan
from test_plans import delete as delete_plan
from test_plans import edit as edit_plan
from test_usage import body as usage_body
from test_usage import cancel, listed, record

TODAY = date(2025, 6, 15)
MAY = "2025-05"


@pytest.fixture
def clock(monkeypatch):
    """Sets the day the app believes it is."""
    def set_day(day):
        monkeypatch.setattr(billing, "today", lambda: day)

    set_day(TODAY)
    return set_day


@pytest.fixture
def client(schema, clock):
    with TestClient(application.app) as client:
        yield client


@pytest.fixture
def owner(client):
    sign_up(client)
    return client


@pytest.fixture
def starter(owner):
    return add_plan(owner)


@pytest.fixture
def acme(owner, starter):
    return add_customer(owner, starter, customer_since="2025-03-15")


def use(client, customer, kind, amount, day="2025-05-10"):
    return record(client, customer, type=kind, amount=amount, date=day)


def close(client, month=MAY, **more):
    return client.post("/api/invoices/close", json={"month": month, **more})


def closed(client, month=MAY, **more):
    response = close(client, month, **more)
    assert response.status_code == 201, response.text
    return response.json()["invoices"]


def line(description, quantity, unit_price, amount):
    return {"description": description, "quantity": quantity, "unit_price": unit_price, "amount": amount}


PLAN_LINE = line("Plan Starter", 1, "49.00", "49.00")


def stored():
    """Everything kept about invoices, to show that it did or did not change."""
    return sorted(rows("invoices")), sorted(rows("invoice_lines"))


def assert_refused(response, word, status=400):
    assert response.status_code == status, response.text
    assert word in response.json()["detail"].lower()


# Exact lines and total

def test_an_invoice_has_the_plan_price_and_the_extra_usage_to_the_cent(owner, acme):
    use(owner, acme, "calls", 1000, "2025-05-01")
    use(owner, acme, "calls", 3, "2025-05-31")
    use(owner, acme, "minutes", 507)

    [invoice] = closed(owner)

    assert invoice == {
        "id": invoice["id"], "customer_id": acme["id"], "customer_name": "Acme Builders", "month": MAY,
        "invoice_date": TODAY.isoformat(), "plan_name": "Starter",
        "lines": [PLAN_LINE,
                  line("Extra AI calls", 3, "0.05", "0.15"),
                  line("Extra minutes", 7, "0.29", "2.03")],
        "total": "51.18",
    }
    assert len(rows("invoices")) == 1
    assert len(rows("invoice_lines")) == 3


def test_use_up_to_the_included_amount_costs_only_the_plan_price(owner, acme):
    use(owner, acme, "calls", 1000)
    use(owner, acme, "minutes", 500)

    [invoice] = closed(owner)

    assert (invoice["lines"], invoice["total"]) == ([PLAN_LINE], "49.00")


def test_only_the_closed_months_entries_that_were_not_cancelled_are_billed(owner, acme):
    use(owner, acme, "calls", 1001)
    use(owner, acme, "calls", 5000, "2025-04-30")
    use(owner, acme, "calls", 5000, "2025-06-01")
    wrong = use(owner, acme, "calls", 5000)
    assert cancel(owner, wrong["id"]).status_code == 200

    [invoice] = closed(owner)

    assert invoice["lines"] == [PLAN_LINE, line("Extra AI calls", 1, "0.05", "0.05")]
    assert invoice["total"] == "49.05"


def test_a_very_large_invoice_stays_exact(owner):
    plan = add_plan(owner, monthly_price="999999999.99", included_ai_calls=0,
                    extra_call_price="999999999.99")
    customer = add_customer(owner, plan, customer_since="2025-03-15")
    use(owner, customer, "calls", 999999999)

    [invoice] = closed(owner)

    assert invoice["lines"][1]["amount"] == "999999998990000000.01"
    assert invoice["total"] == "999999999990000000.00"


def test_every_customer_of_that_month_gets_one_invoice(owner, starter, acme):
    add_customer(owner, starter, name="Zed Co", email="z@zed.example", customer_since="2025-05-31")
    add_customer(owner, starter, name="Beta Co", email="b@beta.example", customer_since="2025-04-01")
    add_customer(owner, starter, name="Later Co", email="l@later.example", customer_since="2025-06-01")

    made = closed(owner)

    assert [invoice["customer_name"] for invoice in made] == ["Acme Builders", "Beta Co", "Zed Co"]
    assert [invoice["total"] for invoice in made] == ["49.00"] * 3
    assert len({invoice["id"] for invoice in made}) == 3


def test_the_plan_of_the_closed_month_is_used_after_a_plan_change(owner, clock, starter, acme):
    bigger = add_plan(owner, name="Bigger", monthly_price="99.00")
    clock(date(2025, 5, 20))
    response = owner.post(f"/api/customers/{acme['id']}/plan", json={"plan_id": bigger["id"]})
    assert response.status_code == 200, response.text
    clock(date(2025, 7, 1))

    [may] = closed(owner, MAY)
    [june] = closed(owner, "2025-06")

    assert (may["plan_name"], may["total"]) == ("Starter", "49.00")
    assert (june["plan_name"], june["total"]) == ("Bigger", "99.00")


def test_a_plan_deleted_since_that_month_is_still_billed(owner, clock, starter, acme):
    bigger = add_plan(owner, name="Bigger")
    clock(date(2025, 5, 20))
    assert owner.post(f"/api/customers/{acme['id']}/plan", json={"plan_id": bigger["id"]}).status_code == 200
    clock(TODAY)
    assert delete_plan(owner, starter["id"]).status_code == 200

    [invoice] = closed(owner)

    assert (invoice["plan_name"], invoice["total"]) == ("Starter", "49.00")


# Only finished months

@pytest.mark.parametrize("today", [date(2025, 5, 1), date(2025, 5, 31)])
def test_the_current_month_is_refused(owner, clock, acme, today):
    clock(today)
    assert_refused(close(owner, MAY), "finished")
    assert stored() == ([], [])


def test_a_month_is_finished_on_the_1st_of_the_next(owner, clock, acme):
    clock(date(2025, 6, 1))
    assert len(closed(owner, MAY)) == 1


def test_december_can_be_closed_in_january(owner, clock, acme):
    clock(date(2026, 1, 1))
    [invoice] = closed(owner, "2025-12")
    assert invoice["month"] == "2025-12"


@pytest.mark.parametrize("month", ["2025-07", "2026-01", "9999-12"])
def test_a_future_month_is_refused(owner, acme, month):
    assert_refused(close(owner, month), "finished")
    assert stored() == ([], [])


@pytest.mark.parametrize("month", ["", None, "may", "2025-13", "2025-00", "0000-01", "2025-5",
                                   "2025-05-01", 202505])
def test_a_missing_or_bad_month_is_refused(owner, acme, month):
    assert_refused(close(owner, month), "month")
    assert stored() == ([], [])


# Invoice date

@pytest.mark.parametrize("given, kept", [
    (None, "2025-06-15"), ("", "2025-06-15"), ("2025-06-01", "2025-06-01"), ("2025-06-15", "2025-06-15"),
])
def test_the_invoice_date_is_today_unless_another_allowed_day_is_given(owner, acme, given, kept):
    [invoice] = closed(owner, invoice_date=given)
    assert invoice["invoice_date"] == kept


@pytest.mark.parametrize("given", ["2025-06-16", "2025-05-31", "2025-06-31", "15/06/2025", 20250615])
def test_a_future_early_or_bad_invoice_date_is_refused(owner, acme, given):
    assert_refused(close(owner, invoice_date=given), "invoice date")
    assert stored() == ([], [])


# Never twice

def test_a_second_close_is_refused(owner, acme):
    closed(owner)
    before = stored()
    history_before = entries(owner)

    assert_refused(close(owner), "already", 409)

    assert stored() == before
    assert entries(owner) == history_before


def test_a_second_close_says_what_happened_and_what_to_do_next(owner, acme):
    closed(owner)

    assert close(owner).json()["detail"] == (
        "May 2025 already has invoices, so nothing new was made."
        " Choose another month to close, or find its invoices in the list below.")


def test_closing_again_invoices_only_a_customer_who_has_none(owner, starter, acme):
    closed(owner)
    before = stored()
    add_customer(owner, starter, name="Late Co", email="late@late.example", customer_since="2025-05-02")

    assert [invoice["customer_name"] for invoice in closed(owner)] == ["Late Co"]

    assert len(rows("invoices")) == 2
    assert set(before[0]) <= set(rows("invoices"))


def test_two_closes_at_the_same_moment_make_one_invoice(owner, acme):
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(response.status_code for response in pool.map(lambda _: close(owner), range(2)))
    assert codes == [201, 409]
    assert len(rows("invoices")) == 1
    assert len(rows("invoice_lines")) == 1


@pytest.mark.parametrize("month", ["2025-02", MAY])
def test_a_month_with_no_customers_is_refused(owner, starter, month):
    if month == "2025-02":
        add_customer(owner, starter, customer_since="2025-03-01")
    assert_refused(close(owner, month), "no customers", 409)
    assert stored() == ([], [])


# Never changes

def test_later_plan_edits_leave_the_invoice_unchanged(owner, starter, acme):
    use(owner, acme, "calls", 1003)
    closed(owner)
    before = stored()

    response = edit_plan(owner, starter["id"], name="Renamed", monthly_price="500.00",
                         included_ai_calls=0, extra_call_price="9.00")
    assert response.status_code == 200, response.text

    assert stored() == before
    assert_refused(close(owner), "already", 409)
    assert stored() == before


@pytest.mark.parametrize("day", ["2025-05-01", "2025-05-31"])
def test_usage_in_an_invoiced_month_cannot_be_recorded(owner, acme, day):
    closed(owner)

    response = owner.post("/api/usage", json=usage_body(acme, date=day))

    assert_refused(response, "invoice", 409)
    assert listed(owner) == []


def test_usage_in_an_invoiced_month_cannot_be_cancelled(owner, acme):
    entry = use(owner, acme, "calls", 10)
    closed(owner)

    assert_refused(cancel(owner, entry["id"]), "invoice", 409)

    assert listed(owner) == [entry]


def test_months_and_customers_not_invoiced_still_take_usage(owner, starter, acme):
    closed(owner)
    late = add_customer(owner, starter, name="Late Co", email="late@late.example", customer_since="2025-05-02")

    for customer, day in ((acme, "2025-04-30"), (acme, "2025-06-01"), (late, "2025-05-10")):
        entry = use(owner, customer, "calls", 1, day)
        assert cancel(owner, entry["id"]).status_code == 200


# Who may close, and history

def test_closing_is_recorded_with_who_customer_and_month(owner, acme):
    closed(owner)
    latest = entries(owner)[0]
    assert (latest["who"], latest["action"]) == (EMAIL, "added")
    for words in ("Invoice", "Acme Builders", MAY):
        assert words in latest["what"], words


def test_each_owner_closes_only_their_own_customers(owner, acme):
    other = browser()
    sign_up(other, OTHER)
    assert_refused(close(other), "no customers", 409)
    theirs = add_customer(other, add_plan(other), name="Theirs", email="t@theirs.example",
                          customer_since="2025-05-01")

    assert [invoice["customer_id"] for invoice in closed(other)] == [theirs["id"]]
    assert [invoice["customer_id"] for invoice in closed(owner)] == [acme["id"]]
    assert all("Acme" not in entry["what"] for entry in entries(other))


@pytest.mark.parametrize("who, status", [("nobody", 401), ("customer admin", 403)])
def test_only_an_owner_can_close_a_month(owner, acme, who, status):
    visitor = browser()
    if who == "customer admin":
        add_customer_admin(visitor)
    response = close(visitor)
    assert response.status_code == status
    assert "Acme" not in response.text
    assert stored() == ([], [])


def test_closing_must_be_sent_as_json(owner, acme):
    response = owner.post("/api/invoices/close", content=f"month={MAY}",
                          headers={"content-type": "application/x-www-form-urlencoded"})
    assert response.status_code == 415
    assert stored() == ([], [])


# Screen

def test_page_has_an_invoices_page_with_a_close_form(client):
    page = Page(client.get("/").text)

    def has(tag, **wanted):
        return any(name == tag and all(a.get(key) == value for key, value in wanted.items())
                   for name, a in page.tags)

    assert has("a", href="#/invoices")
    assert has("form", id="close-form")
    assert has("input", id="close-month", name="month")
    assert has("label", **{"for": "close-month"})
    assert has("input", id="close-date", name="invoice_date", type="date")
    assert has("label", **{"for": "close-date"})
    for words in ("Invoices", "Invoice date", "Close month"):
        assert words in page.words, words
