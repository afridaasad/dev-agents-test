"""Team logins and their password links. Only an Admin, and only inside their own company."""
import secrets

import psycopg
from fastapi import APIRouter, Depends
from pydantic import BaseModel

import auth
import db

LINK_HOURS = 24
ROLES = ("admin", "reviewer")

router = APIRouter(prefix="/api/team")
admin_only = auth.require("admin")


class NewMember(BaseModel):
    name: str = ""
    email: str = ""
    role: str = ""


class NewRole(BaseModel):
    role: str = ""


def _public(member):
    return {"id": member["id"], "name": member["name"], "email": member["email"], "role": member["role"],
            "has_password": member["password_hash"] is not None}


def _role_error(role):
    return None if role in ROLES else "Choose Admin or Reviewer."


def _new_link(conn, member):
    """A one-time link to set a password. It replaces any earlier one that was not used."""
    token = secrets.token_urlsafe(32)
    kind = "reset" if member["password_hash"] else "set-password"
    conn.execute("DELETE FROM password_links WHERE user_id = %s AND used_at IS NULL", (member["id"],))
    conn.execute("INSERT INTO password_links (token_hash, kind, user_id, expires_at)"
                 " VALUES (%s, %s, %s, now() + make_interval(hours => %s))",
                 (auth.hash_token(token), kind, member["id"], LINK_HOURS))
    return "#/set-password/" + token  # relative: the page adds its own address


def _member(conn, company_id, user_id):
    """A team login of this company. Holds the company until saved, so two changes cannot cross."""
    conn.execute("SELECT id FROM companies WHERE id = %s FOR UPDATE", (company_id,))
    member = conn.execute(
        "SELECT id, company_id, name, email, role, password_hash FROM users"
        " WHERE id = %s AND company_id = %s AND role <> 'vendor' AND removed_at IS NULL",
        (user_id, company_id)).fetchone()
    if not member:
        raise auth.Refused(404, "This person is not on your team. Reload the page to see the current list.")
    return member


def _keep_an_admin(conn, member):
    """Refuses to take away the only Admin who can sign in."""
    if member["role"] != "admin" or not member["password_hash"]:
        return
    other = conn.execute(
        "SELECT 1 FROM users WHERE company_id = %s AND id <> %s AND role = 'admin'"
        " AND removed_at IS NULL AND password_hash IS NOT NULL LIMIT 1",
        (member["company_id"], member["id"])).fetchone()
    if not other:
        raise auth.Refused(409, "Your company needs at least one Admin who can sign in. Make someone else an Admin"
                                " and have them set a password first.")


@router.get("")
def list_team(user=Depends(admin_only)):
    with db.connect() as conn:
        members = conn.execute(
            "SELECT id, name, email, role, password_hash FROM users"
            " WHERE company_id = %s AND role <> 'vendor' AND removed_at IS NULL ORDER BY lower(name), id",
            (user["company_id"],)).fetchall()
    return {"users": [_public(member) for member in members]}


@router.post("", status_code=201)
def add_member(details: NewMember, user=Depends(admin_only)):
    name, email = details.name.strip(), details.email.strip()
    errors = {"name": auth.name_error(name, "their name"), "email": auth.email_error(email),
              "role": _role_error(details.role)}
    auth.refuse_bad_fields(errors)
    try:
        with db.connect() as conn:
            member = conn.execute(
                "INSERT INTO users (company_id, name, email, role) VALUES (%s, %s, %s, %s)"
                " RETURNING id, name, email, role, password_hash",
                (user["company_id"], name, email, details.role)).fetchone()
            link = _new_link(conn, member)
    except psycopg.errors.UniqueViolation:
        message = "Someone on your team already uses this email."
        raise auth.Refused(409, message, fields={"email": message}) from None
    return {"user": _public(member), "link": link}


@router.post("/{user_id}/role")
def change_role(user_id: int, details: NewRole, user=Depends(admin_only)):
    auth.refuse_bad_fields({"role": _role_error(details.role)})
    with db.connect() as conn:
        member = _member(conn, user["company_id"], user_id)
        if details.role != "admin":
            _keep_an_admin(conn, member)
        conn.execute("UPDATE users SET role = %s WHERE id = %s", (details.role, member["id"]))
    return {"user": _public({**member, "role": details.role})}


@router.post("/{user_id}/remove")
def remove_member(user_id: int, user=Depends(admin_only)):
    with db.connect() as conn:
        member = _member(conn, user["company_id"], user_id)
        _keep_an_admin(conn, member)
        conn.execute("UPDATE users SET removed_at = now() WHERE id = %s", (member["id"],))
        conn.execute("DELETE FROM sessions WHERE user_id = %s", (member["id"],))
        conn.execute("DELETE FROM password_links WHERE user_id = %s AND used_at IS NULL", (member["id"],))
    return {}


@router.post("/{user_id}/reset-link")
def reset_link(user_id: int, user=Depends(admin_only)):
    with db.connect() as conn:
        link = _new_link(conn, _member(conn, user["company_id"], user_id))
    return {"link": link}
