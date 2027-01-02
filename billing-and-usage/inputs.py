"""Checks on typed input that more than one page needs."""
import re
from datetime import date

from fastapi import HTTPException


def parse_date(value, label):
    """A date written as YYYY-MM-DD. The label names the field in the refusal."""
    try:
        if not (isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)):
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, f"{label}: enter a date such as 2026-01-31.")


def read_id(value, not_found_message):
    """A record id as a number the database can hold. Anything else is a record that is not there."""
    text = str(value)
    if not re.fullmatch(r"[0-9]{1,18}", text):
        raise HTTPException(404, not_found_message)
    return int(text)
