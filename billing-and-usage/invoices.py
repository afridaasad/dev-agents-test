"""Invoices: closing a finished month makes one for each customer. A made invoice is never changed,
apart from being marked paid or unpaid. Another owner's invoice answers as not found.
"""
import csv
import io
import re
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response

import auth
import billing
import customers
import db
import history
import inputs
import usage

router = APIRouter(prefix="/api/invoices")

OVERDUE_AFTER_DAYS = 30  # unpaid for longer than this, counted from the invoice date
NOT_FOUND = "That invoice was not found."
CSV_COLUMNS = ("Customer", "Month", "Invoice date", "Plan", "Total (USD)", "Status")
# A spreadsheet runs a cell that starts with one of these as a formula.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
# The order matches the names in summary().
SELECT = (
    "SELECT * FROM (SELECT i.id, i.customer_id, i.customer_name, i.month, i.invoice_date, i.plan_name,"
    " i.total_cents, CASE WHEN i.paid THEN 'paid' WHEN i.invoice_date < %(overdue_before)s THEN 'overdue'"
    " ELSE 'unpaid' END AS status"
    " FROM invoices i JOIN customers c ON c.id = i.customer_id WHERE c.owner_id = %(owner)s) found")


def read_month(value):
    """The 1st of a finished month."""
    try:
        if not (isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}", value)):
            raise ValueError
        month = date.fromisoformat(f"{value}-01")
    except ValueError:
        raise HTTPException(400, "Month: enter a month such as 2026-01.")
    if month >= billing.today().replace(day=1):
        raise HTTPException(400, "Only a finished month can be closed.")
    return month


def read_invoice_date(value, month):
    """Today unless another day is given, from the end of the month up to today."""
    today = billing.today()
    if value in (None, ""):
        return today
    day = inputs.parse_date(value, "Invoice date")
    if day > today:
        raise HTTPException(400, "The invoice date cannot be in the future.")
    if day < billing.next_month(month):
        raise HTTPException(400, "The invoice date cannot be before the month has ended.")
    return day


def customers_to_invoice(connection, owner_id, month):
    """Each customer of that month who has no invoice for it, with the plan they were on then.

    Their rows stay locked until the invoices are saved, so that a second close waits for this one
    and their usage cannot change in between.
    """
    locked = [row[0] for row in connection.execute(
        "SELECT id FROM customers WHERE owner_id = %s AND customer_since < %s ORDER BY id FOR NO KEY UPDATE",
        (owner_id, billing.next_month(month))).fetchall()]
    if not locked:
        raise HTTPException(409, f"There are no customers to invoice for {month:%Y-%m}.")
    rows = connection.execute(
        "SELECT c.id, c.name, p.name, p.monthly_price_cents, p.included_ai_calls, p.included_minutes,"
        " p.extra_call_price_cents, p.extra_minute_price_cents"
        " FROM customers c" + customers.PLAN_IN_MONTH +
        " JOIN plans p ON p.id = cp.plan_id"
        " WHERE c.id = ANY(%(customers)s)"
        " AND NOT EXISTS (SELECT 1 FROM invoices i WHERE i.customer_id = c.id AND i.month = %(month)s)"
        " ORDER BY lower(c.name), c.id",
        {"customers": locked, "month": month}).fetchall()
    if not rows:
        raise HTTPException(409, f"{month:%B %Y} already has invoices, so nothing new was made."
                                 " Choose another month to close, or find its invoices in the list below.")
    return rows


def draft(row, used):
    """The invoice for one row of customers_to_invoice(), with amounts in cents."""
    customer_id, name, plan_name, price, included_calls, included_minutes, call_price, minute_price = row
    lines = billing.invoice_lines(plan_name, price,
                                  (used["calls"], included_calls, call_price),
                                  (used["minutes"], included_minutes, minute_price))
    return {"customer_id": customer_id, "customer_name": name, "plan_name": plan_name, "lines": lines,
            "total": sum(amount for *_, amount in lines)}


