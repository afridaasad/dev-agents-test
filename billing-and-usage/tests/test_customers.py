"""Chunk 5, requirements 3 and 11: add a customer on a plan, with a one-use invite link valid 7 days
for its admin to set a password; search and filter by plan. A plan with customers cannot be deleted."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app as application
import auth
import db
from test_auth import assert_signed_out, rows, sign_in
from test_history import EMAIL, OTHER, PASSWORD, Page, add_customer_admin, browser, entries, sign_up
from test_plans import add as add_plan
from test_plans import delete as delete_plan
from test_plans import plans

ADMIN = "admin@acme.example"
ADMIN_PASSWORD = "acme secret 77"
NEW_PASSWORD = "acme changed 88"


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


def today():
    return datetime.now(timezone.utc).date()


def body(plan, **changes):
    return {"name": "Acme Builders", "email": ADMIN, "plan_id": plan["id"], **changes}


def add(client, plan, **changes):
    response = client.post("/api/customers", json=body(plan, **changes))
    assert response.status_code == 201, response.text
    return response.json()


def customers(client, **filters):
    response = client.get("/api/customers", params=filters)
    assert response.status_code == 200
    return response.json()["customers"]


def names(client, **filters):
    return [customer["name"] for customer in customers(client, **filters)]


def view(client, customer_id):
    return client.get(f"/api/customers/{customer_id}")


def new_link(client, customer_id):
    return client.post(f"/api/customers/{customer_id}/invite", json={})


def token_of(answer):
    """The link is relative, so that it works under any path prefix."""
    start = "#/invite/"
    assert answer["invite_link"].startswith(start), answer["invite_link"]
    return answer["invite_link"][len(start):]


def accept(client, token, password=ADMIN_PASSWORD):
    return client.post("/api/invite", json={"token": token, "password": password})


def expire_in(interval):
    with db.connect() as connection:
        connection.execute("UPDATE invites SET expires_at = now() + %s::interval", (interval,))


def assert_link_refused(response):
    assert response.status_code == 404, response.text
    assert "link" in response.json()["detail"].lower()


# Add

def test_an_added_customer_is_listed_and_can_be_viewed(owner, plan):
    added = add(owner, plan)
    customer = {key: value for key, value in added.items() if key != "invite_link"}
    assert customer == {
        "id": added["id"], "name": "Acme Builders", "email": ADMIN, "plan_id": plan["id"],
        "plan_name": "Starter", "customer_since": today().isoformat(), "status": "invited",
    }
    assert customers(owner) == [customer]
    assert view(owner, added["id"]).json() == customer
    assert len(token_of(added)) >= 32


def test_typed_values_are_tidied(owner, plan):
    added = add(owner, plan, name="  Acme Builders  ", email=" Admin@ACME.example ",
                plan_id=str(plan["id"]), customer_since="")
    assert (added["name"], added["email"]) == ("Acme Builders", ADMIN)
    assert added["plan_id"] == plan["id"]
    assert added["customer_since"] == today().isoformat()


@pytest.mark.parametrize("since", ["2024-02-29", "today"])
def test_customer_since_may_be_today_or_in_the_past(owner, plan, since):
    since = today().isoformat() if since == "today" else since
    assert add(owner, plan, customer_since=since)["customer_since"] == since


@pytest.mark.parametrize("since", ["01/02/2026", "2026-02-30", "2026-13-01", "20260101", "yesterday", 7,
                                   "future"])
def test_a_bad_or_future_customer_since_is_refused(owner, plan, since):
    if since == "future":
        since = (today() + timedelta(days=1)).isoformat()
    response = owner.post("/api/customers", json=body(plan, customer_since=since))
    assert response.status_code == 400, response.text
    assert "customer since" in response.json()["detail"].lower()
    assert customers(owner) == []


@pytest.mark.parametrize("field, value, word", [
    ("name", "", "name"),
    ("name", "   ", "name"),
    ("name", None, "name"),
    ("name", "x" * 101, "name"),
    ("name", "two\nlines", "name"),
    ("email", "", "email"),
    ("email", "not-an-email", "email"),
    ("email", None, "email"),
    ("plan_id", "", "plan"),
    ("plan_id", None, "plan"),
])
def test_a_bad_value_is_refused(owner, plan, field, value, word):
    response = owner.post("/api/customers", json=body(plan, **{field: value}))
    assert response.status_code == 400, response.text
    assert word in response.json()["detail"].lower()
    assert customers(owner) == []


def test_the_longest_name_is_allowed(owner, plan):
    assert add(owner, plan, name="x" * 100)["name"] == "x" * 100


@pytest.mark.parametrize("plan_id", [999999, "abc", -1, "99999999999999999999"])
def test_a_plan_that_does_not_exist_is_not_found(owner, plan, plan_id):
    response = owner.post("/api/customers", json=body(plan, plan_id=plan_id))
    assert response.status_code == 404, response.text
    assert customers(owner) == []


def test_another_owners_plan_cannot_be_used(owner, plan):
    other = browser()
    sign_up(other, OTHER)
    response = other.post("/api/customers", json=body(plan))
    assert response.status_code == 404
    assert "Starter" not in response.text
    assert customers(other) == []


@pytest.mark.parametrize("taken", [EMAIL, ADMIN.upper()])
def test_an_email_can_be_used_only_once(owner, plan, taken):
    """Neither an account's email nor another customer's, waiting or not."""
    add(owner, plan)
    response = owner.post("/api/customers", json=body(plan, name="Second", email=taken))
    assert response.status_code == 409, response.text
    assert "email" in response.json()["detail"].lower()
    assert names(owner) == ["Acme Builders"]


# Invite link

def test_the_link_sets_the_password_and_signs_the_admin_in(owner, plan):
    added = add(owner, plan)
    admin = browser()
    response = accept(admin, token_of(added))
    assert response.status_code == 200, response.text
    assert response.json() == {"email": ADMIN, "role": "customer_admin"}
    assert admin.get("/api/me").json() == {"email": ADMIN, "role": "customer_admin"}

    again = browser()
    assert sign_in(again, ADMIN, ADMIN_PASSWORD).status_code == 200
    assert view(owner, added["id"]).json()["status"] == "active"


def test_the_link_works_only_once(owner, plan):
    token = token_of(add(owner, plan))
    assert accept(browser(), token).status_code == 200
    visitor = browser()
    assert_link_refused(accept(visitor, token, NEW_PASSWORD))
    assert_signed_out(visitor)
    assert sign_in(visitor, ADMIN, NEW_PASSWORD).status_code == 401
    assert sign_in(visitor, ADMIN, ADMIN_PASSWORD).status_code == 200


def test_the_link_works_only_once_even_when_used_twice_at_the_same_moment(owner, plan):
    token = token_of(add(owner, plan))
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda _: accept(browser(), token), range(2)))
    assert sorted(answer.status_code for answer in answers) == [200, 404]


def test_the_link_is_valid_for_7_days(owner, plan):
    add(owner, plan)
    with db.connect() as connection:
        [(left,)] = connection.execute("SELECT expires_at - now() FROM invites").fetchall()
    assert timedelta(days=7, minutes=-1) < left <= timedelta(days=7)


def test_a_link_about_to_expire_still_works(owner, plan):
    token = token_of(add(owner, plan))
    expire_in("1 minute")
    assert accept(browser(), token).status_code == 200


def test_an_expired_link_is_refused(owner, plan):
    added = add(owner, plan)
    expire_in("-1 second")
    visitor = browser()
    assert_link_refused(accept(visitor, token_of(added)))
    assert_signed_out(visitor)
    assert sign_in(visitor, ADMIN, ADMIN_PASSWORD).status_code == 401
    assert view(owner, added["id"]).json()["status"] == "invite_expired"


def test_a_new_link_replaces_the_old_one(owner, plan):
    added = add(owner, plan)
    expire_in("-1 second")
    response = new_link(owner, added["id"])
    assert response.status_code == 200, response.text
    fresh = token_of(response.json())
    assert fresh != token_of(added)
    assert view(owner, added["id"]).json()["status"] == "invited"
    expire_in("1 day")  # so the old link is refused for being replaced, not for its age
    assert_link_refused(accept(browser(), token_of(added)))
    assert accept(browser(), fresh).status_code == 200


def test_a_new_link_leaves_other_customers_links_alone(owner, plan):
    first = add(owner, plan)
    second = add(owner, plan, name="Second", email="second@customer.example")
    new_link(owner, first["id"])
    assert accept(browser(), token_of(second)).json()["email"] == "second@customer.example"


def test_a_new_link_resets_the_password_and_ends_earlier_sessions(owner, plan):
    added = add(owner, plan)
    old_session = browser()
    accept(old_session, token_of(added))

    fresh = token_of(new_link(owner, added["id"]).json())
    assert old_session.get("/api/me").status_code == 200  # nothing changes until the link is used

    admin = browser()
    assert accept(admin, fresh, NEW_PASSWORD).status_code == 200
    assert_signed_out(old_session)
    assert admin.get("/api/me").status_code == 200
    assert owner.get("/api/me").status_code == 200
    assert sign_in(browser(), ADMIN, ADMIN_PASSWORD).status_code == 401
    assert sign_in(browser(), ADMIN, NEW_PASSWORD).status_code == 200


@pytest.mark.parametrize("length, status", [(7, 400), (8, 200), (200, 200), (201, 400)])
def test_password_length_limits_and_a_refusal_keeps_the_link(owner, plan, length, status):
    token = token_of(add(owner, plan))
    admin = browser()
    response = accept(admin, token, "p" * length)
    assert response.status_code == status, response.text
    if status == 400:
        assert "password" in response.json()["detail"].lower()
        assert_signed_out(admin)
        assert accept(admin, token).status_code == 200


@pytest.mark.parametrize("token", ["", "made-up-token", None, 7])
def test_a_made_up_link_is_refused(owner, plan, token):
    add(owner, plan)
    assert_link_refused(accept(browser(), token))


@pytest.mark.parametrize("typed", [ADMIN, f"  {ADMIN.upper()} "])
def test_an_invited_email_cannot_create_an_owner_account(owner, plan, typed):
    added = add(owner, plan)
    expire_in("-1 second")  # it stays the customer's email even when the link has run out
    visitor = browser()
    response = visitor.post("/api/signup", json={"email": typed, "password": PASSWORD})
    assert response.status_code == 409, response.text
    assert "invite link" in response.json()["detail"]
    assert_signed_out(visitor)
    assert len(rows("users")) == 1

    fresh = token_of(new_link(owner, added["id"]).json())
    assert accept(visitor, fresh).json() == {"email": ADMIN, "role": "customer_admin"}


def test_a_link_cannot_take_over_an_account_made_since(owner, plan):
    token = token_of(add(owner, plan))
    with db.connect() as connection:  # sign-up refuses this email, so the account is made directly
        connection.execute("INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'owner')",
                           (ADMIN, auth.hash_password(PASSWORD)))
    taker = browser()
    response = accept(browser(), token, NEW_PASSWORD)
    assert response.status_code == 409, response.text
    assert sign_in(taker, ADMIN, NEW_PASSWORD).status_code == 401
    assert sign_in(taker, ADMIN, PASSWORD).json()["role"] == "owner"


def test_the_link_and_password_are_stored_only_as_hashes_and_not_shown_again(owner, plan):
    added = add(owner, plan)
    token = token_of(added)
    for stored in rows("invites") + rows("history"):
        assert token not in stored
    assert token not in owner.get("/api/customers").text
    assert token not in view(owner, added["id"]).text

    response = accept(browser(), token)
    assert ADMIN_PASSWORD not in response.text
    for stored in rows("users") + rows("invites") + rows("history"):
        assert ADMIN_PASSWORD not in stored


def test_changes_must_be_sent_as_json(owner, plan):
    added = add(owner, plan)
    form = {"content-type": "application/x-www-form-urlencoded"}
    for address in ("/api/customers", f"/api/customers/{added['id']}/invite", "/api/invite"):
        assert owner.post(address, content="name=Taken", headers=form).status_code == 415
    assert accept(browser(), token_of(added)).status_code == 200


# Plan in use

def test_a_plan_with_a_customer_cannot_be_deleted(owner, plan):
    unused = add_plan(owner, name="Unused")
    add(owner, plan)
    response = delete_plan(owner, plan["id"])
    assert response.status_code == 409, response.text
    assert "customer" in response.json()["detail"].lower()
    assert [item["name"] for item in plans(owner)] == ["Starter", "Unused"]
    assert not any(entry["action"] == "deleted" for entry in entries(owner))
    assert delete_plan(owner, unused["id"]).status_code == 200


def test_refusing_to_delete_a_used_plan_says_what_to_do_next(owner, plan):
    add(owner, plan)
    message = delete_plan(owner, plan["id"]).json()["detail"]
    assert "Customers page" in message and "choose a different plan" in message
    assert "1st of next month" in message  # moving them today does not free the plan yet


# Search and filter

@pytest.fixture
def filled(owner, plan):
    pro = add_plan(owner, name="Pro")
    add(owner, plan, name="beta Homes", email="boss@beta.example")
    add(owner, pro, name="Acme Builders")
    add(owner, pro, name="100% Roofing", email="hi@roof.example")
    return {"Starter": plan["id"], "Pro": pro["id"]}


@pytest.mark.parametrize("search, plan_name, found", [
    ("", "", ["100% Roofing", "Acme Builders", "beta Homes"]),
    ("  ACME ", "", ["Acme Builders"]),
    ("beta.example", "", ["beta Homes"]),
    ("%", "", ["100% Roofing"]),
    ("_", "", []),
    ("' OR '1'='1", "", []),
    ("", "Pro", ["100% Roofing", "Acme Builders"]),
    ("", "Starter", ["beta Homes"]),
    ("acme", "Pro", ["Acme Builders"]),
    ("acme", "Starter", []),
])
def test_customers_can_be_searched_and_filtered_by_plan(owner, filled, search, plan_name, found):
    assert names(owner, search=search, plan=filled.get(plan_name, "")) == found


@pytest.mark.parametrize("plan_filter", ["999999", "abc", "99999999999999999999"])
def test_filtering_by_a_plan_that_does_not_exist_finds_nothing(owner, filled, plan_filter):
    assert names(owner, plan=plan_filter) == []


# Who may use them

def test_another_owner_cannot_see_a_customer_or_make_its_link(owner, plan):
    added = add(owner, plan)
    other = browser()
    sign_up(other, OTHER)

    assert customers(other) == []
    assert customers(other, search="Acme") == []
    assert customers(other, plan=plan["id"]) == []
    for response in (view(other, added["id"]), new_link(other, added["id"])):
        assert response.status_code == 404
        assert "Acme" not in response.text
    assert entries(other) == []
    assert accept(browser(), token_of(added)).status_code == 200


@pytest.mark.parametrize("customer_id", ["999999", "0", "-1", "abc", "99999999999999999999"])
def test_a_customer_that_does_not_exist_is_not_found(owner, customer_id):
    for response in (view(owner, customer_id), new_link(owner, customer_id)):
        assert response.status_code == 404
        assert isinstance(response.json()["detail"], str)


@pytest.mark.parametrize("who, status", [("nobody", 401), ("customer admin", 403)])
def test_only_an_owner_can_manage_customers(owner, plan, who, status):
    added = add(owner, plan)
    visitor = browser()
    if who == "customer admin":
        add_customer_admin(visitor)
    responses = [
        visitor.get("/api/customers"),
        visitor.post("/api/customers", json=body(plan, name="Taken", email="taken@x.example")),
        view(visitor, added["id"]),
        new_link(visitor, added["id"]),
    ]
    for response in responses:
        assert response.status_code == status
        assert "Acme" not in response.text
    assert names(owner) == ["Acme Builders"]


# History

def test_adding_a_new_link_and_setting_the_password_are_recorded(owner, plan):
    added = add(owner, plan)
    fresh = token_of(new_link(owner, added["id"]).json())
    accept(browser(), fresh)

    accepted, linked, created, _plan_added = entries(owner)
    assert (created["who"], created["action"], created["what"]) == (EMAIL, "added", "Customer Acme Builders")
    assert linked["who"] == EMAIL and "Acme Builders" in linked["what"]
    assert accepted["who"] == ADMIN and "Acme Builders" in accepted["what"]


def test_a_refused_change_is_not_recorded(owner, plan):
    owner.post("/api/customers", json=body(plan, name=""))
    new_link(owner, 999999)
    accept(browser(), "made-up-token")
    assert [entry["what"] for entry in entries(owner)] == ["Plan Starter"]


# Screen

def test_page_has_a_searchable_customers_table_and_the_forms(client):
    page = Page(client.get("/").text)

    def has(tag, **wanted):
        return any(name == tag and all(a.get(key) == value for key, value in wanted.items())
                   for name, a in page.tags)

    assert has("a", href="#/customers")
    assert has("input", id="customer-search", type="search")
    assert has("select", id="customer-plan-filter")
    assert has("table", id="customers-table")
    assert has("input", name="customer_since", type="date")
    assert has("select", name="plan_id")
    assert has("form", id="invite-form")
    labelled = {a.get("for") for tag, a in page.tags if tag == "label"}
    for field in ("name", "email", "plan_id", "customer_since"):
        assert any(a.get("name") == field and a.get("id") in labelled for _, a in page.tags), field
    for words in ("Customers", "Add customer", "Customer since", "Set password"):
        assert words in page.words, words
