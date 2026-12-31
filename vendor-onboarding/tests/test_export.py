"""Export of the vendor list to CSV.

GET api/vendors/export.csv?search=&status=&trade=&expiring=soon&sort=&order=
answers a CSV file with a header row and every vendor the list would show for the same choices, on all pages.
Needs DATABASE_URL and DB_SCHEMA. Deletes only the companies it creates.
"""
import csv
import io

import pytest

import db
from test_auth import (add_user, client, domain, new_client,  # noqa: F401 (fixtures)
                       sign_up)
from test_pages import Page
from test_status import day
from test_team import company, signed_in  # noqa: F401 (fixture)
from test_vendor_list import PAGE, certificate, insert, many, names, sortable, with_status

COLUMNS = ["Company name", "Contact name", "Email", "Phone", "Main trade", "Trades", "Address", "Status",
           "Insurance expiry date"]


def export(client, **query):
    response = client.get("/api/vendors/export.csv", params=query)
    assert response.status_code == 200, response.text
    return response


def rows(client, **query):
    """The file as a spreadsheet reads it: a list of rows, the first being the headings."""
    text = export(client, **query).content.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline="")))


def exported(client, **query):
    """The company names in the file, in order."""
    return [row[0] for row in rows(client, **query)[1:]]


def change(vendor_id, **values):
    """Puts text into a vendor as it is, without the trimming and checks of the screens."""
    with db.connect() as conn:
        for column, value in values.items():  # the column names come from the tests only
            conn.execute(f"UPDATE vendors SET {column} = %s WHERE id = %s", (value, vendor_id))


# The file

def test_the_answer_is_a_csv_file_to_download(company):
    response = export(company[0])

    assert response.headers["content-type"].startswith("text/csv")
    assert "charset=utf-8" in response.headers["content-type"].lower()
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment") and ".csv" in disposition
    assert response.content.startswith(b"\xef\xbb\xbf")  # so that Excel reads accented letters correctly


def test_the_file_has_headings_and_one_row_for_each_vendor(company):
    admin, _, company_id = company
    vendor_id = with_status(company_id, "Pipes Ltd", "Approved")
    change(vendor_id, email="vic@pipes.test", trades=["Plumbing", "Steel"], tax_id="PRIVATE-TAX-99")

    assert rows(admin) == [
        COLUMNS,
        ["Pipes Ltd", "Vic Vendor", "vic@pipes.test", "555", "Plumbing", "Plumbing, Steel", "1 Main St",
         "Approved", day(365)],
    ]
    assert b"PRIVATE-TAX-99" not in export(admin).content


def test_what_is_not_filled_in_is_left_blank(company):
    admin, _, company_id = company
    insert(company_id, "New Ltd")

    [row] = rows(admin)[1:]

    assert row[5:] == ["", "", "Invited", ""]


def test_with_no_vendors_the_file_has_only_the_headings(company):
    assert rows(company[0]) == [COLUMNS]


def test_commas_quotes_line_breaks_and_accents_stay_in_their_own_cell(company):
    admin, _, company_id = company
    vendor_id = insert(company_id, 'Zoë, "Best" Pipes')
    change(vendor_id, address="1 Main St\nSpringfield, IL")

    [row] = rows(admin)[1:]

    assert (row[0], row[6]) == ('Zoë, "Best" Pipes', "1 Main St\nSpringfield, IL")
    assert len(row) == len(COLUMNS)


# All filtered rows, not one page

@pytest.mark.parametrize("count", [PAGE, PAGE + 1, 2 * PAGE + 1])
def test_every_vendor_is_exported_not_just_one_page(company, count):
    admin, _, company_id = company
    many(company_id, count)

    expected = [f"Vendor {number:02}" for number in range(1, count + 1)]
    assert exported(admin) == expected
    assert exported(admin, page=2) == expected  # the page on screen makes no difference


@pytest.mark.parametrize("query", [
    {"search": "  aLpHa "}, {"status": "Expired"}, {"status": "Approved"}, {"trade": "Steel"},
    {"expiring": "soon"}, {"sort": "status", "order": "desc"}, {"sort": "expires_on"},
    {"search": "a", "trade": "Concrete", "sort": "contact_name"},
])
def test_the_file_holds_what_the_list_shows_for_the_same_choices(company, query):
    admin, _, company_id = company
    sortable(company_id)

    assert exported(admin, **query) == names(admin, **query)


