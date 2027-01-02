"""Money is US dollars, held as whole cents so that it stays exact."""
import re
from datetime import date, datetime, timezone

AMOUNT = re.compile(r"([0-9]{1,9})(?:\.([0-9]{1,2}))?")


def today():
    """Days and months follow UTC."""
    return datetime.now(timezone.utc).date()


def next_month(day):
    """The 1st of the month after the given day."""
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def to_cents(value):
    """Turn a typed amount such as "49.5" into 4950. Anything inexact or negative is refused."""
    match = AMOUNT.fullmatch(str(value).strip())
    if not match:
        raise ValueError("Enter an amount such as 49 or 49.50.")
    dollars, cents = match.groups(default="")
    return int(dollars) * 100 + int(cents.ljust(2, "0"))


def from_cents(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def warning(used, included):
    """'Near limit' from 80% and 'Limit reached' from 100%. With nothing included, any use reaches it."""
    if not used:
        return ""
    if used >= included:
        return "Limit reached"
    return "Near limit" if used * 100 >= included * 80 else ""


def month_line(used, included, price_cents):
    """One month of calls or of minutes against what the plan includes."""
    extra = max(used - included, 0)
    return {"used": used, "included": included, "remaining": max(included - used, 0), "extra": extra,
            "extra_cost_cents": extra * price_cents, "warning": warning(used, included)}


def invoice_lines(plan_name, price_cents, calls, minutes):
    """The plan price, then a line for each kind with extra use.

    calls and minutes are each (used, included, price in cents of one extra).
    """
    lines = [(f"Plan {plan_name}", 1, price_cents, price_cents)]
    for description, (used, included, extra_price) in (("Extra AI calls", calls), ("Extra minutes", minutes)):
        month = month_line(used, included, extra_price)
        if month["extra"]:
            lines.append((description, month["extra"], extra_price, month["extra_cost_cents"]))
    return lines
