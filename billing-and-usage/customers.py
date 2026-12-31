"""An owner's customer companies and the invite links for their admins.

Another owner's customer answers as not found. Invite tokens are stored only as hashes.
"""
import re
import secrets
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, Response

import auth
import billing
import db
import history
import usage

router = APIRouter(prefix="/api")

NAME_MAX = 100
INVITE_DAYS = 7
NOT_FOUND = "That customer was not found."
NO_PLAN = "That plan was not found. It may have been deleted."
EMAIL_TAKEN = "That email is already in use. Enter a different one."
BAD_LINK = "This invite link does not work. It may have been used, replaced or expired. Ask for a new link."
# The plan of a customer (c) in a month is the latest one that has started by then, as cp.plan_id.
PLAN_IN_MONTH = (
    " JOIN LATERAL (SELECT plan_id FROM customer_plans WHERE customer_id = c.id"
    "               AND starts_month <= %(month)s ORDER BY starts_month DESC LIMIT 1) cp ON true")
SELECT = (
    "SELECT c.id, c.name, c.email, p.id, p.name, c.customer_since,"
    " CASE WHEN c.user_id IS NOT NULL THEN 'active'"
    "      WHEN EXISTS (SELECT 1 FROM invites i WHERE i.customer_id = c.id AND i.expires_at > now())"
    "      THEN 'invited' ELSE 'invite_expired' END,"
    " nx.plan_id, np.name, nx.starts_month"
    " FROM customers c" + PLAN_IN_MONTH +
    " JOIN plans p ON p.id = cp.plan_id"
    # A waiting change: there is at most one, because a new change replaces it.
    " LEFT JOIN customer_plans nx ON nx.customer_id = c.id AND nx.starts_month > %(month)s"
    " LEFT JOIN plans np ON np.id = nx.plan_id"
    " WHERE c.owner_id = %(owner)s")


def read_since(value):
    today = billing.today()
    if value in (None, ""):
        return today
    try:
        if not (isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)):
            raise ValueError
        since = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, "Customer since: enter a date such as 2026-01-31.")
    if since > today:
        raise HTTPException(400, "Customer since cannot be in the future.")
    return since


def read_plan_id(plan_id):
    if plan_id in (None, ""):
        raise HTTPException(400, "Choose a plan.")
    if not re.fullmatch(r"[0-9]{1,18}", str(plan_id)):
        raise HTTPException(404, NO_PLAN)
    return int(plan_id)


def lock_plan(connection, owner_id, plan_id):
    """The plan's name. Locked so that it cannot be deleted while a customer is being put on it."""
    row = connection.execute(
        "SELECT name FROM plans WHERE id = %s AND owner_id = %s AND NOT hidden FOR SHARE",
        (plan_id, owner_id)).fetchone()
    if not row:
        raise HTTPException(404, NO_PLAN)
    return row[0]


def read_customer(body):
    """The name, email, plan id and start date as they will be stored."""
    body = body if isinstance(body, dict) else {}
    name, email, plan_id = body.get("name"), body.get("email"), body.get("plan_id")
    name = name.strip() if isinstance(name, str) else ""
    email = email.strip().lower() if isinstance(email, str) else ""
    if not (name and len(name) <= NAME_MAX and name.isprintable()):
        raise HTTPException(400, f"Enter a name of 1 to {NAME_MAX} characters on one line.")
    if not auth.valid_email(email):
        raise HTTPException(400, "Enter an email address such as name@company.com.")
    return name, email, read_plan_id(plan_id), read_since(body.get("customer_since"))


def read_id(customer_id):
    """The address as a number the database can hold."""
    if not re.fullmatch(r"[0-9]{1,18}", customer_id):
        raise HTTPException(404, NOT_FOUND)
    return int(customer_id)


def show(row):
    *values, next_id, next_name, starts_on = row
    customer = dict(zip(("id", "name", "email", "plan_id", "plan_name", "customer_since", "status"), values))
    customer["customer_since"] = customer["customer_since"].isoformat()
    if next_id is not None:
        customer["next_plan"] = {"plan_id": next_id, "plan_name": next_name, "starts_on": starts_on.isoformat()}
    return customer


