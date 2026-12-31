"""Money is US dollars, held as whole cents so that it stays exact."""
import re

AMOUNT = re.compile(r"([0-9]{1,9})(?:\.([0-9]{1,2}))?")


def to_cents(value):
    """Turn a typed amount such as "49.5" into 4950. Anything inexact or negative is refused."""
    match = AMOUNT.fullmatch(str(value).strip())
    if not match:
        raise ValueError("Enter an amount such as 49 or 49.50.")
    dollars, cents = match.groups(default="")
    return int(dollars) * 100 + int(cents.ljust(2, "0"))


def from_cents(cents):
    return f"{cents // 100}.{cents % 100:02d}"
