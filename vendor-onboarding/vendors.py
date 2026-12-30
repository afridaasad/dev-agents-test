"""Vendors of a company, and the record of every change to them."""
import secrets

import psycopg
from fastapi import APIRouter, Depends
from pydantic import BaseModel

import auth
import db
import status
import versions

# The same list is offered on the pages (static/index.html).
TRADES = ("Carpentry", "Concrete", "Drywall", "Electrical", "Excavation", "Flooring", "HVAC", "Landscaping",
          "Masonry", "Painting", "Plumbing", "Roofing", "Steel", "Other")

INVITE_DAYS = 7

router = APIRouter(prefix="/api/vendors")


class NewVendor(BaseModel):
    company_name: str = ""
    contact_name: str = ""
    email: str = ""
    phone: str = ""
    trade: str = ""


def record(conn, user, vendor_id, what):
    """Writes who did what to a vendor. Use the connection of the change, so both are saved or neither."""
    conn.execute("INSERT INTO history (company_id, vendor_id, user_id, who, what) VALUES (%s, %s, %s, %s, %s)",
                 (user["company_id"], vendor_id, user["id"], user["name"], what))


def _checked(details):
    """The details without surrounding spaces, or a refusal that marks every bad field."""
    vendor = {field: value.strip() for field, value in details.model_dump().items()}
    auth.refuse_bad_fields({
        "company_name": auth.name_error(vendor["company_name"], "the company name"),
        "contact_name": auth.name_error(vendor["contact_name"], "the contact's name"),
        "email": auth.email_error(vendor["email"]),
        "phone": auth.name_error(vendor["phone"], "a phone number"),
        "trade": None if vendor["trade"] in TRADES else "Choose a trade from the list.",
    })
    return vendor


def _duplicate_email():
    message = "You already have a vendor with this email. Use a different email."
    return auth.Refused(409, message, fields={"email": message})


def _vendor(conn, company_id, vendor_id, lock=False):
    """A vendor of this company that is not removed. With lock, it is held until the change is saved."""
    vendor = conn.execute(
        "SELECT id, company_name, contact_name, email, phone, trade, address, tax_id, trades FROM vendors"
        " WHERE id = %s AND company_id = %s AND removed_at IS NULL" + (" FOR UPDATE" if lock else ""),
        (vendor_id, company_id)).fetchone()
    if not vendor:
        raise auth.Refused(404, "This vendor was not found. It may have been removed.")
    return vendor


def _has_password(conn, vendor_id):
    """Whether the vendor is past being invited: they sign in with their email from then on."""
    return conn.execute("SELECT 1 FROM users WHERE vendor_id = %s AND removed_at IS NULL"
                        " AND password_hash IS NOT NULL", (vendor_id,)).fetchone() is not None


@router.post("", status_code=201)
def add_vendor(details: NewVendor, user=Depends(auth.require("admin"))):
    vendor = _checked(details)
    try:
        with db.connect() as conn:
            vendor_id = conn.execute(
                "INSERT INTO vendors (company_id, company_name, contact_name, email, phone, trade)"
                " VALUES (%(owner)s, %(company_name)s, %(contact_name)s, %(email)s, %(phone)s, %(trade)s)"
                " RETURNING id", {**vendor, "owner": user["company_id"]}).fetchone()["id"]
            record(conn, user, vendor_id, "Added the vendor")
    except psycopg.errors.UniqueViolation:
        raise _duplicate_email() from None
    return {"vendor": {"id": vendor_id, **vendor}}


@router.get("/{vendor_id}")
def view_vendor(vendor_id: int, user=Depends(auth.require("admin", "reviewer"))):
    with db.connect() as conn:
        vendor = _vendor(conn, user["company_id"], vendor_id)
        email_editable = not _has_password(conn, vendor_id)
        worked_out = status.of(conn, vendor_id)
        documents = versions.of(conn, vendor_id)
        history = conn.execute("SELECT who, what, at FROM history WHERE vendor_id = %s ORDER BY id DESC",
                               (vendor_id,)).fetchall()
    return {"vendor": {**vendor, "email_editable": email_editable, "status": worked_out},
            "documents": documents, "history": history}


@router.post("/{vendor_id}")
def edit_vendor(vendor_id: int, details: NewVendor, user=Depends(auth.require("admin"))):
    vendor = _checked(details)
    try:
        with db.connect() as conn:
            old = _vendor(conn, user["company_id"], vendor_id, lock=True)
            changed = [field for field in vendor if vendor[field] != old[field]]
            if "email" in changed and _has_password(conn, vendor_id):
                message = "This vendor already signs in with this email, so it cannot be changed."
                raise auth.Refused(409, message, fields={"email": message})
            if changed:
                conn.execute(
                    "UPDATE vendors SET company_name = %(company_name)s, contact_name = %(contact_name)s,"
                    " email = %(email)s, phone = %(phone)s, trade = %(trade)s WHERE id = %(id)s",
                    {**vendor, "id": vendor_id})
                names = ", ".join(field.replace("_", " ") for field in changed)
                record(conn, user, vendor_id, "Changed: " + names)
    except psycopg.errors.UniqueViolation:
        raise _duplicate_email() from None
    return {"vendor": {"id": vendor_id, **vendor}}


@router.post("/{vendor_id}/invite-link")
def invite_link(vendor_id: int, user=Depends(auth.require("admin"))):
    """A one-time link for the vendor to set a password. It replaces any earlier one."""
    token = secrets.token_urlsafe(32)
    with db.connect() as conn:
        _vendor(conn, user["company_id"], vendor_id, lock=True)
        if _has_password(conn, vendor_id):
            raise auth.Refused(409, "This vendor has already set a password, so they do not need an invite link.")
        conn.execute("DELETE FROM password_links WHERE vendor_id = %s AND used_at IS NULL", (vendor_id,))
        conn.execute("INSERT INTO password_links (token_hash, kind, vendor_id, expires_at)"
                     " VALUES (%s, 'invite', %s, now() + make_interval(days => %s))",
                     (auth.hash_token(token), vendor_id, INVITE_DAYS))
        record(conn, user, vendor_id, "Created an invite link")
    return {"link": "#/invite/" + token}  # relative: the page adds its own address


@router.post("/{vendor_id}/remove")
def remove_vendor(vendor_id: int, user=Depends(auth.require("admin"))):
    """Keeps the records. The vendor's sign-in and unused links end, and the email is free again."""
    with db.connect() as conn:
        _vendor(conn, user["company_id"], vendor_id, lock=True)
        conn.execute("UPDATE vendors SET removed_at = now() WHERE id = %s", (vendor_id,))
        conn.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE vendor_id = %s)",
                     (vendor_id,))
        conn.execute("DELETE FROM password_links WHERE used_at IS NULL AND (vendor_id = %s"
                     " OR user_id IN (SELECT id FROM users WHERE vendor_id = %s))", (vendor_id, vendor_id))
        conn.execute("UPDATE users SET removed_at = now() WHERE vendor_id = %s AND removed_at IS NULL",
                     (vendor_id,))
        record(conn, user, vendor_id, "Removed the vendor")
    return {}