def find(connection, owner_id, customer_id):
    row = connection.execute(
        SELECT + " AND c.id = %(id)s",
        {"owner": owner_id, "month": billing.today().replace(day=1), "id": customer_id}).fetchone()
    if not row:
        raise HTTPException(404, NOT_FOUND)
    return show(row)


def make_link(connection, customer_id):
    """A new link for this customer, replacing any earlier one. It is relative to the app's page."""
    token = secrets.token_urlsafe(32)
    connection.execute(
        "INSERT INTO invites (customer_id, token_hash, expires_at)"
        " VALUES (%s, %s, now() + make_interval(days => %s))"
        " ON CONFLICT (customer_id) DO UPDATE"
        " SET token_hash = EXCLUDED.token_hash, expires_at = EXCLUDED.expires_at",
        (customer_id, auth.token_hash(token), INVITE_DAYS))
    return f"#/invite/{token}"


@router.get("/customers")
def list_customers(search: str = "", plan: str = "", owner=Depends(auth.current_owner)):
    search, plan = (text.replace("\x00", "").strip() for text in (search, plan))
    with db.connect() as connection:
        rows = connection.execute(
            SELECT +
            " AND (%(plan)s = '' OR p.id::text = %(plan)s)"
            " AND (%(search)s = ''"
            "      OR strpos(lower(c.name), lower(%(search)s)) > 0"
            "      OR strpos(lower(c.email), lower(%(search)s)) > 0)"
            " ORDER BY lower(c.name), c.id",
            {"owner": owner["id"], "month": billing.today().replace(day=1),
             "search": search, "plan": plan}).fetchall()
    return {"customers": [show(row) for row in rows]}


@router.post("/customers", status_code=201)
def add_customer(body=Depends(auth.json_body), owner=Depends(auth.current_owner)):
    name, email, plan_id, since = read_customer(body)
    with db.connect() as connection:
        lock_plan(connection, owner["id"], plan_id)
        if connection.execute("SELECT 1 FROM users WHERE email = %s", (email,)).fetchone():
            raise HTTPException(409, EMAIL_TAKEN)
        row = connection.execute(
            "INSERT INTO customers (owner_id, name, email, customer_since) VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (email) DO NOTHING RETURNING id",
            (owner["id"], name, email, since)).fetchone()
        if not row:
            raise HTTPException(409, EMAIL_TAKEN)
        connection.execute(
            "INSERT INTO customer_plans (customer_id, plan_id, starts_month) VALUES (%s, %s, %s)",
            (row[0], plan_id, since.replace(day=1)))
        link = make_link(connection, row[0])
        history.record(connection, owner["id"], owner, "added", f"Customer {name}")
        customer = find(connection, owner["id"], row[0])
    return {**customer, "invite_link": link}


@router.get("/customers/{customer_id}")
def view_customer(customer_id: str, owner=Depends(auth.current_owner)):
    customer_id = read_id(customer_id)
    with db.connect() as connection:
        return find(connection, owner["id"], customer_id)


@router.post("/customers/{customer_id}/plan")
def change_plan(customer_id: str, body=Depends(auth.json_body), owner=Depends(auth.current_owner)):
    """The new plan starts on the 1st of next month and replaces any change already waiting.

    Choosing the current plan while a change is waiting drops that change.
    """
    customer_id = read_id(customer_id)
    plan_id = body.get("plan_id") if isinstance(body, dict) else None
    starts_on = billing.next_month(billing.today())
    with db.connect() as connection:
        # Locked so that two changes to one customer happen one after the other.
        connection.execute("SELECT 1 FROM customers WHERE id = %s AND owner_id = %s FOR NO KEY UPDATE",
                           (customer_id, owner["id"]))
        customer = find(connection, owner["id"], customer_id)
        plan_id = read_plan_id(plan_id)
        plan_name = lock_plan(connection, owner["id"], plan_id)
        waiting = customer.get("next_plan")
        if plan_id == (waiting or customer)["plan_id"]:
            when = f"due to move to it on {waiting['starts_on']}" if waiting else "on it"
            raise HTTPException(409, f"This customer is already {when}. Choose a different plan.")
        connection.execute("DELETE FROM customer_plans WHERE customer_id = %s AND starts_month >= %s",
                           (customer_id, starts_on))
        if plan_id == customer["plan_id"]:
            what = f"Customer {customer['name']} stays on plan {plan_name}, the waiting change was removed"
        else:
            connection.execute(
                "INSERT INTO customer_plans (customer_id, plan_id, starts_month) VALUES (%s, %s, %s)",
                (customer_id, plan_id, starts_on))
            what = f"Customer {customer['name']} moves to plan {plan_name} on {starts_on.isoformat()}"
        history.record(connection, owner["id"], owner, "changed", what)
        return find(connection, owner["id"], customer_id)


