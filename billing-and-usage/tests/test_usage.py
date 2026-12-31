"""Chunk 6, requirements 4 and 11: record a customer's usage (date, calls or minutes, amount above zero,
note), refuse a future date, cancel a wrong entry with a reason (kept, no longer counted), search and filter."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import app as application
import db
import usage
from test_customers import add as add_customer
from test_customers import today
from test_history import EMAIL, OTHER, Page, add_customer_admin, browser, entries, sign_up
from test_plans import add as add_plan

SINCE = "2025-03-15"
DAY = "2025-03-20"
MARCH = date(2025, 3, 1)


@pytest.fixture
def client(schema):
    with TestClient(application.app) as client:
        yield client


@pytest.fixture
def owner(client):
    sign_up(client)
    return client


@pytest.fixture
def plan(owner):
    return add_plan(owner)


@pytest.fixture
def acme(owner, plan):
    return add_customer(owner, plan, customer_since=SINCE)


def body(customer, **changes):
    return {"customer_id": customer["id"], "date": DAY, "type": "calls", "amount": 100,
            "note": "March import", **changes}


def record(client, customer, **changes):
    response = client.post("/api/usage", json=body(customer, **changes))
    assert response.status_code == 201, response.text
    return response.json()


def listed(client, **filters):
    response = client.get("/api/usage", params=filters)
    assert response.status_code == 200, response.text
    return response.json()["usage"]


def notes(client, **filters):
    return [entry["note"] for entry in listed(client, **filters)]


def cancel(client, entry_id, reason="Entered twice"):
    return client.post(f"/api/usage/{entry_id}/cancel", json={"reason": reason})


def counted(customer, month=MARCH):
    with db.connect() as connection:
        return usage.totals(connection, customer["id"], month)


def assert_refused(response, word, status=400):
    assert response.status_code == status, response.text
    assert word in response.json()["detail"].lower()


# Record

@pytest.mark.parametrize("kind", ["calls", "minutes"])
def test_recorded_usage_is_listed_and_counted(owner, acme, kind):
    entry = record(owner, acme, type=kind)
    assert entry == {
        "id": entry["id"], "customer_id": acme["id"], "customer_name": "Acme Builders", "date": DAY,
        "type": kind, "amount": 100, "note": "March import", "status": "recorded", "cancel_reason": "",
    }
    assert listed(owner) == [entry]
    assert counted(acme) == {"calls": 0, "minutes": 0, kind: 100}


def test_entries_add_up_within_their_own_month_only(owner, acme):
    record(owner, acme, date="2025-03-31", amount=3)
    record(owner, acme, date="2025-03-01", amount=4)
    record(owner, acme, date="2025-04-01", amount=50)
    record(owner, acme, type="minutes", amount=7)
    assert counted(acme) == {"calls": 7, "minutes": 7}
    assert counted(acme, date(2025, 4, 1)) == {"calls": 50, "minutes": 0}


def test_one_customers_usage_is_not_counted_for_another(owner, plan, acme):
    second = add_customer(owner, plan, name="Second", email="second@x.example", customer_since=SINCE)
    record(owner, acme)
    assert counted(second) == {"calls": 0, "minutes": 0}


def test_typed_values_are_tidied_and_the_note_may_be_empty(owner, acme):
    entry = record(owner, acme, customer_id=str(acme["id"]), amount=" 25 ", note="   ")
    assert (entry["customer_id"], entry["amount"], entry["note"]) == (acme["id"], 25, "")


@pytest.mark.parametrize("amount", [1, 999999999])
def test_the_smallest_and_largest_amounts_are_allowed(owner, acme, amount):
    assert record(owner, acme, amount=amount)["amount"] == amount


@pytest.mark.parametrize("amount", [0, "0", -1, "-5", 1.5, "1.5", "abc", "", None, True, 1000000000])
def test_an_amount_that_is_not_a_whole_number_above_zero_is_refused(owner, acme, amount):
    assert_refused(owner.post("/api/usage", json=body(acme, amount=amount)), "amount")
    assert listed(owner) == []


def test_today_is_allowed_and_tomorrow_is_refused(owner, acme):
    assert record(owner, acme, date=today().isoformat())["date"] == today().isoformat()
    tomorrow = (today() + timedelta(days=1)).isoformat()
    assert_refused(owner.post("/api/usage", json=body(acme, date=tomorrow)), "future")
    assert len(listed(owner)) == 1


@pytest.mark.parametrize("day", ["", None, "20/03/2025", "2025-02-30", "20250320", "yesterday", 7])
def test_a_missing_or_bad_date_is_refused(owner, acme, day):
    assert_refused(owner.post("/api/usage", json=body(acme, date=day)), "date")
    assert listed(owner) == []


def test_usage_before_the_month_the_customer_started_is_refused(owner, acme):
    assert_refused(owner.post("/api/usage", json=body(acme, date="2025-02-28")), "customer since")
    assert listed(owner) == []
    record(owner, acme, date="2025-03-01")  # earlier than the start day, but in the same month


@pytest.mark.parametrize("field, value, word", [
    ("type", "", "calls or minutes"),
    ("type", "hours", "calls or minutes"),
    ("type", None, "calls or minutes"),
    ("note", "x" * 201, "note"),
    ("note", "a\x00b", "note"),
    ("customer_id", "", "customer"),
    ("customer_id", None, "customer"),
])
def test_a_bad_value_is_refused(owner, acme, field, value, word):
    assert_refused(owner.post("/api/usage", json=body(acme, **{field: value})), word)
    assert listed(owner) == []


def test_the_longest_note_is_allowed(owner, acme):
    assert record(owner, acme, note="x" * 200)["note"] == "x" * 200


@pytest.mark.parametrize("customer_id", [999999, "abc", -1, "99999999999999999999"])
def test_usage_for_a_customer_that_does_not_exist_is_not_found(owner, acme, customer_id):
    response = owner.post("/api/usage", json=body(acme, customer_id=customer_id))
    assert_refused(response, "customer", 404)
    assert listed(owner) == []


# Cancel

def test_a_cancelled_entry_is_kept_but_not_counted(owner, acme):
    wrong = record(owner, acme, note="wrong")
    record(owner, acme, amount=5, note="right")

    response = cancel(owner, wrong["id"], "  Entered twice  ")
    assert response.status_code == 200, response.text
    cancelled = {**wrong, "status": "cancelled", "cancel_reason": "Entered twice"}
    assert response.json() == cancelled
    assert cancelled in listed(owner)
    assert len(listed(owner)) == 2
    assert counted(acme) == {"calls": 5, "minutes": 0}


@pytest.mark.parametrize("reason", ["", "   ", None, 7, "x" * 201])
def test_cancelling_needs_a_reason(owner, acme, reason):
    entry = record(owner, acme)
    assert_refused(cancel(owner, entry["id"], reason), "reason")
    assert listed(owner) == [entry]
    assert counted(acme)["calls"] == 100


def test_an_entry_cannot_be_cancelled_twice(owner, acme):
    entry = record(owner, acme)
    assert cancel(owner, entry["id"], "first").status_code == 200
    assert_refused(cancel(owner, entry["id"], "second"), "already", 409)
    assert listed(owner)[0]["cancel_reason"] == "first"
    assert [item["action"] for item in entries(owner)].count("cancelled") == 1


def test_cancelling_twice_at_the_same_moment_works_once(owner, acme):
    entry = record(owner, acme)
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda _: cancel(owner, entry["id"]), range(2)))
    assert sorted(answer.status_code for answer in answers) == [200, 409]


@pytest.mark.parametrize("entry_id", ["999999", "0", "-1", "abc", "99999999999999999999"])
def test_cancelling_an_entry_that_does_not_exist_is_not_found(owner, entry_id):
    assert cancel(owner, entry_id).status_code == 404


def test_changes_must_be_sent_as_json(owner, acme):
    entry = record(owner, acme)
    form = {"content-type": "application/x-www-form-urlencoded"}
    for address in ("/api/usage", f"/api/usage/{entry['id']}/cancel"):
        assert owner.post(address, content="reason=x", headers=form).status_code == 415
    assert listed(owner) == [entry]


# Search and filter

@pytest.fixture
def filled(owner, plan, acme):
    beta = add_customer(owner, plan, name="Beta Homes", email="boss@beta.example", customer_since=SINCE)
    record(owner, acme, date="2025-03-21", note="march import")
    wrong = record(owner, acme, date="2025-03-22", type="minutes", note="typo 10%")
    record(owner, beta, date="2025-03-23", note="site visit")
    cancel(owner, wrong["id"])
    return {"acme": acme["id"], "beta": beta["id"]}


@pytest.mark.parametrize("filters, found", [
    ({}, ["site visit", "typo 10%", "march import"]),  # newest date first
    ({"search": "  MARCH "}, ["march import"]),
    ({"search": "beta"}, ["site visit"]),
    ({"search": "%"}, ["typo 10%"]),
    ({"search": "' OR '1'='1"}, []),
    ({"customer": "acme"}, ["typo 10%", "march import"]),
    ({"type": "minutes"}, ["typo 10%"]),
    ({"type": "calls"}, ["site visit", "march import"]),
    ({"status": "cancelled"}, ["typo 10%"]),
    ({"status": "recorded"}, ["site visit", "march import"]),
    ({"customer": "acme", "type": "calls", "status": "recorded"}, ["march import"]),
    ({"customer": "beta", "status": "cancelled"}, []),
    ({"customer": "999999"}, []),
    ({"customer": "abc"}, []),
])
def test_usage_can_be_searched_and_filtered(owner, filled, filters, found):
    if filters.get("customer") in filled:
        filters = {**filters, "customer": filled[filters["customer"]]}
    assert notes(owner, **filters) == found


# Who may use it

def test_another_owner_cannot_see_record_or_cancel_usage(owner, acme):
    entry = record(owner, acme)
    other = browser()
    sign_up(other, OTHER)

    assert listed(other) == []
    assert listed(other, customer=acme["id"]) == []
    assert listed(other, search="Acme") == []
    for response in (other.post("/api/usage", json=body(acme)), cancel(other, entry["id"])):
        assert response.status_code == 404
        assert "Acme" not in response.text
    assert listed(owner) == [entry]
    assert entries(other) == []


@pytest.mark.parametrize("who, status", [("nobody", 401), ("customer admin", 403)])
def test_only_an_owner_can_manage_usage(owner, acme, who, status):
    entry = record(owner, acme)
    visitor = browser()
    if who == "customer admin":
        add_customer_admin(visitor)
    for response in (visitor.get("/api/usage"), visitor.post("/api/usage", json=body(acme)),
                     cancel(visitor, entry["id"])):
        assert response.status_code == status
        assert "Acme" not in response.text
    assert listed(owner) == [entry]


# History

def test_recording_and_cancelling_are_in_the_history(owner, acme):
    entry = record(owner, acme)
    cancel(owner, entry["id"])
    cancelled, added = entries(owner)[:2]
    assert (added["who"], added["action"]) == (EMAIL, "added")
    assert (cancelled["who"], cancelled["action"]) == (EMAIL, "cancelled")
    for item in (added, cancelled):
        assert "Acme Builders" in item["what"] and "100" in item["what"] and DAY in item["what"]
    assert "Entered twice" in cancelled["what"]


def test_a_refused_change_is_not_recorded(owner, acme):
    before = entries(owner)
    owner.post("/api/usage", json=body(acme, amount=0))
    cancel(owner, 999999)
    assert entries(owner) == before


# Screen

def test_type_starts_as_ai_calls_so_keyboard_entry_saves_without_choosing_it(client):
    """TC66: an empty required Type stopped the browser from sending the form."""
    tags = Page(client.get("/").text).tags
    start = next(i for i, (tag, a) in enumerate(tags) if tag == "select" and a.get("id") == "usage-type")
    options = []
    for tag, a in tags[start + 1:]:
        if tag != "option":
            break
        options.append(a)
    # A list with nothing marked as selected starts on its first option.
    assert [a.get("value") for a in options] == ["calls", "minutes"]
    assert not any("selected" in a for a in options)


def test_page_has_a_searchable_usage_table_and_the_forms(client):
    page = Page(client.get("/").text)

    def has(tag, **wanted):
        return any(name == tag and all(a.get(key) == value for key, value in wanted.items())
                   for name, a in page.tags)

    assert has("a", href="#/usage")
    assert has("input", id="usage-search", type="search")
    for control in ("usage-customer-filter", "usage-type-filter", "usage-status-filter"):
        assert has("select", id=control), control
    assert has("table", id="usage-table")
    assert has("form", id="usage-form")
    assert has("form", id="cancel-form")
    labelled = {a.get("for") for tag, a in page.tags if tag == "label"}
    for field in ("customer_id", "date", "type", "amount", "note", "reason"):
        assert any(a.get("name") == field and a.get("id") in labelled for _, a in page.tags), field
    for words in ("Usage", "Record usage", "Cancel entry", "Reason", "Amount"):
        assert words in page.words, words
