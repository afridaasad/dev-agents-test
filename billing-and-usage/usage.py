"""What each customer has used. A cancelled entry is kept but no longer counted.

Another owner's customer or entry answers as not found.
"""
import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException

import auth
import billing
import db
import history

router = APIRouter(prefix="/api/usage")

TYPES = ("calls", "minutes")
TEXT_MAX = 200  # of a note or a reason
NO_CUSTOMER = "That customer was not found."
NOT_FOUND = "That usage entry was not found."
# The order matches the names in show().
SELECT = (
    "SELECT u.id, c.id, c.name, u.used_on, u.kind, u.amount, u.note,"
    " CASE WHEN u.cancelled_at IS NULL THEN 'recorded' ELSE 'cancelled' END, u.cancel_reason"
    " FROM usage_entries u JOIN customers c ON c.id = u.customer_id"
    " WHERE c.owner_id = %(owner)s")


def read_date(value):
    try:
        if not (isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)):
            raise ValueError
        day = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, "Date: enter a date such as 2026-01-31.")
    if day > billing.today():
        raise HTTPException(400, "The date cannot be in the future.")
    return day


def read_usage(body):
    """The customer id, date, type, amount and note as they will be stored."""
    body = body if isinstance(body, dict) else {}
    customer_id, kind, note = body.get("customer_id"), body.get("type"), body.get("note", "")
    if customer_id in (None, ""):
        raise HTTPException(400, "Choose a customer.")
    if not re.fullmatch(r"[0-9]{1,18}", str(customer_id)):
        raise HTTPException(404, NO_CUSTOMER)
    day = read_date(body.get("date"))
    if kind not in TYPES:
        raise HTTPException(400, "Choose calls or minutes.")
    amount = str(body.get("amount")).strip()
    if not (re.fullmatch(r"[0-9]{1,9}", amount) and int(amount) > 0):
        raise HTTPException(400, "Amount: enter a whole number from 1 to 999999999.")
    note = note.strip() if isinstance(note, str) else None
    if note is None or len(note) > TEXT_MAX or not note.isprintable():
        raise HTTPException(400, f"Keep the note to {TEXT_MAX} characters on one line.")
    return int(customer_id), day, kind, int(amount), note


def read_reason(body):
    reason = body.get("reason") if isinstance(body, dict) else None
    reason = reason.strip() if isinstance(reason, str) else ""
    if not (reason and len(reason) <= TEXT_MAX and reason.isprintable()):
        raise HTTPException(400, f"Enter a reason of 1 to {TEXT_MAX} characters on one line.")
    return reason


def show(row):
    entry = dict(zip(("id", "customer_id", "customer_name", "date", "type", "amount", "note",
                      "status", "cancel_reason"), row))
    entry["date"] = entry["date"].isoformat()
    return entry


def find(connection, owner_id, entry_id, lock=""):
    row = connection.execute(SELECT + " AND u.id = %(id)s" + lock,
                             {"owner": owner_id, "id": entry_id}).fetchone()
    if not row:
        raise HTTPException(404, NOT_FOUND)
    return show(row)


def totals(connection, customer_id, month):
    """What counts for one customer in the month that starts on the given day."""
    return totals_by_customer(connection, [customer_id], month)[customer_id]


def totals_by_customer(connection, customer_ids, month):
    """The same for several customers at once, as {customer id: {type: total}}."""
    rows = connection.execute(
        "SELECT customer_id, kind, sum(amount) FROM usage_entries"
        " WHERE customer_id = ANY(%(customers)s) AND cancelled_at IS NULL"
        " AND used_on >= %(month)s AND used_on < %(month)s + interval '1 month'"
        " GROUP BY customer_id, kind",
        {"customers": customer_ids, "month": month}).fetchall()
    found = {customer_id: dict.fromkeys(TYPES, 0) for customer_id in customer_ids}
    for customer_id, kind, total in rows:
        found[customer_id][kind] = int(total)
    return found


