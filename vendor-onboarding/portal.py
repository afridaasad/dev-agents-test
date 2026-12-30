"""The vendor's side. So far: opening an invite link and setting a password with it."""
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

import auth
import db
import vendors

router = APIRouter(prefix="/api/invite")

# An invite that can still be used. Making a new link deletes the earlier one, so that one is not found.
USABLE = ("l.token_hash = %s AND l.kind = 'invite' AND l.used_at IS NULL AND l.expires_at > now()"
          " AND v.id = l.vendor_id AND v.removed_at IS NULL")


class Invite(BaseModel):
    token: str = ""


class AcceptInvite(Invite):
    password: str = ""


def _invited(conn, token, lock=False):
    """The vendor a usable link is for. With lock, the vendor is held until the change is saved."""
    vendor = conn.execute(
        "SELECT v.id, v.company_id, v.company_name, v.contact_name, v.email, c.name AS company"
        " FROM password_links l, vendors v JOIN companies c ON c.id = v.company_id"
        " WHERE " + USABLE + (" FOR UPDATE OF v" if lock else ""), (auth.hash_token(token),)).fetchone()
    if not vendor:
        raise _dead_link()
    return vendor


def _dead_link():
    return auth.Refused(400, "This invite link does not work any more. If you already set a password, sign in."
                             " If not, ask the company's admin for a new link.")


@router.post("/check")
def check_invite(details: Invite):
    """Who the link is for. Does not use it up."""
    with db.connect() as conn:
        vendor = _invited(conn, details.token)
    return {field: vendor[field] for field in ("company", "company_name", "contact_name", "email")}


@router.post("/accept")
def accept_invite(details: AcceptInvite, request: Request, response: Response):
    """Uses up the link and gives the vendor a login."""
    auth.refuse_bad_fields({"password": auth.password_error(details.password)})
    password_hash = auth.hash_password(details.password)  # slow, so done before taking a connection
    with db.connect() as conn:
        # The vendor is locked first, so an edit, a removal or a new link cannot cross with this.
        vendor = _invited(conn, details.token, lock=True)
        # Checked again while marking it used, so it cannot be used twice at once.
        used = conn.execute("UPDATE password_links l SET used_at = now() FROM vendors v WHERE " + USABLE
                            + " RETURNING l.vendor_id", (auth.hash_token(details.token),)).fetchone()
        if not used:
            raise _dead_link()
        user_id = conn.execute(
            "INSERT INTO users (company_id, vendor_id, name, email, role, password_hash)"
            " VALUES (%s, %s, %s, %s, 'vendor', %s) RETURNING id",
            (vendor["company_id"], vendor["id"], vendor["contact_name"], vendor["email"],
             password_hash)).fetchone()["id"]
        vendors.record(conn, {"id": user_id, "company_id": vendor["company_id"], "name": vendor["contact_name"]},
                       vendor["id"], "Set a password from the invite link")
        # Signs this browser out, whoever was using it.
        conn.execute("DELETE FROM sessions WHERE token_hash = %s",
                     (auth.hash_token(request.cookies.get(auth.COOKIE, "")),))
    response.delete_cookie(auth.COOKIE, path="/")
    return {}
