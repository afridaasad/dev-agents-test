"""The vendor portal: a vendor completes their own profile, can save part of it and return later.

Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
from datetime import datetime, timedelta, timezone

import pytest

from test_auth import (PASSWORD, add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_up)
from test_invite import accept, invite
from test_pages import Page
from test_team import add_member, company, reset_link, signed_in  # noqa: F401 (fixture)
from test_vendor_edit import edit, remove, stored, vendor_login, view
from test_vendors import add_vendor, added, history
from vendors import TRADES

EMPTY = {"address": "", "tax_id": "", "trades": []}
FULL = {"address": "12 Main St\nSpringfield, IL 62701", "tax_id": "12-3456789",
        "trades": ["Electrical", "Plumbing"]}


def profile(client):
    response = client.get("/api/portal/profile")
    assert response.status_code == 200, response.text
    return response.json()["profile"]


def save(client, **changes):
    """Sends the whole form, as the page does: empty except for these changes."""
    return client.post("/api/portal/profile", json={**EMPTY, **changes})


def saved(client, **changes):
    response = save(client, **changes)
    assert response.status_code == 200, response.text
    return response.json()["profile"]


def part(shown):
    """The part of the profile that the vendor fills in."""
    return {field: shown[field] for field in EMPTY}


@pytest.fixture
def vendor(company, new_client, domain):
    """A signed-in vendor (client, vendor id, user id)."""
    vendor_id, user_id = vendor_login(company[2], f"vic@{domain}")
    return signed_in(new_client, f"vic@{domain}"), vendor_id, user_id


# From the invite link to the portal

def test_an_invited_vendor_sets_a_password_and_completes_the_profile_over_two_visits(company, new_client, domain):
    admin = company[0]
    added_vendor = added(admin, domain)
    assert accept(new_client(), invite(admin, added_vendor["id"])).status_code == 200

    first = signed_in(new_client, f"vic@{domain}")
    assert profile(first) == {"company": "Acme Build", "company_name": "Pipes Ltd", "contact_name": "Vic Vendor",
                              "email": f"vic@{domain}", "phone": "+1 555 0100", "trade": "Plumbing", **EMPTY}
    assert part(saved(first, address=FULL["address"])) == {**EMPTY, "address": FULL["address"]}
    assert first.post("/api/auth/signout").status_code == 200

    second = signed_in(new_client, f"vic@{domain}")
    assert part(profile(second)) == {**EMPTY, "address": FULL["address"]}
    assert part(saved(second, **FULL)) == FULL
    assert part(profile(signed_in(new_client, f"vic@{domain}"))) == FULL


# Saving

@pytest.mark.parametrize("field", list(EMPTY))
def test_any_one_part_can_be_saved_on_its_own(vendor, field):
    client = vendor[0]

    saved(client, **{field: FULL[field]})

    assert part(profile(client)) == {**EMPTY, field: FULL[field]}


def test_a_saved_value_can_be_cleared_again(vendor):
    client = vendor[0]
    saved(client, **FULL)

    saved(client)

    assert part(profile(client)) == EMPTY


def test_spaces_are_trimmed_line_breaks_kept_and_repeated_trades_stored_once(vendor):
    client, vendor_id, _ = vendor

    saved(client, address="  12 Main St\r\nSpringfield \n", tax_id=" 12-3456789 ",
          trades=["Plumbing", "Plumbing"])

    row = stored(vendor_id)
    assert (row["address"], row["tax_id"], row["trades"]) == ("12 Main St\nSpringfield", "12-3456789",
                                                             ["Plumbing"])


def test_the_longest_values_and_every_trade_are_accepted(vendor):
    client = vendor[0]
    longest = {"address": "a" * 500, "tax_id": "1" * 50, "trades": list(TRADES)}

    saved(client, **longest)

    shown = part(profile(client))
    assert (shown["address"], shown["tax_id"]) == (longest["address"], longest["tax_id"])
    assert sorted(shown["trades"]) == sorted(TRADES)


@pytest.mark.parametrize("field, value", [
    ("address", "a" * 501), ("address", "12 Main\x00St"), ("tax_id", "1" * 51), ("tax_id", "12\x00"),
    ("tax_id", "12\n34"), ("trades", ["Dragon taming"]), ("trades", ["Plumbing", ""]),
])
def test_a_bad_value_is_refused_beside_the_field_and_saves_nothing(company, vendor, field, value):
    client, vendor_id, _ = vendor
    saved(client, **FULL)
    before = stored(vendor_id), history(company[2])

    response = save(client, **{**FULL, "address": "New address", field: value})

    assert response.status_code == 400, response.text
    assert list(response.json()["fields"]) == [field]
    assert (stored(vendor_id), history(company[2])) == before


def test_trades_sent_as_something_other_than_a_list_are_refused_plainly(vendor):
    client, vendor_id, _ = vendor
    before = stored(vendor_id)

    response = save(client, trades="Plumbing")

    assert response.status_code == 400
    assert list(response.json()) == ["error"]
    assert stored(vendor_id) == before


def test_saving_the_profile_leaves_the_admins_details_alone(vendor):
    client, vendor_id, _ = vendor
    before = stored(vendor_id)

    saved(client, **FULL, company_name="Hacked Ltd", email="x@example.test", trade="Roofing")

    after = stored(vendor_id)
    for field in ("company_id", "company_name", "contact_name", "email", "phone", "trade", "removed_at"):
        assert after[field] == before[field], field


def test_an_admins_edit_keeps_what_the_vendor_filled_in(company, vendor, domain):
    client, vendor_id, _ = vendor
    saved(client, **FULL)

    assert edit(company[0], domain, vendor_id, phone="+1 555 0199").status_code == 200

    shown = profile(client)
    assert part(shown) == FULL
    assert shown["phone"] == "+1 555 0199"


# History

def test_a_save_records_who_what_and_when_without_the_values(company, vendor):
    client, vendor_id, user_id = vendor
    before = datetime.now(timezone.utc) - timedelta(minutes=1)

    saved(client, address=FULL["address"], tax_id=FULL["tax_id"])

    [entry] = history(company[2])
    assert (entry["vendor_id"], entry["user_id"], entry["who"]) == (vendor_id, user_id, "Sam")
    what = entry["what"].lower()
    assert "address" in what and "tax id" in what and "trades" not in what  # only what changed
    assert FULL["tax_id"] not in entry["what"]
    assert before < entry["at"] < datetime.now(timezone.utc) + timedelta(minutes=1)


def test_saving_without_a_change_records_nothing(company, vendor):
    client = vendor[0]
    saved(client, **FULL)

    saved(client, **FULL)

    assert len(history(company[2])) == 1


# A vendor sees only their own

def test_a_vendor_reads_and_changes_only_their_own_record(company, vendor, new_client, domain):
    client, vendor_id, _ = vendor
    neighbour_id, _ = vendor_login(company[2], f"nel@{domain}")
    other_company = sign_up(new_client(), domain, company_name="Other Build", email=f"bea@{domain}")["company"]
    stranger_id, _ = vendor_login(other_company["id"], f"sol@{domain}")
    before = stored(neighbour_id), stored(stranger_id)

    # Naming another vendor in the request changes nothing about whose record is used.
    for other_id in (neighbour_id, stranger_id):
        response = client.post("/api/portal/profile", json={**FULL, "vendor_id": other_id, "id": other_id})
        assert response.status_code == 200, response.text
        shown = client.get(f"/api/portal/profile?vendor_id={other_id}").json()["profile"]
        assert (shown["email"], shown["company"]) == (f"vic@{domain}", "Acme Build")

    assert (stored(neighbour_id), stored(stranger_id)) == before
    assert stored(vendor_id)["tax_id"] == FULL["tax_id"]
    assert part(profile(signed_in(new_client, f"nel@{domain}"))) == EMPTY
    theirs = profile(signed_in(new_client, f"sol@{domain}"))
    assert (theirs["company"], part(theirs)) == ("Other Build", EMPTY)


@pytest.mark.parametrize("request_as_staff", [
    lambda client, domain, ids: view(client, ids["own"]),
    lambda client, domain, ids: view(client, ids["neighbour"]),
    lambda client, domain, ids: add_vendor(client, domain, email=f"new@{domain}"),
    lambda client, domain, ids: edit(client, domain, ids["neighbour"]),
    lambda client, domain, ids: remove(client, ids["neighbour"]),
    lambda client, domain, ids: client.post(f"/api/vendors/{ids['neighbour']}/invite-link", json={}),
    lambda client, domain, ids: client.get("/api/team"),
    lambda client, domain, ids: add_member(client, f"rae@{domain}", "admin"),
    lambda client, domain, ids: reset_link(client, ids["admin"]),
], ids=["own record", "other record", "add", "edit", "remove", "invite", "team", "add member", "reset link"])
def test_a_vendor_cannot_make_staff_requests(company, vendor, domain, request_as_staff):
    client, vendor_id, _ = vendor
    neighbour = added(company[0], domain, email=f"nel@{domain}")
    ids = {"own": vendor_id, "neighbour": neighbour["id"], "admin": company[1]}
    before = stored(neighbour["id"]), history(company[2])

    response = request_as_staff(client, domain, ids)

    assert response.status_code == 403, response.text
    assert "Pipes" not in response.text
    assert (stored(neighbour["id"]), history(company[2])) == before


@pytest.mark.parametrize("role, status", [("admin", 403), ("reviewer", 403), (None, 401)])
def test_only_a_vendor_has_a_profile(company, new_client, domain, role, status):
    admin, _, company_id = company
    client = admin
    if role == "reviewer":
        add_user(company_id, f"sam@{domain}", role)
        client = signed_in(new_client, f"sam@{domain}")
    elif role is None:
        client = new_client()

    for response in (client.get("/api/portal/profile"), save(client, **FULL)):
        assert response.status_code == status
        assert response.json()["error"]

    assert history(company_id) == []


def test_a_removed_vendor_can_no_longer_read_or_save_the_profile(company, vendor):
    client, vendor_id, _ = vendor
    assert remove(company[0], vendor_id).status_code == 200
    before = stored(vendor_id)

    assert client.get("/api/portal/profile").status_code == 401
    assert save(client, **FULL).status_code == 401
    assert stored(vendor_id) == before


def test_the_profile_is_not_saved_without_the_app_header(vendor):
    client, vendor_id, _ = vendor
    before = stored(vendor_id)
    del client.headers["X-Requested-With"]

    assert save(client, **FULL).status_code == 403
    assert stored(vendor_id) == before


# The screen

def test_the_portal_form_has_labels_places_for_errors_and_every_trade(client):
    page = Page(client.get("/").text)
    inside = [(tag, attrs) for tag, attrs, owner in page.tags if owner == "profile-form"]
    assert inside, "profile-form is missing"
    labelled = {attrs.get("for") for tag, attrs in inside if tag == "label"}
    ids = {attrs.get("id") for _, attrs in inside}
    controls = {attrs.get("name"): (tag, attrs) for tag, attrs in inside if tag in ("input", "textarea")}
    for name, expected in (("address", "textarea"), ("tax_id", "input")):
        tag, attrs = controls[name]
        assert tag == expected
        assert attrs["id"] in labelled
        assert set(attrs["aria-describedby"].split()) <= ids

    boxes = [attrs for tag, attrs in inside if tag == "input" and attrs.get("type") == "checkbox"]
    assert [box["value"] for box in boxes] == list(TRADES)
    assert all(box["name"] == "trades" and box["id"] in labelled for box in boxes)
    [group] = [attrs for tag, attrs in inside if tag == "fieldset"]
    assert group["aria-describedby"] == "profile-trades-error" and group["aria-describedby"] in ids
    assert [attrs for tag, attrs in inside if tag == "button" and attrs.get("type", "submit") == "submit"]


def test_the_portal_has_loading_and_error_states_and_the_scripts_use_it(client):
    page = Page(client.get("/").text)
    by_id = {attrs["id"]: attrs for _, attrs, _ in page.tags if "id" in attrs}
    assert "view-portal" in by_id and "portal-loading" in by_id and "portal-retry" in by_id
    assert by_id["portal-error"].get("role") == "alert"
    assert "#/portal" in {link.get("href") for link in page.all("a")}
    assert "portal/profile" in client.get("/static/js/portal.js").text
    assert "./portal.js" in client.get("/static/js/main.js").text
