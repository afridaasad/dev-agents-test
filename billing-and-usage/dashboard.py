"""The owner's figures for the current month, and what is overdue. Only that owner's data is counted."""
from fastapi import APIRouter, Depends

import auth
import billing
import db
import invoices
import usage

router = APIRouter(prefix="/api/dashboard")


def owners_plans(connection, owner_id):
    """All of the owner's plans by name, as {id: plan}. Deleted ones are marked as hidden."""
    rows = connection.execute(
        "SELECT id, name, hidden, monthly_price_cents, included_ai_calls, included_minutes,"
        " extra_call_price_cents, extra_minute_price_cents FROM plans"
        " WHERE owner_id = %s ORDER BY lower(name), id", (owner_id,)).fetchall()
    keys = ("name", "hidden", "price", "calls", "minutes", "call_price", "minute_price")
    return {row[0]: dict(zip(keys, row[1:])) for row in rows}


def current_customers(connection, owner_id, month):
    """Each customer by name, with the plan they are on in the month that starts on the given day."""
    return connection.execute(
        "SELECT c.id, c.name, cp.plan_id FROM customers c"
        " JOIN LATERAL (SELECT plan_id FROM customer_plans WHERE customer_id = c.id"
        "               AND starts_month <= %(month)s ORDER BY starts_month DESC LIMIT 1) cp ON true"
        " WHERE c.owner_id = %(owner)s ORDER BY lower(c.name), c.id",
        {"owner": owner_id, "month": month}).fetchall()


@router.get("")
def view_dashboard(owner=Depends(auth.current_owner)):
    month = billing.today().replace(day=1)
    with db.connect() as connection:
        plans = owners_plans(connection, owner["id"])
        customers = current_customers(connection, owner["id"], month)
        used = usage.totals_by_customer(connection, [row[0] for row in customers], month)
        overdue = invoices.overdue_total(connection, owner["id"])
    counts = dict.fromkeys(plans, 0)
    income = 0
    over_limit = []
    for customer_id, name, plan_id in customers:
        plan = plans[plan_id]
        calls = billing.month_line(used[customer_id]["calls"], plan["calls"], plan["call_price"])
        minutes = billing.month_line(used[customer_id]["minutes"], plan["minutes"], plan["minute_price"])
        counts[plan_id] += 1
        income += plan["price"] + calls["extra_cost_cents"] + minutes["extra_cost_cents"]
        if calls["extra"] or minutes["extra"]:
            over_limit.append({
                "customer_id": customer_id, "customer_name": name, "plan_name": plan["name"],
                "calls": {"used": calls["used"], "included": calls["included"]},
                "minutes": {"used": minutes["used"], "included": minutes["included"]}})
    return {
        "month": f"{month:%Y-%m}",
        "plans": [{"plan_id": plan_id, "plan_name": plan["name"], "customers": counts[plan_id]}
                  for plan_id, plan in plans.items() if not plan["hidden"]],
        "expected_income": billing.from_cents(income),
        "overdue_total": billing.from_cents(overdue),
        "over_limit": over_limit,
    }
