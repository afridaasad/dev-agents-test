"""Chunk 8, requirement 6: changing a customer's plan takes effect from the next month. The waiting change
is shown, and a later change replaces it.

POST /api/customers/{id}/plan {"plan_id": ...} answers with the customer. While a change is waiting, a
customer also has "next_plan": {"plan_id", "plan_name", "starts_on"}."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

import app as application
import billing
from test_auth import rows
from test_customers import add as add_customer
from test_customers import body as customer_body
from test_customers import customers, names, view
from test_history import EMAIL, OTHER, Page, add_customer_admin, browser, entries, sign_up
from test_plans import STARTER
from test_plans import add as add_plan
from test_plans import delete as delete_plan
from test_plans import plans
from test_summary import summary, use

TODAY = date(2025, 6, 15)
BIGGER = {"name": "Bigger", "included_ai_calls": 5000}
LARGEST = {"name": "Largest", "included_ai_calls": 9000}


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
def bigger(owner):
    return add_plan(owner, **BIGGER)


@pytest.fixture
def acme(owner, starter):
    return add_customer(owner, starter, customer_since="2025-03-15")


def change(client, customer, plan_id):
    return client.post(f"/api/customers/{customer['id']}/plan", json={"plan_id": plan_id})


def changed(client, customer, plan):
    response = change(client, customer, plan["id"])
    assert response.status_code == 200, response.text
    return response.json()


def shown(client, customer):
    """The customer as their own page shows them, which must agree with the list."""
    one = view(client, customer["id"]).json()
    assert one in customers(client)
    return one


def waiting(plan, starts_on="2025-07-01"):
    return {"plan_id": plan["id"], "plan_name": plan["name"], "starts_on": starts_on}


def assert_nothing_changed(client, customer, plan):
    one = shown(client, customer)
    assert (one["plan_id"], one.get("next_plan")) == (plan["id"], None)
    assert not any(entry["action"] == "changed" for entry in entries(client))


# Takes effect next month

def test_a_change_is_shown_as_waiting_and_this_month_keeps_the_old_plan(owner, starter, bigger, acme):
    use(owner, acme, "calls", 1010)
    before = summary(owner, acme)

    answer = changed(owner, acme, bigger)

    assert answer == shown(owner, acme)
    assert (answer["plan_id"], answer["plan_name"]) == (starter["id"], STARTER["name"])
    assert answer["next_plan"] == waiting(bigger)
    assert summary(owner, acme) == before
    assert names(owner, plan=starter["id"]) == ["Acme Builders"]
    assert names(owner, plan=bigger["id"]) == []


def test_next_month_uses_the_new_plan(owner, clock, starter, bigger, acme):
    changed(owner, acme, bigger)

    clock(date(2025, 7, 1))

    one = shown(owner, acme)
    assert (one["plan_id"], one["plan_name"], one.get("next_plan")) == (bigger["id"], "Bigger", None)
    assert summary(owner, acme)["plan_name"] == "Bigger"
    assert summary(owner, acme)["calls"]["included"] == 5000
    assert names(owner, plan=bigger["id"]) == ["Acme Builders"]
    assert names(owner, plan=starter["id"]) == []


@pytest.mark.parametrize("today, last_day, first_day", [
    (date(2025, 6, 1), date(2025, 6, 30), date(2025, 7, 1)),
    (date(2025, 6, 30), date(2025, 6, 30), date(2025, 7, 1)),
    (date(2025, 12, 31), date(2025, 12, 31), date(2026, 1, 1)),
])
def test_the_change_starts_on_the_1st_and_not_before(owner, clock, starter, bigger, acme,
                                                     today, last_day, first_day):
    clock(today)
    assert changed(owner, acme, bigger)["next_plan"] == waiting(bigger, first_day.isoformat())

    clock(last_day)
    assert summary(owner, acme)["plan_name"] == STARTER["name"]

    clock(first_day)
    assert summary(owner, acme)["plan_name"] == "Bigger"


def test_a_customer_added_this_month_keeps_their_first_plan_until_the_next(owner, starter, bigger):
    new = add_customer(owner, starter)
    answer = changed(owner, new, bigger)
    assert (answer["plan_id"], answer["next_plan"]) == (starter["id"], waiting(bigger))


def test_a_change_leaves_other_customers_alone(owner, clock, starter, bigger, acme):
    other = add_customer(owner, starter, name="Other Co", email="boss@other.example")
    changed(owner, acme, bigger)

    assert shown(owner, other).get("next_plan") is None
    clock(date(2025, 7, 1))
    assert shown(owner, other)["plan_id"] == starter["id"]


# A later change replaces the waiting one

def test_a_second_change_replaces_the_waiting_one(owner, clock, starter, bigger, acme):
    largest = add_plan(owner, **LARGEST)
    changed(owner, acme, bigger)

    assert changed(owner, acme, largest)["next_plan"] == waiting(largest)

    assert delete_plan(owner, bigger["id"]).status_code == 200  # nobody is due to move to it now
    clock(date(2025, 7, 1))
    assert shown(owner, acme)["plan_id"] == largest["id"]


def test_choosing_the_current_plan_again_drops_the_waiting_change(owner, clock, starter, bigger, acme):
    changed(owner, acme, bigger)

    assert changed(owner, acme, starter).get("next_plan") is None

    assert delete_plan(owner, bigger["id"]).status_code == 200
    clock(date(2025, 7, 1))
    assert shown(owner, acme)["plan_id"] == starter["id"]


def test_a_change_in_a_later_month_keeps_the_earlier_one(owner, clock, starter, bigger, acme):
    largest = add_plan(owner, **LARGEST)
    changed(owner, acme, bigger)

    clock(date(2025, 7, 10))
    answer = changed(owner, acme, largest)

    assert (answer["plan_id"], answer["next_plan"]) == (bigger["id"], waiting(largest, "2025-08-01"))
    clock(date(2025, 8, 1))
    assert shown(owner, acme)["plan_id"] == largest["id"]


# Refused

def test_choosing_the_current_plan_with_nothing_waiting_is_refused(owner, starter, acme):
    response = change(owner, acme, starter["id"])
    assert response.status_code == 409, response.text
    assert "already" in response.json()["detail"].lower()
    assert_nothing_changed(owner, acme, starter)


def test_choosing_the_waiting_plan_again_is_refused(owner, bigger, acme):
    changed(owner, acme, bigger)
    response = change(owner, acme, bigger["id"])
    assert response.status_code == 409, response.text
    assert "already" in response.json()["detail"].lower()
    assert shown(owner, acme)["next_plan"] == waiting(bigger)
    assert len([entry for entry in entries(owner) if entry["action"] == "changed"]) == 1


@pytest.mark.parametrize("plan_id, status", [
    ("", 400), (None, 400), (999999, 404), ("abc", 404), (-1, 404), ("99999999999999999999", 404),
])
def test_a_missing_or_unknown_plan_is_refused(owner, starter, acme, plan_id, status):
    response = change(owner, acme, plan_id)
    assert response.status_code == status, response.text
    assert "plan" in response.json()["detail"].lower()
    assert_nothing_changed(owner, acme, starter)


def test_another_owners_plan_cannot_be_chosen(owner, starter, acme):
    other = browser()
    sign_up(other, OTHER)
    theirs = add_plan(other, name="Theirs")

    response = change(owner, acme, theirs["id"])

    assert response.status_code == 404
    assert "Theirs" not in response.text
    assert_nothing_changed(owner, acme, starter)


def test_another_owner_cannot_change_the_plan(owner, starter, acme):
    other = browser()
    sign_up(other, OTHER)
    theirs = add_plan(other, name="Theirs")

    for plan in (theirs, starter):
        response = change(other, acme, plan["id"])
        assert response.status_code == 404
        assert "Acme" not in response.text
    assert_nothing_changed(owner, acme, starter)


@pytest.mark.parametrize("who, status", [("nobody", 401), ("customer admin", 403)])
def test_only_an_owner_can_change_a_plan(owner, starter, bigger, acme, who, status):
    visitor = browser()
    if who == "customer admin":
        add_customer_admin(visitor)
    response = change(visitor, acme, bigger["id"])
    assert response.status_code == status
    assert "Acme" not in response.text
    assert_nothing_changed(owner, acme, starter)


@pytest.mark.parametrize("customer_id", ["999999", "0", "-1", "abc", "99999999999999999999"])
def test_the_plan_of_a_customer_that_does_not_exist_is_not_found(owner, starter, customer_id):
    response = change(owner, {"id": customer_id}, starter["id"])
    assert response.status_code == 404
    assert "customer" in response.json()["detail"].lower()


def test_a_change_must_be_sent_as_json(owner, starter, bigger, acme):
    response = owner.post(f"/api/customers/{acme['id']}/plan", content=f"plan_id={bigger['id']}",
                          headers={"content-type": "application/x-www-form-urlencoded"})
    assert response.status_code == 415
    assert_nothing_changed(owner, acme, starter)


# Deleting plans

def test_a_plan_a_customer_is_due_to_move_to_cannot_be_deleted(owner, starter, bigger, acme):
    changed(owner, acme, bigger)
    for plan in (starter, bigger):
        response = delete_plan(owner, plan["id"])
        assert response.status_code == 409, response.text
    assert shown(owner, acme)["next_plan"] == waiting(bigger)


def test_a_plan_used_only_in_the_past_is_hidden_and_not_erased(owner, clock, starter, bigger, acme):
    changed(owner, acme, bigger)
    clock(date(2025, 7, 1))

    response = delete_plan(owner, starter["id"])

    assert response.status_code == 200, response.text
    assert [plan["name"] for plan in plans(owner)] == ["Bigger"]
    assert len(rows("plans")) == 2  # past months still need its prices
    assert any(entry["action"] == "deleted" and STARTER["name"] in entry["what"] for entry in entries(owner))
    assert shown(owner, acme)["plan_id"] == bigger["id"]

    refused = [
        delete_plan(owner, starter["id"]),
        owner.post(f"/api/plans/{starter['id']}", json=STARTER),
        change(owner, acme, starter["id"]),
        owner.post("/api/customers",
                   json=customer_body(starter, name="New Co", email="new@new.example")),
    ]
    assert [response.status_code for response in refused] == [404, 404, 404, 404]


# History

def test_a_change_is_recorded_with_who_and_what(owner, bigger, acme):
    changed(owner, acme, bigger)
    latest = entries(owner)[0]
    assert (latest["who"], latest["action"]) == (EMAIL, "changed")
    for words in ("Acme Builders", "Bigger", "2025-07-01"):
        assert words in latest["what"], words


# Screen

def test_page_has_a_change_plan_form_and_shows_the_waiting_change(client):
    page = Page(client.get("/").text)

    def has(tag, **wanted):
        return any(name == tag and all(a.get(key) == value for key, value in wanted.items())
                   for name, a in page.tags)

    assert has("form", id="change-plan-form")
    assert has("select", id="change-plan", name="plan_id")
    assert has("label", **{"for": "change-plan"})
    assert has("p", id="next-plan")
    assert "Change plan" in page.words
