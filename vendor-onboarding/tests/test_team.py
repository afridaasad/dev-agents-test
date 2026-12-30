"""Team logins and password links.

Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
import secrets
from datetime import timedelta

import pytest

import db
from test_auth import (COOKIE, PASSWORD, add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_in, sign_up, stored_users)

NEW_PASSWORD = secrets.token_urlsafe(12)
THIRD_PASSWORD = secrets.token_urlsafe(12)
PREFIX = "#/set-password/"  # relative, because the app is published under a path prefix


@pytest.fixture
def company(new_client, domain):
    """A signed-in Admin (client, id) and the company's id."""
    admin = new_client()
    company_id = sign_up(admin, domain)["company"]["id"]
    [user] = stored_users(domain)
    return admin, user["id"], company_id


def signed_in(new_client, email, password=PASSWORD):
    client = new_client()
    assert sign_in(client, email, password).status_code == 200
    return client


def team(client):
    response = client.get("/api/team")
    assert response.status_code == 200, response.text
    return {user["email"]: user for user in response.json()["users"]}


def add_member(client, email, role="reviewer", name="Rae Reviewer"):
    return client.post("/api/team", json={"name": name, "email": email, "role": role})


def added(client, email, role="reviewer"):
    response = add_member(client, email, role)
    assert response.status_code == 201, response.text
    return response.json()


def change_role(client, user_id, role):
    return client.post(f"/api/team/{user_id}/role", json={"role": role})


def remove(client, user_id):
    return client.post(f"/api/team/{user_id}/remove", json={})


def reset_link(client, user_id):
    return client.post(f"/api/team/{user_id}/reset-link", json={})


def token_of(link):
    assert link.startswith(PREFIX), link
    return link[len(PREFIX):]


def set_password(client, token, password=NEW_PASSWORD):
    return client.post("/api/auth/set-password", json={"token": token, "password": password})


def links_of(user_id):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM password_links WHERE user_id = %s ORDER BY created_at",
                            (user_id,)).fetchall()


# List and add

def test_the_list_shows_the_companys_team_without_vendors_or_secrets(company, domain):
    admin, admin_id, company_id = company
    add_user(company_id, f"sam@{domain}", "reviewer")
    add_user(company_id, f"vic@{domain}", "vendor")
    assert team(admin) == {
        f"ada@{domain}": {"id": admin_id, "name": "Ada Admin", "email": f"ada@{domain}", "role": "admin",
                          "has_password": True},
        f"sam@{domain}": {"id": team(admin)[f"sam@{domain}"]["id"], "name": "Sam", "email": f"sam@{domain}",
                          "role": "reviewer", "has_password": True},
    }


@pytest.mark.parametrize("role", ["admin", "reviewer"])
def test_a_new_member_sets_a_password_with_their_link_and_signs_in(company, new_client, domain, role):
    admin, _, company_id = company
    body = added(admin, f"  rae@{domain} ", role)
    assert body["user"]["email"] == f"rae@{domain}"
    assert (body["user"]["role"], body["user"]["has_password"]) == (role, False)
    assert sign_in(new_client(), f"rae@{domain}", NEW_PASSWORD).status_code == 401

    assert set_password(new_client(), token_of(body["link"])).status_code == 200

    person = sign_in(new_client(), f"rae@{domain}", NEW_PASSWORD).json()
    assert (person["role"], person["company"]["id"]) == (role, company_id)
    assert team(admin)[f"rae@{domain}"]["has_password"] is True


@pytest.mark.parametrize("field, value", [
    ("name", "  "), ("name", "x" * 201), ("email", "no-at-sign"), ("email", ""),
    ("role", "vendor"), ("role", "owner"), ("role", ""),
])
def test_adding_with_bad_details_is_refused_beside_the_field(company, domain, field, value):
    admin = company[0]
    details = {"name": "Rae", "email": f"rae@{domain}", "role": "reviewer", field: value}
    response = admin.post("/api/team", json=details)
    assert response.status_code == 400
    assert response.json()["error"]
    assert list(response.json()["fields"]) == [field]
    assert len(stored_users(domain)) == 1


def test_an_email_already_on_the_team_is_refused(company, domain):
    admin = company[0]
    response = add_member(admin, f"ADA@{domain.upper()}")
    assert response.status_code == 409
    assert response.json()["error"]
    assert list(response.json()["fields"]) == ["email"]
    assert len(stored_users(domain)) == 1


def test_the_same_email_can_be_on_two_companies_teams(company, new_client, domain):
    added(company[0], f"rae@{domain}")
    other = new_client()
    sign_up(other, domain, email=f"bea@{domain}")
    added(other, f"rae@{domain}")


# Change role and remove

