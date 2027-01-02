from datetime import date

import pytest
from fastapi import HTTPException

import inputs


def test_parse_date_reads_a_full_date():
    assert inputs.parse_date("2024-02-29", "Date") == date(2024, 2, 29)


@pytest.mark.parametrize("value", [None, "", 20260131, "20260131", "2026-1-31", "2026-02-30",
                                   "2026-01-31 ", "2026-W05-6"])
def test_parse_date_refuses_anything_else_and_names_the_field(value):
    with pytest.raises(HTTPException) as refused:
        inputs.parse_date(value, "Invoice date")
    assert refused.value.status_code == 400
    assert refused.value.detail == "Invoice date: enter a date such as 2026-01-31."


@pytest.mark.parametrize("value, number", [("7", 7), (7, 7), ("9" * 18, int("9" * 18))])
def test_read_id_reads_a_whole_number(value, number):
    assert inputs.read_id(value, "Not there.") == number


@pytest.mark.parametrize("value", ["", "abc", "-1", "1.5", " 1", "1" * 19, "١", None, True, 1.5])
def test_read_id_answers_anything_else_as_not_found(value):
    with pytest.raises(HTTPException) as refused:
        inputs.read_id(value, "Not there.")
    assert (refused.value.status_code, refused.value.detail) == (404, "Not there.")
