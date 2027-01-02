"""Chunk 4, requirements 2 and 11: add, edit, delete and search plans.

The refusal to delete a plan with customers on it is tested with customers.
"""
import pytest
from fastapi.testclient import TestClient

import app as application
import history
from test_history import OTHER, Page, add_customer_admin, browser, entries, sign_up

STARTER = {
    "name": "Starter",
    "monthly_price": "49.00",
    "included_ai_calls": 1000,
    "included_minutes": 500,
    "extra_call_price": "0.05",
    "extra_minute_price": "0.29",
}
MONEY = {
    "monthly_price": "Monthly price",
    "extra_call_price": "Price per extra call",
    "extra_minute_price": "Price per extra minute",
}
COUNTS = {"included_ai_calls": "Included AI calls", "included_minutes": "Included minutes"}
LABELS = {"name": "Name", **MONEY, **COUNTS}


@pytest.fixture
def client(schema):
    with TestClient(application.app) as client:
        yield client


@pytest.fixture
def owner(client):
    sign_up(client)
    return client


def add(client, **changes):
    response = client.post("/api/plans", json={**STARTER, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def plans(client, **filters):
    response = client.get("/api/plans", params=filters)
    assert response.status_code == 200
    return response.json()["plans"]


def names(client, **filters):
    return [plan["name"] for plan in plans(client, **filters)]


def edit(client, plan_id, **changes):
    return client.post(f"/api/plans/{plan_id}", json={**STARTER, **changes})


def delete(client, plan_id):
    return client.post(f"/api/plans/{plan_id}/delete", json={})


def refused(response, label):
    assert response.status_code == 400, response.text
    assert label.lower() in response.json()["detail"].lower()


# Add

def test_an_added_plan_is_listed_with_all_its_values(owner):
    plan = add(owner)
    assert plan == {"id": plan["id"], **STARTER}
    assert plans(owner) == [plan]


def test_values_typed_in_a_form_are_stored_exactly(owner):
    plan = add(owner, name="  Pro  ", monthly_price="19.9", included_ai_calls=" 2000 ",
               included_minutes="0", extra_call_price="1.15", extra_minute_price=0.29)
    assert plan == {"id": plan["id"], "name": "Pro", "monthly_price": "19.90", "included_ai_calls": 2000,
                    "included_minutes": 0, "extra_call_price": "1.15", "extra_minute_price": "0.29"}
    assert plans(owner) == [plan]


def test_nothing_included_and_nothing_charged_is_allowed(owner):
    plan = add(owner, monthly_price="0", included_ai_calls=0, included_minutes=0,
               extra_call_price="0", extra_minute_price="0")
    assert plan["monthly_price"] == "0.00" and plan["included_ai_calls"] == 0


def test_the_largest_values_are_kept_exactly(owner):
    plan = add(owner, name="x" * 100, monthly_price="999999999.99", included_ai_calls=999999999,
               included_minutes=999999999)
    assert plans(owner) == [plan]
    assert plan["monthly_price"] == "999999999.99" and plan["included_minutes"] == 999999999


@pytest.mark.parametrize("name", ["", "   ", None, 7, "x" * 101, "two\nlines", "zero\x00byte"])
def test_a_bad_name_is_refused(owner, name):
    refused(owner.post("/api/plans", json={**STARTER, "name": name}), "name")
    assert plans(owner) == []


@pytest.mark.parametrize("field", MONEY)
@pytest.mark.parametrize("value", ["", "-1", "0.001", "1,50", "abc", "1000000000", None, True])
def test_a_bad_price_is_refused(owner, field, value):
    refused(owner.post("/api/plans", json={**STARTER, field: value}), MONEY[field])
    assert plans(owner) == []


@pytest.mark.parametrize("field", COUNTS)
@pytest.mark.parametrize("value", ["", "-1", -1, 1.5, "1.0", "1e3", "abc", 1000000000, None, True])
def test_a_bad_included_amount_is_refused(owner, field, value):
    refused(owner.post("/api/plans", json={**STARTER, field: value}), COUNTS[field])
    assert plans(owner) == []


@pytest.mark.parametrize("field", LABELS)
def test_a_missing_value_is_refused(owner, field):
    body = {key: value for key, value in STARTER.items() if key != field}
    refused(owner.post("/api/plans", json=body), LABELS[field])
    assert plans(owner) == []


def test_a_body_that_is_not_a_plan_is_refused(owner):
    assert owner.post("/api/plans", json=["Starter"]).status_code == 400
    assert plans(owner) == []


# Edit

def test_an_edit_changes_every_value_of_that_plan_only(owner):
    plan = add(owner)
    kept = add(owner, name="Kept")
    new = {"name": "Growth", "monthly_price": "99.50", "included_ai_calls": 5000, "included_minutes": 2000,
           "extra_call_price": "0.04", "extra_minute_price": "0.20"}
    response = edit(owner, plan["id"], **new)
    assert response.status_code == 200
    assert response.json() == {"id": plan["id"], **new}
    assert plans(owner) == [{"id": plan["id"], **new}, kept]


@pytest.mark.parametrize("field, value", [
    ("name", " "), ("monthly_price", "-5"), ("extra_call_price", "0.005"), ("included_minutes", -1),
])
def test_a_refused_edit_leaves_the_plan_as_it_was(owner, field, value):
    plan = add(owner)
    refused(edit(owner, plan["id"], **{field: value}), LABELS[field])
    assert plans(owner) == [plan]


# Delete

def test_a_deleted_plan_is_gone_and_the_others_stay(owner):
    plan = add(owner)
    kept = add(owner, name="Kept")
    assert delete(owner, plan["id"]).status_code == 200
    assert plans(owner) == [kept]
    assert delete(owner, plan["id"]).status_code == 404
    assert edit(owner, plan["id"]).status_code == 404
    assert plans(owner) == [kept]


@pytest.mark.parametrize("plan_id", ["999999", "0", "-1", "abc", "99999999999999999999"])
def test_a_plan_that_does_not_exist_is_not_found(owner, plan_id):
    for response in (edit(owner, plan_id), delete(owner, plan_id)):
        assert response.status_code == 404
        assert isinstance(response.json()["detail"], str)


# Search

def test_plans_are_listed_by_name(owner):
    for name in ("starter", "Business", "Pro"):
        add(owner, name=name)
    assert names(owner) == ["Business", "Pro", "starter"]


@pytest.mark.parametrize("search, found", [
    ("", ["100% Pro", "Starter", "Starter Plus"]),
    ("  STARTER ", ["Starter", "Starter Plus"]),
    ("plus", ["Starter Plus"]),
    ("%", ["100% Pro"]),
    ("_", []),
    ("' OR '1'='1", []),
    ("nothing like this", []),
])
def test_plans_can_be_searched_by_name(owner, search, found):
    for name in ("Starter", "Starter Plus", "100% Pro"):
        add(owner, name=name)
    assert names(owner, search=search) == found


# Who may use them

def test_another_owner_cannot_see_change_or_delete_a_plan(owner):
    plan = add(owner)
    other = browser()
    sign_up(other, OTHER)

    assert plans(other) == []
    assert plans(other, search="Starter") == []
    for response in (edit(other, plan["id"], name="Taken"), delete(other, plan["id"])):
        assert response.status_code == 404
        assert "Starter" not in response.text
    assert plans(owner) == [plan]
    assert entries(other) == []


@pytest.mark.parametrize("who, status", [("nobody", 401), ("customer admin", 403)])
def test_only_an_owner_can_use_plans(owner, who, status):
    plan = add(owner)
    visitor = browser()
    if who == "customer admin":
        add_customer_admin(visitor)
    responses = [
        visitor.get("/api/plans"),
        visitor.post("/api/plans", json=STARTER),
        edit(visitor, plan["id"], name="Taken"),
        delete(visitor, plan["id"]),
    ]
    for response in responses:
        assert response.status_code == status
    assert plans(owner) == [plan]


def test_a_change_that_is_not_sent_as_json_is_refused(owner):
    plan = add(owner)
    form = {"content-type": "application/x-www-form-urlencoded"}
    for address in ("/api/plans", f"/api/plans/{plan['id']}", f"/api/plans/{plan['id']}/delete"):
        assert owner.post(address, content="name=Taken", headers=form).status_code == 415
    assert plans(owner) == [plan]


# History

def test_adding_editing_and_deleting_are_recorded(owner):
    plan = add(owner)
    edit(owner, plan["id"], name="Growth")
    delete(owner, plan["id"])
    deleted, changed, added = entries(owner)
    assert (added["action"], added["what"]) == ("added", "Plan Starter")
    assert changed["action"] == "changed" and "Growth" in changed["what"]
    assert (deleted["action"], deleted["what"]) == ("deleted", "Plan Growth")


def test_a_refused_change_is_not_recorded(owner):
    owner.post("/api/plans", json={**STARTER, "monthly_price": "-1"})
    delete(owner, 999999)
    assert entries(owner) == []


def test_a_plan_is_not_saved_if_its_history_cannot_be(owner, monkeypatch):
    def fail(*_args):
        raise RuntimeError("history could not be written")

    monkeypatch.setattr(history, "record", fail)
    with pytest.raises(RuntimeError):
        owner.post("/api/plans", json=STARTER)
    assert plans(owner) == []


# Screen

def test_page_has_a_searchable_plans_table_and_a_plan_form(client):
    page = Page(client.get("/").text)
    assert any(tag == "a" and a.get("href") == "#/plans" for tag, a in page.tags)
    assert any(tag == "input" and a.get("id") == "plan-search" and a.get("type") == "search"
               for tag, a in page.tags)
    assert any(tag == "table" and a.get("id") == "plans-table" for tag, a in page.tags)
    labelled = {a.get("for") for tag, a in page.tags if tag == "label"}
    for field in LABELS:
        inputs = [a for tag, a in page.tags if tag == "input" and a.get("name") == field]
        assert inputs and inputs[0].get("id") in labelled, field
    for words in ("Plans", "Add plan", *LABELS.values()):
        assert words in page.words, words