def test_a_role_change_takes_effect_at_once(company, new_client, domain):
    admin, _, company_id = company
    user_id = add_user(company_id, f"sam@{domain}", "reviewer")
    sam = signed_in(new_client, f"sam@{domain}")

    response = change_role(admin, user_id, "admin")
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "admin"
    assert sam.get("/api/team").status_code == 200

    assert change_role(admin, user_id, "reviewer").status_code == 200
    assert sam.get("/api/team").status_code == 403


@pytest.mark.parametrize("role", ["vendor", "owner", ""])
def test_a_role_outside_the_team_roles_is_refused(company, domain, role):
    admin, _, company_id = company
    user_id = add_user(company_id, f"sam@{domain}", "reviewer")
    assert change_role(admin, user_id, role).status_code == 400
    assert team(admin)[f"sam@{domain}"]["role"] == "reviewer"


def test_removing_ends_the_sign_in_and_frees_the_email(company, new_client, domain):
    admin, _, company_id = company
    user_id = add_user(company_id, f"sam@{domain}", "reviewer")
    sam = signed_in(new_client, f"sam@{domain}")

    assert remove(admin, user_id).status_code == 200

    assert sam.get("/api/auth/me").status_code == 401
    assert sign_in(new_client(), f"sam@{domain}").status_code == 401
    assert f"sam@{domain}" not in team(admin)
    assert len(stored_users(domain)) == 2  # the record is kept
    assert remove(admin, user_id).status_code == 404
    added(admin, f"sam@{domain}")


def test_a_removed_persons_link_stops_working(company, new_client, domain):
    admin = company[0]
    body = added(admin, f"rae@{domain}")
    assert remove(admin, body["user"]["id"]).status_code == 200
    assert set_password(new_client(), token_of(body["link"])).status_code == 400
    assert sign_in(new_client(), f"rae@{domain}", NEW_PASSWORD).status_code == 401


# The last Admin

@pytest.mark.parametrize("change", [lambda c, i: change_role(c, i, "reviewer"), remove],
                         ids=["demote", "remove"])
def test_the_last_admin_is_protected(company, new_client, domain, change):
    admin, admin_id, company_id = company
    add_user(company_id, f"sam@{domain}", "reviewer")
    other = new_client()  # another company's Admin does not count
    sign_up(other, domain, email=f"bea@{domain}")

    response = change(admin, admin_id)

    assert response.status_code == 409
    assert response.json()["error"]
    assert team(admin)[f"ada@{domain}"]["role"] == "admin"


@pytest.mark.parametrize("change", [lambda c, i: change_role(c, i, "reviewer"), remove],
                         ids=["demote", "remove"])
def test_an_admin_who_has_no_password_yet_does_not_free_the_last_admin(company, domain, change):
    admin, admin_id, _ = company
    pending = added(admin, f"new@{domain}", "admin")["user"]
    assert change(admin, admin_id).status_code == 409
    assert change(admin, pending["id"]).status_code == 200  # the pending one can still be changed


@pytest.mark.parametrize("change", [lambda c, i: change_role(c, i, "reviewer"), remove],
                         ids=["demote", "remove"])
def test_with_two_admins_one_can_step_down_and_then_the_other_cannot(company, new_client, domain, change):
    admin, admin_id, company_id = company
    second_id = add_user(company_id, f"sam@{domain}", "admin")
    second = signed_in(new_client, f"sam@{domain}")

    assert change(admin, admin_id).status_code == 200

    assert change(second, second_id).status_code == 409


def test_saving_the_last_admins_own_role_unchanged_is_fine(company):
    admin, admin_id, _ = company
    assert change_role(admin, admin_id, "admin").status_code == 200


# Password reset links

def test_a_reset_link_changes_the_password_and_ends_old_sign_ins(company, new_client, domain):
    admin, _, company_id = company
    user_id = add_user(company_id, f"sam@{domain}", "reviewer")
    old = signed_in(new_client, f"sam@{domain}")

    response = reset_link(admin, user_id)
    assert response.status_code == 200
    assert old.get("/api/auth/me").status_code == 200  # nothing changes until the link is used
    assert set_password(new_client(), token_of(response.json()["link"])).status_code == 200

    assert old.get("/api/auth/me").status_code == 401
    assert sign_in(new_client(), f"sam@{domain}").status_code == 401
    assert sign_in(new_client(), f"sam@{domain}", NEW_PASSWORD).status_code == 200