def test_filters_apply_to_every_page_of_the_export(company):
    admin, _, company_id = company
    for number in range(PAGE + 1):
        insert(company_id, f"Roofer {number:02}", trade="Roofing")
    insert(company_id, "Plumber")

    assert exported(admin, trade="Roofing") == [f"Roofer {number:02}" for number in range(PAGE + 1)]


def test_the_status_and_expiry_date_are_worked_out_as_on_the_list(company):
    admin, _, company_id = company
    certificate(company_id, "Lapsed Ltd", -1)

    [row] = rows(admin)[1:]

    assert row[7:] == ["Expired", day(-1)]


def test_removed_vendors_are_not_exported(company):
    admin, _, company_id = company
    insert(company_id, "Gone Ltd", removed=True)

    assert exported(admin) == []


# Who may export, and whose vendors

@pytest.mark.parametrize("query", [
    {}, {"search": "Secret"}, {"status": "Invited"}, {"trade": "Roofing"}, {"expiring": "soon"},
])
def test_only_the_own_companys_vendors_are_exported(company, new_client, domain, query):
    admin, _, company_id = company
    other = new_client()
    other_id = sign_up(other, domain, email=f"bea@{domain}")["company"]["id"]
    insert(other_id, "Secret Roofing", trade="Roofing")
    insert(other_id, "Secret Cover", documents=[("insurance", 5, None)])

    assert rows(admin, **query) == [COLUMNS]
    assert exported(other, **query)


def test_a_reviewer_can_export(company, new_client, domain):
    insert(company[2], "Pipes Ltd")
    add_user(company[2], f"rae@{domain}", "reviewer")

    assert exported(signed_in(new_client, f"rae@{domain}")) == ["Pipes Ltd"]


@pytest.mark.parametrize("role, code", [("vendor", 403), (None, 401)])
def test_vendors_and_signed_out_people_cannot_export(company, new_client, domain, role, code):
    insert(company[2], "Pipes Ltd")
    if role:
        add_user(company[2], f"sam@{domain}", role)
        client = signed_in(new_client, f"sam@{domain}")
    else:
        client = new_client()

    response = client.get("/api/vendors/export.csv")

    assert response.status_code == code
    assert "Pipes Ltd" not in response.text


@pytest.mark.parametrize("query", [
    {"status": "Done"}, {"trade": "Dragon taming"}, {"expiring": "later"}, {"sort": "tax_id"},
    {"order": "sideways"}, {"search": "x" * 201}, {"search": "a\x00"},
])
def test_a_choice_that_does_not_exist_is_refused_plainly(company, query):
    response = company[0].get("/api/vendors/export.csv", params=query)

    assert response.status_code == 400
    assert response.json()["error"]


# Text that a spreadsheet would run as a formula

@pytest.mark.parametrize("text", [
    '=HYPERLINK("http://bad.test","Open")', "+1+1", "-2+3", "@SUM(A1:A2)", "\t=1+1", "\r=1+1", "\n=1+1",
])
def test_text_that_looks_like_a_formula_is_neutralized_in_every_typed_column(company, text):
    admin, _, company_id = company
    vendor_id = insert(company_id, "Pipes Ltd")
    change(vendor_id, company_name=text, contact_name=text, email=text, phone=text, address=text)

    [row] = rows(admin)[1:]

    assert [row[index] for index in (0, 1, 2, 3, 6)] == ["'" + text] * 5


@pytest.mark.parametrize("text", ["A=B Pipes", "Smith + Sons", "Jones-Lee", "bob@pipes.test", "O'Neil", "100% Paint"])
def test_ordinary_text_is_left_as_it_is(company, text):
    admin, _, company_id = company
    insert(company_id, text)

    assert exported(admin) == [text]


# The screen

def test_the_vendors_page_has_an_export_button_and_a_place_for_its_error(client):
    page = Page(client.get("/").text)
    by_id = {attrs["id"]: (tag, attrs) for tag, attrs, _ in page.tags if "id" in attrs}

    tag, attrs = by_id["vendor-export"]
    assert (tag, attrs.get("type")) == ("button", "button")  # pressing it must not send the filter form
    assert by_id["vendor-export-error"][1].get("role") == "alert"


def test_the_script_downloads_the_export(client):
    script = client.get("/static/js/vendors.js").text

    assert "vendors/export.csv" in script
    assert "vendor-export" in script
