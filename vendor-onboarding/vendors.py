"""Vendors of a company, and the record of every change to them."""
import csv
import io
import secrets
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel

import auth
import db
import status
import team
import versions

# The same list is offered on the pages (static/index.html).
TRADES = ("Carpentry", "Concrete", "Drywall", "Electrical", "Excavation", "Flooring", "HVAC", "Landscaping",
          "Masonry", "Painting", "Plumbing", "Roofing", "Steel", "Other")

INVITE_DAYS = 7
PAGE_SIZE = 25
EXPIRING_DAYS = 30
# From today to that many days ahead, in UTC. The list and the dashboard both go by this.
EXPIRING_SOON = ("expires_on BETWEEN (now() AT TIME ZONE 'UTC')::date"
                 " AND (now() AT TIME ZONE 'UTC')::date + %(days)s::int")

# What the list can be sorted by. Only these words ever reach the query.
SORTS = {"company_name": "lower(company_name)", "contact_name": "lower(contact_name)", "trade": "trade",
         "status": "status", "expires_on": "expires_on"}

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


def _choices(
        search: Annotated[str, Query(max_length=200)] = "",
        wanted: Annotated[Literal[("", *status.STATUSES)], Query(alias="status")] = "",
        trade: Literal[("", *TRADES)] = "",
        expiring: Literal["", "soon"] = "",
        sort: Literal[tuple(SORTS)] = "company_name",
        order: Literal["asc", "desc"] = "asc"):
    """The search, filters and sorting asked for. The list and the export take the same ones."""
    return {"search": search.strip(), "status": wanted, "trade": trade, "expiring": expiring, "sort": sort,
            "order": order}


def _query(company_id, choices):
    """For the company's vendors that fit the choices: what to read FROM, how to ORDER BY, and the values."""
    search, wanted, trade = choices["search"], choices["status"], choices["trade"]
    if "\x00" in search:  # the database cannot hold it
        raise auth.Refused(400, "That search has a character that cannot be used. Type it again.")
    where = ["company_id = %(owner)s", "removed_at IS NULL"]
    if search:  # strpos, so that % and _ are ordinary characters
        where.append("(strpos(lower(company_name), lower(%(search)s::text)) > 0"
                     " OR strpos(lower(contact_name), lower(%(search)s::text)) > 0)")
    if wanted:
        where.append("status = %(status)s")
    if trade:  # the one the company gave, or any the vendor chose
        where.append("(trade = %(trade)s OR %(trade)s = ANY(trades))")
    if choices["expiring"]:
        where.append(EXPIRING_SOON)
    matching = f" FROM ({status.VENDORS}) s WHERE " + " AND ".join(where)
    # The id settles ties, so that no vendor is repeated or skipped between pages.
    ordering = f" ORDER BY {SORTS[choices['sort']]} {choices['order'].upper()} NULLS LAST, lower(company_name), id"
    values = {"owner": company_id, "search": search, "status": wanted, "trade": trade, "days": EXPIRING_DAYS}
    return matching, ordering, values


@router.get("")
def list_vendors(
        choices=Depends(_choices),
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        user=Depends(auth.require("admin", "reviewer"))):
    matching, ordering, values = _query(user["company_id"], choices)
    values.update(size=PAGE_SIZE, skip=(page - 1) * PAGE_SIZE)
    with db.connect() as conn:
        total = conn.execute("SELECT count(*) AS total" + matching, values).fetchone()["total"]
        rows = conn.execute(
            "SELECT id, company_name, contact_name, email, phone, trade, trades, status, expires_on"
            + matching + ordering + " LIMIT %(size)s OFFSET %(skip)s", values).fetchall()
    return {"vendors": rows, "total": total, "page": page, "pages": max(1, -(-total // PAGE_SIZE))}


def _cell(value):
    """Text for a spreadsheet. What it would run as a formula gets an apostrophe in front, so it stays text."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r", "\n")) else text


# Has to stay above the routes for one vendor, or "export.csv" would be read as a vendor's id.
@router.get("/export.csv")
def export_vendors(choices=Depends(_choices), user=Depends(auth.require("admin", "reviewer"))):
    """Every vendor the list would show for the same choices, on all pages. The tax ID is left out."""
    matching, ordering, values = _query(user["company_id"], choices)
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT company_name, contact_name, email, phone, trade, trades, address, status, expires_on"
            + matching + ordering, values).fetchall()
    file = io.StringIO()
    writer = csv.writer(file)
    writer.writerow(["Company name", "Contact name", "Email", "Phone", "Main trade", "Trades", "Address", "Status",
                     "Insurance expiry date"])
    for row in rows:
        row["trades"] = ", ".join(row["trades"])
        writer.writerow([_cell(value) for value in row.values()])
    # The mark at the start tells Excel that the file is UTF-8.
    return Response(file.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="vendors.csv"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })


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


@router.post("/{vendor_id}/reset-link")
def reset_link(vendor_id: int, user=Depends(auth.require("admin"))):
    """A one-time link for a vendor who already has a password to set a new one. It replaces any earlier one."""
    with db.connect() as conn:
        _vendor(conn, user["company_id"], vendor_id, lock=True)
        login = conn.execute("SELECT id, password_hash FROM users WHERE vendor_id = %s AND removed_at IS NULL"
                             " AND password_hash IS NOT NULL", (vendor_id,)).fetchone()
        if not login:
            raise auth.Refused(409, "This vendor has not set a password yet. Create an invite link instead.")
        link = team.new_link(conn, login)
        record(conn, user, vendor_id, "Created a password reset link")
    return {"link": link}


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