def save(connection, month, invoice_date, drafts):
    """Stores the invoices and their lines, and gives each draft its id."""
    cursor = connection.cursor()
    cursor.executemany(
        "INSERT INTO invoices (customer_id, month, invoice_date, customer_name, plan_name, total_cents)"
        " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        [(each["customer_id"], month, invoice_date, each["customer_name"], each["plan_name"], each["total"])
         for each in drafts],
        returning=True)
    for each in drafts:  # one result for each invoice, in the same order
        each["id"] = cursor.fetchone()[0]
        cursor.nextset()
    cursor.executemany(
        "INSERT INTO invoice_lines (invoice_id, position, description, quantity, unit_price_cents,"
        " amount_cents) VALUES (%s, %s, %s, %s, %s, %s)",
        [(each["id"], position, *line) for each in drafts for position, line in enumerate(each["lines"])])


def show_line(description, quantity, unit_price, amount):
    return {"description": description, "quantity": quantity,
            "unit_price": billing.from_cents(unit_price), "amount": billing.from_cents(amount)}


def show(invoice, month, invoice_date):
    return {
        "id": invoice["id"], "customer_id": invoice["customer_id"],
        "customer_name": invoice["customer_name"], "month": f"{month:%Y-%m}",
        "invoice_date": invoice_date.isoformat(), "plan_name": invoice["plan_name"],
        "lines": [show_line(*line) for line in invoice["lines"]],
        "total": billing.from_cents(invoice["total"]),
    }


def lines_of(connection, invoice_id):
    """A saved invoice's lines. The caller has checked that the invoice may be seen."""
    rows = connection.execute(
        "SELECT description, quantity, unit_price_cents, amount_cents FROM invoice_lines"
        " WHERE invoice_id = %s ORDER BY position", (invoice_id,)).fetchall()
    return [show_line(description, int(quantity), int(unit_price), int(amount))
            for description, quantity, unit_price, amount in rows]


def with_lines(connection, owner_id, invoice_id, customer_id=None):
    """One invoice as its own page shows it, found the way find() does."""
    invoice = find(connection, owner_id, invoice_id, customer_id)
    return {**invoice, "lines": lines_of(connection, invoice["id"])}


def summary(row):
    """One invoice as the list shows it."""
    invoice = dict(zip(("id", "customer_id", "customer_name", "month", "invoice_date", "plan_name",
                        "total", "status"), row))
    invoice["month"] = f"{invoice['month']:%Y-%m}"
    invoice["invoice_date"] = invoice["invoice_date"].isoformat()
    invoice["total"] = billing.from_cents(int(invoice["total"]))
    return invoice


def query_values(owner_id, **more):
    """What SELECT needs, with anything further the caller adds to it."""
    overdue_before = billing.today() - timedelta(days=OVERDUE_AFTER_DAYS)
    return {"owner": owner_id, "overdue_before": overdue_before, **more}


def matching(owner_id, search, month, status, customer_id=None):
    """The owner's invoices that fit the filters, newest month first. "unpaid" includes overdue ones.

    With a customer id, only that customer's.
    """
    search, month, status = (text.replace("\x00", "").strip() for text in (search, month, status))
    with db.connect() as connection:
        rows = connection.execute(
            SELECT +
            " WHERE (%(customer)s::bigint IS NULL OR customer_id = %(customer)s)"
            " AND (%(month)s = '' OR to_char(month, 'YYYY-MM') = %(month)s)"
            " AND (%(status)s = '' OR status = %(status)s"
            "      OR (%(status)s = 'unpaid' AND status = 'overdue'))"
            " AND (%(search)s = ''"
            "      OR strpos(lower(customer_name), lower(%(search)s)) > 0"
            "      OR strpos(lower(plan_name), lower(%(search)s)) > 0)"
            " ORDER BY month DESC, lower(customer_name), id",
            query_values(owner_id, search=search, month=month, status=status,
                         customer=customer_id)).fetchall()
    return [summary(row) for row in rows]


