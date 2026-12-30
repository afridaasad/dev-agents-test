"""The vendor's side: setting a password from an invite link, and the vendor's own profile."""
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

import auth
import db
import vendors

router = APIRouter(prefix="/api/invite")
profile_router = APIRouter(prefix="/api/portal")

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


# What the vendor fills in, with the name each part has in the history.
FILLED_IN = {"address": "address", "tax_id": "tax ID", "trades": "trades"}


class Profile(BaseModel):
    address: str = ""
    tax_id: str = ""
    trades: list[str] = []


def _own_record(conn, user, lock=False):
    """The signed-in vendor's record, found from their login and never from the request."""
    vendor = conn.execute(
        "SELECT v.company_name, v.contact_name, v.email, v.phone, v.trade, v.address, v.tax_id, v.trades,"
        " c.name AS company FROM vendors v JOIN companies c ON c.id = v.company_id"
        " WHERE v.id = %s AND v.company_id = %s AND v.removed_at IS NULL" + (" FOR UPDATE OF v" if lock else ""),
        (user["vendor_id"], user["company_id"])).fetchone()
    if not vendor:
        raise auth.Refused(404, "Your company's details were not found. Ask the company that invited you.")
    return vendor


def _checked_profile(details):
    """The tidied values, or a refusal that marks every bad field. Any part may be left empty."""
    address = details.address.replace("\r\n", "\n").strip()
    tax_id = details.tax_id.strip()
    auth.refuse_bad_fields({
        "address": None if len(address) <= 500 and address.replace("\n", "").isprintable()
        else "Enter the address as plain text, up to 500 characters.",
        "tax_id": None if len(tax_id) <= 50 and tax_id.isprintable()
        else "Enter the tax ID on one line, up to 50 characters.",
        "trades": None if set(details.trades) <= set(vendors.TRADES) else "Choose trades from the list.",
    })
    return {"address": address, "tax_id": tax_id,
            "trades": [trade for trade in vendors.TRADES if trade in details.trades]}


@profile_router.get("/profile")
def view_profile(user=Depends(auth.require("vendor"))):
    with db.connect() as conn:
        return {"profile": _own_record(conn, user)}


@profile_router.post("/profile")
def save_profile(details: Profile, user=Depends(auth.require("vendor"))):
    profile = _checked_profile(details)
    with db.connect() as conn:
        old = _own_record(conn, user, lock=True)
        changed = [label for field, label in FILLED_IN.items() if profile[field] != old[field]]
        if changed:
            conn.execute("UPDATE vendors SET address = %(address)s, tax_id = %(tax_id)s, trades = %(trades)s"
                         " WHERE id = %(id)s", {**profile, "id": user["vendor_id"]})
            vendors.record(conn, user, user["vendor_id"], "Changed: " + ", ".join(changed))
    return {"profile": {**old, **profile}}
