"""An owner's monthly plans. Another owner's plan answers as not found."""
import re

from fastapi import APIRouter, Depends, HTTPException

import auth
import billing
import db
import history

router = APIRouter(prefix="/api/plans")

NAME_MAX = 100
MONEY = {
    "monthly_price": "Monthly price",
    "extra_call_price": "Price per extra call",
    "extra_minute_price": "Price per extra minute",
}
COUNTS = {"included_ai_calls": "Included AI calls", "included_minutes": "Included minutes"}
# The order of the columns in every query below.
FIELDS = ("name", "monthly_price", "included_ai_calls", "included_minutes",
          "extra_call_price", "extra_minute_price")
NOT_FOUND = "That plan was not found. It may have been deleted."


def read_plan(body):
    """The values to store, in FIELDS order. Money becomes whole cents."""
    body = body if isinstance(body, dict) else {}
    name = body.get("name")
    name = name.strip() if isinstance(name, str) else ""
    if not (name and len(name) <= NAME_MAX and name.isprintable()):
        raise HTTPException(400, f"Enter a name of 1 to {NAME_MAX} characters on one line.")
    values = {"name": name}
    for field, label in MONEY.items():
        try:
            values[field] = billing.to_cents(body.get(field))
        except ValueError as error:
            raise HTTPException(400, f"{label}: {error}")
    for field, label in COUNTS.items():
        text = str(body.get(field)).strip()
        if not re.fullmatch(r"[0-9]{1,9}", text):
            raise HTTPException(400, f"{label}: enter a whole number from 0 to 999999999.")
        values[field] = int(text)
    return tuple(values[field] for field in FIELDS)


def read_id(plan_id):
    """The address as a number the database can hold."""
    if not re.fullmatch(r"[0-9]{1,18}", plan_id):
        raise HTTPException(404, NOT_FOUND)
    return int(plan_id)


def show(plan_id, values):
    plan = {"id": plan_id, **dict(zip(FIELDS, values))}
    for field in MONEY:
        plan[field] = billing.from_cents(plan[field])
    return plan


@router.get("")
def list_plans(search: str = "", owner=Depends(auth.current_owner)):
    search = search.replace("\x00", "").strip()
    with db.connect() as connection:
        rows = connection.execute(
            "SELECT id, name, monthly_price_cents, included_ai_calls, included_minutes,"
            " extra_call_price_cents, extra_minute_price_cents FROM plans"
            " WHERE owner_id = %(owner)s AND NOT hidden"
            " AND (%(search)s = '' OR strpos(lower(name), lower(%(search)s)) > 0)"
            " ORDER BY lower(name), id",
            {"owner": owner["id"], "search": search}).fetchall()
    return {"plans": [show(row[0], row[1:]) for row in rows]}


@router.post("", status_code=201)
def add_plan(body=Depends(auth.json_body), owner=Depends(auth.current_owner)):
    values = read_plan(body)
    with db.connect() as connection:
        plan_id = connection.execute(
            "INSERT INTO plans (owner_id, name, monthly_price_cents, included_ai_calls, included_minutes,"
            " extra_call_price_cents, extra_minute_price_cents)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (owner["id"], *values)).fetchone()[0]
        history.record(connection, owner["id"], owner, "added", f"Plan {values[0]}")
    return show(plan_id, values)


@router.post("/{plan_id}")
def edit_plan(plan_id: str, body=Depends(auth.json_body), owner=Depends(auth.current_owner)):
    plan_id = read_id(plan_id)
    values = read_plan(body)
    with db.connect() as connection:
        old = connection.execute(
            "SELECT name FROM plans WHERE id = %s AND owner_id = %s AND NOT hidden FOR UPDATE",
            (plan_id, owner["id"])).fetchone()
        if not old:
            raise HTTPException(404, NOT_FOUND)
        connection.execute(
            "UPDATE plans SET name = %s, monthly_price_cents = %s, included_ai_calls = %s,"
            " included_minutes = %s, extra_call_price_cents = %s, extra_minute_price_cents = %s"
            " WHERE id = %s AND owner_id = %s",
            (*values, plan_id, owner["id"]))
        renamed = "" if old[0] == values[0] else f", renamed to {values[0]}"
        history.record(connection, owner["id"], owner, "changed", f"Plan {old[0]}{renamed}")
    return show(plan_id, values)


@router.post("/{plan_id}/delete", dependencies=[Depends(auth.json_body)])
def delete_plan(plan_id: str, owner=Depends(auth.current_owner)):
    plan_id = read_id(plan_id)
    with db.connect() as connection:
        row = connection.execute(
            "SELECT name FROM plans WHERE id = %s AND owner_id = %s AND NOT hidden FOR UPDATE",
            (plan_id, owner["id"])).fetchone()
        if not row:
            raise HTTPException(404, NOT_FOUND)
        # In use: a customer's latest plan that has started, or one they are due to move to.
        if connection.execute(
                "SELECT 1 FROM customer_plans cp WHERE plan_id = %(plan)s AND (starts_month > %(month)s"
                " OR starts_month = (SELECT max(starts_month) FROM customer_plans"
                "     WHERE customer_id = cp.customer_id AND starts_month <= %(month)s)) LIMIT 1",
                {"plan": plan_id, "month": billing.today().replace(day=1)}).fetchone():
            raise HTTPException(409, "This plan has customers on it or moving to it, so it cannot be deleted."
                                " Open each of them from the Customers page and choose a different plan."
                                " A change starts on the 1st of next month, so a plan they are on now can be"
                                " deleted from then.")
        if connection.execute("SELECT 1 FROM customer_plans WHERE plan_id = %s LIMIT 1", (plan_id,)).fetchone():
            connection.execute("UPDATE plans SET hidden = true WHERE id = %s AND owner_id = %s",
                               (plan_id, owner["id"]))
        else:
            connection.execute("DELETE FROM plans WHERE id = %s AND owner_id = %s", (plan_id, owner["id"]))
        history.record(connection, owner["id"], owner, "deleted", f"Plan {row[0]}")
    return {"deleted": True}