def month_summary(connection, customer):
    """What the customer has used of their plan in the current month, and what the extra costs so far."""
    month = billing.today().replace(day=1)
    included_calls, included_minutes, call_price, minute_price = connection.execute(
        "SELECT included_ai_calls, included_minutes, extra_call_price_cents, extra_minute_price_cents"
        " FROM plans WHERE id = %s", (customer["plan_id"],)).fetchone()
    used = usage.totals(connection, customer["id"], month)
    lines = {"calls": billing.month_line(used["calls"], included_calls, call_price),
             "minutes": billing.month_line(used["minutes"], included_minutes, minute_price)}
    total = sum(line["extra_cost_cents"] for line in lines.values())
    for line in lines.values():
        line["extra_cost"] = billing.from_cents(line.pop("extra_cost_cents"))
    return {"month": f"{month:%Y-%m}", "plan_name": customer["plan_name"], **lines,
            "extra_cost": billing.from_cents(total)}


@router.get("/customers/{customer_id}/summary")
def view_summary(customer_id: str, owner=Depends(auth.current_owner)):
    customer_id = read_id(customer_id)
    with db.connect() as connection:
        return month_summary(connection, find(connection, owner["id"], customer_id))


@router.post("/customers/{customer_id}/invite",dependencies=[Depends(auth.json_body)])
def new_invite(customer_id: str, owner=Depends(auth.current_owner)):
    customer_id = read_id(customer_id)
    with db.connect() as connection:
        customer = find(connection, owner["id"], customer_id)
        link = make_link(connection, customer_id)
        history.record(connection, owner["id"], owner, "changed",
                       f"New invite link for customer {customer['name']}")
    return {"invite_link": link}


@router.post("/invite")
def accept_invite(request: Request, response: Response, body=Depends(auth.json_body)):
    """Sets the admin's password from a link and signs them in. No sign-in is needed."""
    body = body if isinstance(body, dict) else {}
    token, password = body.get("token"), body.get("password")
    if not isinstance(token, str):
        raise HTTPException(404, BAD_LINK)
    password = password if isinstance(password, str) else ""
    auth.check_password(password)
    hashed = auth.hash_password(password)  # before connecting: it is slow on purpose
    with db.connect() as connection:
        # Deleting it here means only one request can use a link. A later refusal puts it back.
        invite = connection.execute(
            "DELETE FROM invites WHERE token_hash = %s AND expires_at > now() RETURNING customer_id",
            (auth.token_hash(token),)).fetchone()
        if not invite:
            raise HTTPException(404, BAD_LINK)
        owner_id, name, email, user_id = connection.execute(
            "SELECT owner_id, name, email, user_id FROM customers WHERE id = %s FOR NO KEY UPDATE",
            invite).fetchone()
        if user_id is None:
            row = connection.execute(
                "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'customer_admin')"
                " ON CONFLICT (email) DO NOTHING RETURNING id",
                (email, hashed)).fetchone()
            if not row:
                raise HTTPException(409, "That email already has an account. Ask for help from whoever"
                                         " sent you this link.")
            user_id = row[0]
            connection.execute("UPDATE customers SET user_id = %s WHERE id = %s", (user_id, invite[0]))
        else:
            connection.execute("UPDATE users SET password_hash = %s WHERE id = %s", (hashed, user_id))
            connection.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))
        history.record(connection, owner_id, {"id": user_id}, "changed", f"Password set for customer {name}")
        session = auth.start_session(connection, user_id)
    auth.set_cookie(request, response, session)
    return {"email": email, "role": "customer_admin"}
