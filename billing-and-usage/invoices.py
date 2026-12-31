"""Invoices: closing a finished month makes one for each customer. A made invoice is never changed."""
import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException

import auth
import billing
import db
import history
import usage

router = APIRouter(prefix="/api/invoices")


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
    try:
        if not (isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)):
            raise ValueError
        day = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, "Invoice date: enter a date such as 2026-01-31.")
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
        " FROM customers c"
        " JOIN LATERAL (SELECT plan_id FROM customer_plans WHERE customer_id = c.id"
        "               AND starts_month <= %(month)s ORDER BY starts_month DESC LIMIT 1) cp ON true"
        " JOIN plans p ON p.id = cp.plan_id"
        " WHERE c.id = ANY(%(customers)s)"
        " AND NOT EXISTS (SELECT 1 FROM invoices i WHERE i.customer_id = c.id AND i.month = %(month)s)"
        " ORDER BY lower(c.name), c.id",
        {"customers": locked, "month": month}).fetchall()
    if not rows:
        raise HTTPException(409, f"{month:%Y-%m} has already been invoiced.")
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


def show(invoice, month, invoice_date):
    return {
        "id": invoice["id"], "customer_id": invoice["customer_id"],
        "customer_name": invoice["customer_name"], "month": f"{month:%Y-%m}",
        "invoice_date": invoice_date.isoformat(), "plan_name": invoice["plan_name"],
        "lines": [{"description": description, "quantity": quantity,
                   "unit_price": billing.from_cents(unit_price), "amount": billing.from_cents(amount)}
                  for description, quantity, unit_price, amount in invoice["lines"]],
        "total": billing.from_cents(invoice["total"]),
    }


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