def find(connection, owner_id, invoice_id, customer_id=None):
    """One of the owner's invoices. With a customer id, only if it is that customer's."""
    row = connection.execute(
        SELECT + " WHERE id = %(id)s AND (%(customer)s::bigint IS NULL OR customer_id = %(customer)s)",
        query_values(owner_id, id=invoice_id, customer=customer_id)).fetchone()
    if not row:
        raise HTTPException(404, NOT_FOUND)
    return summary(row)


def overdue_total(connection, owner_id):
    """What the owner's overdue invoices add up to, in cents."""
    rows = connection.execute(SELECT + " WHERE status = 'overdue'", query_values(owner_id)).fetchall()
    return sum(int(summary_row[6]) for summary_row in rows)


def as_text(value):
    """A cell that a spreadsheet shows as written."""
    return "'" + value if value.startswith(FORMULA_STARTS) else value


@router.get("")
def list_invoices(search: str = "", month: str = "", status: str = "", owner=Depends(auth.current_owner)):
    return {"invoices": matching(owner["id"], search, month, status)}


@router.get("/export.csv")
def export_invoices(search: str = "", month: str = "", status: str = "",
                    owner=Depends(auth.current_owner)):
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(CSV_COLUMNS)
    for each in matching(owner["id"], search, month, status):
        writer.writerow([as_text(value) for value in (
            each["customer_name"], each["month"], each["invoice_date"], each["plan_name"], each["total"],
            each["status"].capitalize())])
    # The mark at the start makes Excel read accented letters correctly.
    return Response(text.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="invoices.csv"'})


# Below export.csv, which would otherwise be read as an id.
@router.get("/{invoice_id}")
def view_invoice(invoice_id: str, owner=Depends(auth.current_owner)):
    number = inputs.read_id(invoice_id, NOT_FOUND)
    with db.connect() as connection:
        return with_lines(connection, owner["id"], number)


@router.post("/{invoice_id}/paid")
def mark_paid(invoice_id: str, body=Depends(auth.json_body), owner=Depends(auth.current_owner)):
    number = inputs.read_id(invoice_id, NOT_FOUND)
    paid = body.get("paid") if isinstance(body, dict) else None
    if not isinstance(paid, bool):
        raise HTTPException(400, "Choose whether the invoice is paid or unpaid.")
    with db.connect() as connection:
        # Locked so that two requests cannot both record the same change.
        connection.execute(
            "SELECT 1 FROM invoices i JOIN customers c ON c.id = i.customer_id"
            " WHERE i.id = %s AND c.owner_id = %s FOR NO KEY UPDATE OF i",
            (number, owner["id"]))
        invoice = find(connection, owner["id"], number)
        if (invoice["status"] == "paid") != paid:
            connection.execute("UPDATE invoices SET paid = %s WHERE id = %s", (paid, invoice["id"]))
            history.record(connection, owner["id"], owner, "changed",
                           f"Invoice for {invoice['customer_name']}, {invoice['month']}: "
                           f"marked {'paid' if paid else 'unpaid'}")
            invoice = find(connection, owner["id"], invoice["id"])
    return invoice


@router.post("/close", status_code=201)
def close_month(body=Depends(auth.json_body), owner=Depends(auth.current_owner)):
    body = body if isinstance(body, dict) else {}
    month = read_month(body.get("month"))
    invoice_date = read_invoice_date(body.get("invoice_date"), month)
    with db.connect() as connection:
        rows = customers_to_invoice(connection, owner["id"], month)
        used = usage.totals_by_customer(connection, [row[0] for row in rows], month)
        drafts = [draft(row, used[row[0]]) for row in rows]
        save(connection, month, invoice_date, drafts)
        history.record_many(connection, owner["id"], owner, "added",
                            [f"Invoice for {each['customer_name']}, {month:%Y-%m}" for each in drafts])
    return {"invoices": [show(each, month, invoice_date) for each in drafts]}