def refuse_if_invoiced(connection, customer_id, day):
    """An invoice never changes, so neither does the usage it was made from.

    The caller has locked the customer's row, so the month cannot be closed in the meantime.
    """
    if connection.execute("SELECT 1 FROM invoices WHERE customer_id = %s AND month = %s",
                          (customer_id, day.replace(day=1))).fetchone():
        raise HTTPException(409, f"This customer's invoice for {day:%Y-%m} has already been made,"
                                 " so usage in that month cannot be added or cancelled.")


def describe(entry):
    return f"Usage for {entry['customer_name']}: {entry['amount']} {entry['type']} on {entry['date']}"


@router.get("")
def list_usage(search: str = "", customer: str = "", type: str = "", status: str = "",
               owner=Depends(auth.current_owner)):
    search, customer, kind, status = (text.replace("\x00", "").strip()
                                      for text in (search, customer, type, status))
    with db.connect() as connection:
        rows = connection.execute(
            SELECT +
            " AND (%(customer)s = '' OR c.id::text = %(customer)s)"
            " AND (%(kind)s = '' OR u.kind = %(kind)s)"
            " AND (%(status)s = ''"
            "      OR %(status)s = CASE WHEN u.cancelled_at IS NULL THEN 'recorded' ELSE 'cancelled' END)"
            " AND (%(search)s = ''"
            "      OR strpos(lower(c.name), lower(%(search)s)) > 0"
            "      OR strpos(lower(u.note), lower(%(search)s)) > 0"
            "      OR strpos(lower(u.cancel_reason), lower(%(search)s)) > 0)"
            " ORDER BY u.used_on DESC, u.id DESC",
            {"owner": owner["id"], "customer": customer, "kind": kind, "status": status,
             "search": search}).fetchall()
    return {"usage": [show(row) for row in rows]}


@router.post("", status_code=201)
def add_usage(body=Depends(auth.json_body), owner=Depends(auth.current_owner)):
    customer_id, day, kind, amount, note = read_usage(body)
    with db.connect() as connection:
        customer = connection.execute(
            "SELECT customer_since FROM customers WHERE id = %s AND owner_id = %s FOR SHARE",
            (customer_id, owner["id"])).fetchone()
        if not customer:
            raise HTTPException(404, NO_CUSTOMER)
        since = customer[0]
        if day < since.replace(day=1):
            raise HTTPException(400, "The date is before the month of this customer's"
                                     f" 'Customer since' date, {since.isoformat()}.")
        refuse_if_invoiced(connection, customer_id, day)
        entry_id = connection.execute(
            "INSERT INTO usage_entries (customer_id, used_on, kind, amount, note)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (customer_id, day, kind, amount, note)).fetchone()[0]
        entry = find(connection, owner["id"], entry_id)
        history.record(connection, owner["id"], owner, "added", describe(entry))
    return entry


@router.post("/{entry_id}/cancel")
def cancel_usage(entry_id: str, body=Depends(auth.json_body), owner=Depends(auth.current_owner)):
    if not re.fullmatch(r"[0-9]{1,18}", entry_id):
        raise HTTPException(404, NOT_FOUND)
    reason = read_reason(body)
    with db.connect() as connection:
        # The customer first, so that the month cannot be closed while this entry is being cancelled.
        connection.execute(
            "SELECT 1 FROM customers WHERE owner_id = %s"
            " AND id = (SELECT customer_id FROM usage_entries WHERE id = %s) FOR SHARE",
            (owner["id"], int(entry_id)))
        # Locked so that two requests cannot both cancel it.
        entry = find(connection, owner["id"], int(entry_id), " FOR UPDATE OF u")
        if entry["status"] == "cancelled":
            raise HTTPException(409, "That entry is already cancelled.")
        refuse_if_invoiced(connection, entry["customer_id"], date.fromisoformat(entry["date"]))
        connection.execute(
            "UPDATE usage_entries SET cancelled_at = now(), cancel_reason = %s WHERE id = %s",
            (reason, entry["id"]))
        history.record(connection, owner["id"], owner, "cancelled",
                       f"{describe(entry)}, reason: {reason}")
    return {**entry, "status": "cancelled", "cancel_reason": reason}
