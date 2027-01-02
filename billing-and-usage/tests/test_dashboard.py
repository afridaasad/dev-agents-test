"""Chunk 12, requirement 10: the owner dashboard shows customers by plan, expected income this month, the
overdue total and the customers over their limit.

GET /api/dashboard answers {"month": "YYYY-MM", "plans": [...], "expected_income", "overdue_total",
"over_limit": [...]}.
"plans" has every plan that can be chosen, by name, as {"plan_id", "plan_name", "customers"}: the number on
it this month. "expected_income" is the plan price of each customer who has started, with or without a
password set, plus their extra cost so far this month. "overdue_total" adds up the unpaid invoices older
than 30 days. "over_limit" has the customers who used more than included this month, by name, as
{"customer_id", "customer_name", "plan_name", "calls": {"used", "included"}, "minutes": {the same}}."""
from datetime import date

import pytest

from test_close_month import TODAY, acme, client, clock, closed, owner, starter, use  # noqa: F401
from test_customers import add as add_customer
from test_history import OTHER, Page, add_customer_admin, browser, sign_up
from test_plans import add as add_plan
from test_plans import delete as delete_plan
from test_usage import cancel

JUNE_DAY = "2025-06-05"
NOTHING = {"month": "2025-06", "plans": [], "expected_income": "0.00", "overdue_total": "0.00",
           "over_limit": []}


