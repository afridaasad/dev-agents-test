"""Chunk 7, requirement 5: each customer's current month shows used, included, remaining and extra cost
for calls and minutes, with a warning at 80% ('Near limit') and at 100% ('Limit reached')."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

import app as application
import billing
from test_customers import add as add_customer
from test_history import OTHER, Page, add_customer_admin, browser, sign_up
from test_plans import STARTER
from test_plans import add as add_plan
from test_usage import cancel, record

TODAY = date(2025, 6, 15)
KINDS = ["calls", "minutes"]
INCLUDED = {"calls": "included_ai_calls", "minutes": "included_minutes"}
PRICE = {"calls": "extra_call_price", "minutes": "extra_minute_price"}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    """So that a run at the turn of a month cannot change which month is current."""
    monkeypatch.setattr(billing, "today", lambda: TODAY)


@pytest.fixture
def client(schema):
    with TestClient(application.app) as client:
        yield client


@pytest.fixture
def owner(client):
    sign_up(client)
    return client


def customer_on(client, **plan_changes):
    """A customer on a new plan: by default 1000 calls and 500 minutes, at 0.05 and 0.29 extra."""
    return add_customer(client, add_plan(client, **plan_changes), customer_since="2025-03-15")


@pytest.fixture
def acme(owner):
    return customer_on(owner)


def use(client, customer, kind, amount, day="2025-06-10"):
    return record(client, customer, type=kind, amount=amount, date=day)


def summary(client, customer):
    response = client.get(f"/api/customers/{customer['id']}/summary")
    assert response.status_code == 200, response.text
    return response.json()


def line(used, included, remaining, extra=0, extra_cost="0.00", warning=""):
    return {"used": used, "included": included, "remaining": remaining, "extra": extra,
            "extra_cost": extra_cost, "warning": warning}


def test_a_month_with_no_usage_shows_everything_remaining(owner, acme):
    assert summary(owner, acme) == {
        "month": "2025-06",
        "plan_name": STARTER["name"],
        "calls": line(0, 1000, 1000),
        "minutes": line(0, 500, 500),
        "extra_cost": "0.00",
    }


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("used, warning", [
    (799, ""),
    (800, "Near limit"),
    (999, "Near limit"),
    (1000, "Limit reached"),
    (1001, "Limit reached"),
])
def test_the_warning_starts_at_80_and_changes_at_100_percent(owner, kind, used, warning):
    customer = customer_on(owner, included_ai_calls=1000, included_minutes=1000)
    use(owner, customer, kind, used)

    shown = summary(owner, customer)[kind]

    assert (shown["used"], shown["remaining"], shown["warning"]) == (used, max(1000 - used, 0), warning)
    assert shown["extra"] == max(used - 1000, 0)


@pytest.mark.parametrize("used, warning", [(5, ""), (6, "Near limit"), (7, "Limit reached")])
def test_80_percent_is_not_rounded_down(owner, used, warning):
    """80% of 7 is 5.6, so 5 is still below it."""
    customer = customer_on(owner, included_ai_calls=7)
    use(owner, customer, "calls", used)
    assert summary(owner, customer)["calls"]["warning"] == warning


@pytest.mark.parametrize("kind", KINDS)
def test_with_nothing_included_any_use_reaches_the_limit_and_is_extra(owner, kind):
    customer = customer_on(owner, **{INCLUDED[kind]: 0, PRICE[kind]: "0.07"})
    assert summary(owner, customer)[kind] == line(0, 0, 0)

    use(owner, customer, kind, 1)

    assert summary(owner, customer)[kind] == line(1, 0, 0, 1, "0.07", "Limit reached")


def test_extra_cost_is_exact_to_the_cent_and_added_up(owner, acme):
    use(owner, acme, "calls", 1000)
    use(owner, acme, "calls", 3)  # 3 x 0.05
    use(owner, acme, "minutes", 507)  # 7 x 0.29

    shown = summary(owner, acme)

    assert shown["calls"] == line(1003, 1000, 0, 3, "0.15", "Limit reached")
    assert shown["minutes"] == line(507, 500, 0, 7, "2.03", "Limit reached")
    assert shown["extra_cost"] == "2.18"


def test_a_very_large_extra_cost_stays_exact(owner):
    customer = customer_on(owner, included_ai_calls=0, extra_call_price="999999999.99")
    use(owner, customer, "calls", 999999999)
    assert summary(owner, customer)["calls"]["extra_cost"] == "999999998990000000.01"


def test_only_this_months_entries_that_were_not_cancelled_count(owner, acme):
    use(owner, acme, "calls", 5, "2025-06-01")
    use(owner, acme, "calls", 7, "2025-06-15")
    use(owner, acme, "calls", 900, "2025-05-31")
    wrong = use(owner, acme, "calls", 2000)
    assert cancel(owner, wrong["id"]).status_code == 200

    assert summary(owner, acme)["calls"] == line(12, 1000, 988)


def test_another_customers_usage_is_not_counted(owner, acme):
    other = add_customer(owner, add_plan(owner, name="Other"), name="Other Co", email="boss@other.example")
    use(owner, other, "calls", 50)
    assert summary(owner, acme)["calls"]["used"] == 0


def test_a_changed_plan_price_applies_to_the_current_month(owner, acme):
    use(owner, acme, "calls", 1010)
    changed = {**STARTER, "extra_call_price": "0.10"}
    assert owner.post(f"/api/plans/{acme['plan_id']}", json=changed).status_code == 200

    assert summary(owner, acme)["calls"]["extra_cost"] == "1.00"


def test_another_owner_cannot_see_the_summary(owner, acme):
    other = browser()
    sign_up(other, OTHER)
    response = other.get(f"/api/customers/{acme['id']}/summary")
    assert response.status_code == 404
    assert STARTER["name"] not in response.text


@pytest.mark.parametrize("who, status", [("nobody", 401), ("customer admin", 403)])
def test_only_an_owner_can_use_the_owners_summary_address(owner, acme, who, status):
    visitor = browser()
    if who == "customer admin":
        add_customer_admin(visitor)
    response = visitor.get(f"/api/customers/{acme['id']}/summary")
    assert response.status_code == status
    assert STARTER["name"] not in response.text


@pytest.mark.parametrize("customer_id", ["999999", "0", "-1", "abc", "99999999999999999999"])
def test_the_summary_of_a_customer_that_does_not_exist_is_not_found(owner, customer_id):
    response = owner.get(f"/api/customers/{customer_id}/summary")
    assert response.status_code == 404
    assert "customer" in response.json()["detail"].lower()


def test_page_has_a_customer_page_with_the_current_month_table(client):
    page = Page(client.get("/").text)

    def has(tag, **wanted):
        return any(name == tag and all(a.get(key) == value for key, value in wanted.items())
                   for name, a in page.tags)

    assert has("section", id="customer-page")
    assert has("h1", id="customer-heading")
    assert has("table", id="summary-table")
    assert has("a", href="#/customers", id="customer-back")
    for words in ("Used", "Included", "Remaining", "Extra cost"):
        assert words in page.words, words