def test_a_link_works_once(company, new_client, domain):
    token = token_of(added(company[0], f"rae@{domain}")["link"])
    assert set_password(new_client(), token).status_code == 200

    response = set_password(new_client(), token, THIRD_PASSWORD)

    assert response.status_code == 400
    assert response.json()["error"]
    assert sign_in(new_client(), f"rae@{domain}", NEW_PASSWORD).status_code == 200
    assert sign_in(new_client(), f"rae@{domain}", THIRD_PASSWORD).status_code == 401


@pytest.mark.parametrize("kind", ["new member", "reset"])
def test_a_link_lasts_24_hours_and_then_stops_working(company, new_client, domain, kind):
    admin, _, company_id = company
    if kind == "reset":
        user_id = add_user(company_id, f"rae@{domain}", "reviewer")
        link = reset_link(admin, user_id).json()["link"]
    else:
        body = added(admin, f"rae@{domain}")
        user_id, link = body["user"]["id"], body["link"]
    [stored] = links_of(user_id)
    assert stored["expires_at"] - stored["created_at"] == timedelta(hours=24)
    assert stored["token_hash"] != token_of(link)
    with db.connect() as conn:
        conn.execute("UPDATE password_links SET expires_at = now() - interval '1 second' WHERE user_id = %s",
                     (user_id,))

    response = set_password(new_client(), token_of(link))

    assert response.status_code == 400
    assert response.json()["error"]
    assert sign_in(new_client(), f"rae@{domain}", NEW_PASSWORD).status_code == 401


def test_a_newer_link_cancels_the_earlier_one(company, new_client, domain):
    admin = company[0]
    body = added(admin, f"rae@{domain}")
    newer = reset_link(admin, body["user"]["id"]).json()["link"]
    assert set_password(new_client(), token_of(body["link"])).status_code == 400
    assert set_password(new_client(), token_of(newer)).status_code == 200


@pytest.mark.parametrize("password", ["", "x" * 7, "x" * 201])
def test_a_refused_password_does_not_use_up_the_link(company, new_client, domain, password):
    token = token_of(added(company[0], f"rae@{domain}")["link"])
    response = set_password(new_client(), token, password)
    assert response.status_code == 400
    assert list(response.json()["fields"]) == ["password"]
    assert set_password(new_client(), token, "x" * 8).status_code == 200


@pytest.mark.parametrize("token", ["", "made-up-token"])
def test_an_unknown_link_is_refused(client, token):
    response = set_password(client, token)
    assert response.status_code == 400
    assert response.json()["error"]


# Who may do this

@pytest.mark.parametrize("role, status", [("reviewer", 403), ("vendor", 403), (None, 401)])
def test_only_an_admin_can_manage_logins(company, new_client, domain, role, status):
    admin, admin_id, company_id = company
    if role:
        add_user(company_id, f"sam@{domain}", role)
        client = signed_in(new_client, f"sam@{domain}")
    else:
        client = new_client()
    before = stored_users(domain)

    responses = [client.get("/api/team"), add_member(client, f"new@{domain}", "admin"),
                 change_role(client, admin_id, "reviewer"), remove(client, admin_id),
                 reset_link(client, admin_id)]

    assert [response.status_code for response in responses] == [status] * 5
    assert all(response.json()["error"] for response in responses)
    assert stored_users(domain) == before
    assert links_of(admin_id) == []


def test_another_companys_logins_cannot_be_seen_or_touched(company, new_client, domain):
    admin, _, company_id = company
    target_id = add_user(company_id, f"sam@{domain}", "reviewer")
    other = new_client()
    sign_up(other, domain, email=f"bea@{domain}")
    before = stored_users(domain)

    assert list(team(other)) == [f"bea@{domain}"]
    for response in (change_role(other, target_id, "admin"), remove(other, target_id),
                     reset_link(other, target_id)):
        assert response.status_code == 404
        assert response.json()["error"]

    assert stored_users(domain) == before
    assert links_of(target_id) == []


def test_vendor_logins_are_not_managed_from_the_team(company, domain):
    admin, _, company_id = company
    vendor_id = add_user(company_id, f"vic@{domain}", "vendor")
    for response in (change_role(admin, vendor_id, "admin"), remove(admin, vendor_id),
                     reset_link(admin, vendor_id)):
        assert response.status_code == 404
    assert links_of(vendor_id) == []


@pytest.mark.parametrize("path", ["/api/team", "/api/team/{id}/role", "/api/team/{id}/remove",
                                  "/api/team/{id}/reset-link", "/api/auth/set-password"])
def test_team_writes_without_the_app_header_are_refused(company, domain, path):
    admin, admin_id, _ = company
    del admin.headers["X-Requested-With"]
    response = admin.post(path.format(id=admin_id), json={})
    assert response.status_code == 403
    assert COOKIE in admin.cookies
    assert len(stored_users(domain)) == 1
    assert links_of(admin_id) == []