def dashboard(visitor, **params):
    response = visitor.get("/api/dashboard", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def by_plan(visitor):
    return [(each["plan_name"], each["customers"]) for each in dashboard(visitor)["plans"]]


def over(visitor):
    return [each["customer_name"] for each in dashboard(visitor)["over_limit"]]


def paid(visitor, invoice):
    assert visitor.post(f"/api/invoices/{invoice['id']}/paid", json={"paid": True}).status_code == 200


@pytest.fixture
def known(owner, starter, acme):
    """Three customers on two plans, a third plan with nobody, and some use in June.

    Acme is 3 calls over and exactly at its minutes, Beta is 7 minutes over, Gamma is exactly at its calls.
    """
    bigger = add_plan(owner, name="Bigger", monthly_price="99.00")
    empty = add_plan(owner, name="Empty", monthly_price="10.00")
    beta = add_customer(owner, starter, name="Beta Co", email="b@beta.example", customer_since="2025-04-01")
    gamma = add_customer(owner, bigger, name="Gamma Co", email="g@gamma.example", customer_since="2025-06-01")
    use(owner, acme, "calls", 1003, JUNE_DAY)
    use(owner, acme, "minutes", 500, JUNE_DAY)
    use(owner, beta, "minutes", 507, JUNE_DAY)
    use(owner, gamma, "calls", 1000, JUNE_DAY)
    wrong = use(owner, gamma, "calls", 5000, JUNE_DAY)
    assert cancel(owner, wrong["id"]).status_code == 200
    use(owner, acme, "minutes", 9000, "2025-05-31")  # last month's use is not this month's
    return {"starter": starter, "bigger": bigger, "empty": empty, "acme": acme, "beta": beta, "gamma": gamma}


# Figures for a known set of data

def test_the_dashboard_has_the_figures_for_this_month(owner, known):
    assert dashboard(owner) == {
        "month": "2025-06",
        "plans": [{"plan_id": known[key]["id"], "plan_name": name, "customers": count}
                  for key, name, count in (("bigger", "Bigger", 1), ("empty", "Empty", 0),
                                           ("starter", "Starter", 2))],
        # 49.00 + 49.00 + 99.00, then 3 calls at 0.05 and 7 minutes at 0.29
        "expected_income": "199.18",
        "overdue_total": "0.00",
        "over_limit": [
            {"customer_id": known["acme"]["id"], "customer_name": "Acme Builders", "plan_name": "Starter",
             "calls": {"used": 1003, "included": 1000}, "minutes": {"used": 500, "included": 500}},
            {"customer_id": known["beta"]["id"], "customer_name": "Beta Co", "plan_name": "Starter",
             "calls": {"used": 0, "included": 1000}, "minutes": {"used": 507, "included": 500}},
        ],
    }


def test_an_owner_with_nothing_yet_sees_zeros_and_empty_lists(owner):
    assert dashboard(owner) == NOTHING


def test_a_waiting_plan_change_counts_from_next_month(owner, clock, known):
    response = owner.post(f"/api/customers/{known['acme']['id']}/plan",
                          json={"plan_id": known["bigger"]["id"]})
    assert response.status_code == 200, response.text

    assert by_plan(owner) == [("Bigger", 1), ("Empty", 0), ("Starter", 2)]
    assert dashboard(owner)["expected_income"] == "199.18"

    clock(date(2025, 7, 1))

    assert by_plan(owner) == [("Bigger", 2), ("Empty", 0), ("Starter", 1)]
    assert dashboard(owner)["expected_income"] == "247.00"  # 99.00 + 49.00 + 99.00 with no use yet
    assert over(owner) == []


def test_a_deleted_plan_is_not_listed(owner, known):
    assert delete_plan(owner, known["empty"]["id"]).status_code == 200

    assert by_plan(owner) == [("Bigger", 1), ("Starter", 2)]


@pytest.mark.parametrize("kind", ["calls", "minutes"])
@pytest.mark.parametrize("included, used, is_over", [
    (10, 9, False), (10, 10, False), (10, 11, True), (0, 0, False), (0, 1, True),
])
def test_over_the_limit_means_more_than_included(owner, kind, included, used, is_over):
    plan = add_plan(owner, included_ai_calls=included, included_minutes=included)
    customer = add_customer(owner, plan, customer_since="2025-06-01")
    if used:
        use(owner, customer, kind, used, JUNE_DAY)

    assert over(owner) == (["Acme Builders"] if is_over else [])


# Overdue total

def test_the_overdue_total_adds_only_unpaid_invoices_older_than_30_days(owner, starter, acme):
    add_customer(owner, starter, name="Beta Co", email="b@beta.example", customer_since="2025-03-01")
    use(owner, acme, "calls", 1003, "2025-03-20")
    closed(owner, "2025-03", invoice_date="2025-04-01")  # 49.15 and 49.00
    [_, beta_april] = closed(owner, "2025-04", invoice_date="2025-05-01")  # 49.00 each
    closed(owner, "2025-05")  # made today, so not overdue
    paid(owner, beta_april)

    assert dashboard(owner)["overdue_total"] == "147.15"


@pytest.mark.parametrize("today, total", [
    (TODAY, "0.00"), (date(2025, 7, 15), "0.00"), (date(2025, 7, 16), "49.00"),
])
def test_an_invoice_joins_the_overdue_total_on_day_31(owner, clock, acme, today, total):
    closed(owner)
    clock(today)

    assert dashboard(owner)["overdue_total"] == total


# Only that owner's data

def test_each_owner_sees_only_their_own_figures(owner, clock, known):
    closed(owner, "2025-05", invoice_date="2025-06-01")
    clock(date(2025, 7, 2))
    before = dashboard(owner)
    # Acme's 49.00 and 8500 extra minutes at 0.29, and Beta's 49.00. Gamma had not started in May.
    assert before["overdue_total"] == "2563.00"

    other = browser()
    sign_up(other, OTHER)
    assert dashboard(other) == {**NOTHING, "month": "2025-07"}

    plan = add_plan(other, name="Elsewhere", monthly_price="5.00", included_ai_calls=0)
    theirs = add_customer(other, plan, name="Other Co", email="c@other.example")
    use(other, theirs, "calls", 1, "2025-07-01")

    assert by_plan(other) == [("Elsewhere", 1)]
    assert dashboard(other)["expected_income"] == "5.05"
    assert dashboard(other)["overdue_total"] == "0.00"
    assert over(other) == ["Other Co"]
    assert dashboard(owner) == before


def test_naming_another_owner_in_the_address_changes_nothing(owner, known):
    other = browser()
    stranger = sign_up(other, OTHER)

    assert dashboard(other, owner=1, owner_id=1) == NOTHING
    assert dashboard(owner, owner=stranger["id"], owner_id=stranger["id"]) == dashboard(owner)


@pytest.mark.parametrize("who, status", [("nobody", 401), ("customer admin", 403)])
def test_the_dashboard_is_only_for_an_owner(owner, known, who, status):
    visitor = browser()
    if who == "customer admin":
        add_customer_admin(visitor)

    response = visitor.get("/api/dashboard")

    assert response.status_code == status
    assert "Acme" not in response.text and "199.18" not in response.text


# Screen

def test_page_has_the_dashboard(client):
    page = Page(client.get("/").text)

    def has(tag, **wanted):
        return any(name == tag and all(a.get(key) == value for key, value in wanted.items())
                   for name, a in page.tags)

    assert has("section", id="dashboard-page")
    assert has("table", id="dashboard-plans")
    assert has("table", id="dashboard-over-limit")
    assert has("p", id="dashboard-income")
    assert has("p", id="dashboard-overdue")
    assert has("script", src="static/dashboard.js")
    for words in ("Dashboard", "Customers by plan", "Expected income this month", "Overdue total",
                  "Customers over their limit"):
        assert words in page.words, words
    assert '"api/dashboard"' in client.get("/static/dashboard.js").text
