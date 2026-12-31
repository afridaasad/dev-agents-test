"""Chunk 10, requirements 8 and 11: the owner marks an invoice paid or unpaid, unpaid invoices older than
30 days show as overdue, and the list can be searched, filtered and exported to CSV.

GET /api/invoices?search=&month=YYYY-MM&status=paid|unpaid|overdue answers {"invoices": [...]}, newest month
first, then by customer name. An invoice there is {"id", "customer_id", "customer_name", "month",
"invoice_date", "plan_name", "total", "status"}; status is "paid", "unpaid" or "overdue". The "unpaid" filter
also finds overdue invoices, because they are not paid either.
POST /api/invoices/{id}/paid {"paid": true or false} answers that invoice.
GET /api/invoices/export.csv takes the same filters as the list."""
import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from test_close_month import MAY, TODAY, acme, client, clock, closed, owner, starter, use  # noqa: F401
from test_customers import add as add_customer
from test_history import EMAIL, OTHER, Page, add_customer_admin, browser, entries, sign_up
from test_plans import add as add_plan

# Invoices closed on TODAY (2025-06-15) are 30 days old on the first of these and 31 on the second.
DAY_30 = date(2025, 7, 15)
DAY_31 = date(2025, 7, 16)
COLUMNS = ["Customer", "Month", "Invoice date", "Plan", "Total (USD)", "Status"]
NOT_PAID_BODIES = [{}, {"paid": "true"}, {"paid": "false"}, {"paid": 1}, {"paid": 0}, {"paid": None}, [True]]


@pytest.fixture
def invoice(owner, acme):
    [made] = closed(owner)
    return made


def listed(client, **filters):
    response = client.get("/api/invoices", params=filters)
    assert response.status_code == 200, response.text
    return response.json()["invoices"]


def found(client, **filters):
    return [(each["customer_name"], each["month"]) for each in listed(client, **filters)]


def mark(client, invoice_id, paid=True):
    return client.post(f"/api/invoices/{invoice_id}/paid", json={"paid": paid})


def marked(client, invoice_id, paid=True):
    response = mark(client, invoice_id, paid)
    assert response.status_code == 200, response.text
    return response.json()


def export(client, **filters):
    response = client.get("/api/invoices/export.csv", params=filters)
    assert response.status_code == 200, response.text
    return response


def csv_rows(client, **filters):
    text = export(client, **filters).content.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline="")))


# List

def test_a_made_invoice_is_listed_as_unpaid(owner, acme, invoice):
    assert listed(owner) == [{
        "id": invoice["id"], "customer_id": acme["id"], "customer_name": "Acme Builders", "month": MAY,
        "invoice_date": TODAY.isoformat(), "plan_name": "Starter", "total": "49.00", "status": "unpaid",
    }]


def test_an_owner_without_invoices_has_an_empty_list(owner):
    assert listed(owner) == []


# One invoice

def view(client, invoice_id):
    return client.get(f"/api/invoices/{invoice_id}")


def test_the_owner_can_view_an_invoice_with_its_lines(owner, acme):
    use(owner, acme, "calls", 1100)
    [made] = closed(owner)
    [row] = listed(owner)

    response = view(owner, made["id"])

    assert response.status_code == 200, response.text
    assert response.json() == {**row, "lines": made["lines"]}
    assert response.json()["total"] == "54.00"
    assert [line["amount"] for line in made["lines"]][:2] == ["49.00", "5.00"]


@pytest.mark.parametrize("invoice_id", ["999999999", "0", "abc", "-1", "9" * 30])
def test_viewing_an_unknown_invoice_is_not_found(owner, invoice, invoice_id):
    response = view(owner, invoice_id)
    assert response.status_code == 404, response.text
    assert "not found" in response.json()["detail"].lower()


def test_another_owner_cannot_view_the_invoice(owner, invoice):
    other = browser()
    sign_up(other, OTHER)

    response = view(other, invoice["id"])

    assert response.status_code == 404, response.text
    assert response.json() == view(other, 999999999).json()


@pytest.mark.parametrize("signed_in, status", [(True, 403), (False, 401)])
def test_only_an_owner_can_view_it_at_the_owners_address(owner, invoice, signed_in, status):
    visitor = browser()
    if signed_in:
        add_customer_admin(visitor)

    response = view(visitor, invoice["id"])

    assert response.status_code == status, response.text
    assert "Acme" not in response.text


def test_the_invoice_list_links_to_the_invoice_page(client):
    assert "`#/invoices/${invoice.id}`" in client.get("/static/invoices.js").text


# Paid and unpaid

def test_an_invoice_can_be_marked_paid_and_unpaid_again(owner, invoice):
    [before] = listed(owner)

    assert marked(owner, invoice["id"]) == {**before, "status": "paid"}
    assert listed(owner) == [{**before, "status": "paid"}]

    assert marked(owner, invoice["id"], False) == before
    assert listed(owner) == [before]


def test_marking_paid_changes_nothing_else_on_the_invoice(owner, acme):
    use(owner, acme, "calls", 1003)
    [made] = closed(owner)
    [before] = listed(owner)

    marked(owner, made["id"])

    [after] = listed(owner)
    assert after == {**before, "status": "paid"}
    assert after["total"] == "49.15"


def test_each_change_of_paid_state_is_recorded(owner, invoice):
    marked(owner, invoice["id"])
    marked(owner, invoice["id"], False)

    unpaid, paid = entries(owner, action="changed")[:2]

    assert (paid["who"], unpaid["who"]) == (EMAIL, EMAIL)
    for entry, state in ((paid, "paid"), (unpaid, "unpaid")):
        for words in ("Invoice", "Acme Builders", MAY, state):
            assert words in entry["what"], words
    assert "unpaid" not in paid["what"]


@pytest.mark.parametrize("paid", [True, False])
def test_marking_what_is_already_so_records_nothing(owner, invoice, paid):
    marked(owner, invoice["id"], paid)
    before = entries(owner)

    assert marked(owner, invoice["id"], paid)["status"] == ("paid" if paid else "unpaid")

    assert entries(owner) == before


def test_two_marks_at_the_same_moment_are_recorded_once(owner, invoice):
    with ThreadPoolExecutor(2) as pool:
        codes = [response.status_code for response in pool.map(lambda _: mark(owner, invoice["id"]), range(2))]
    assert codes == [200, 200]
    assert len(entries(owner, action="changed")) == 1


@pytest.mark.parametrize("body", NOT_PAID_BODIES)
def test_only_true_or_false_is_accepted(owner, invoice, body):
    response = owner.post(f"/api/invoices/{invoice['id']}/paid", json=body)
    assert response.status_code == 400, response.text
    assert "paid" in response.json()["detail"].lower()
    assert listed(owner)[0]["status"] == "unpaid"


def test_marking_must_be_sent_as_json(owner, invoice):
    response = owner.post(f"/api/invoices/{invoice['id']}/paid", content="paid=true",
                          headers={"content-type": "application/x-www-form-urlencoded"})
    assert response.status_code == 415
    assert listed(owner)[0]["status"] == "unpaid"


@pytest.mark.parametrize("invoice_id", ["999999999", "0", "abc", "-1", "9" * 30])
def test_an_unknown_invoice_is_not_found(owner, invoice, invoice_id):
    response = mark(owner, invoice_id)
    assert response.status_code == 404, response.text
    assert "not found" in response.json()["detail"].lower()


# Overdue: day 30 against day 31

@pytest.mark.parametrize("today, status", [(TODAY, "unpaid"), (DAY_30, "unpaid"), (DAY_31, "overdue"),
                                           (date(2026, 7, 1), "overdue")])
def test_unpaid_is_overdue_from_day_31(owner, clock, invoice, today, status):
    clock(today)
    assert listed(owner)[0]["status"] == status


@pytest.mark.parametrize("today, status", [(date(2025, 7, 1), "unpaid"), (date(2025, 7, 2), "overdue")])
def test_overdue_is_counted_from_the_invoice_date(owner, clock, acme, today, status):
    closed(owner, invoice_date="2025-06-01")
    clock(today)
    assert listed(owner)[0]["status"] == status


def test_a_paid_invoice_is_never_overdue(owner, clock, invoice):
    marked(owner, invoice["id"])
    clock(date(2027, 1, 1))

    assert listed(owner)[0]["status"] == "paid"
    assert listed(owner, status="overdue") == []
    assert listed(owner, status="unpaid") == []


def test_an_overdue_invoice_can_be_paid_and_is_overdue_again_if_unpaid(owner, clock, invoice):
    clock(DAY_31)
    assert marked(owner, invoice["id"])["status"] == "paid"
    assert marked(owner, invoice["id"], False)["status"] == "overdue"


# Search and filter

@pytest.fixture
def filled(owner, clock, starter, acme):
    """On 2025-07-16: Acme's May invoice is paid, Beta's May one overdue, both June ones unpaid."""
    bigger = add_plan(owner, name="Bigger", monthly_price="99.00")
    add_customer(owner, bigger, name="Beta Co", email="b@beta.example", customer_since="2025-04-01")
    paid, _ = closed(owner, MAY)
    marked(owner, paid["id"])
    clock(DAY_31)
    closed(owner, "2025-06")
    return owner


ACME_MAY, BETA_MAY = ("Acme Builders", MAY), ("Beta Co", MAY)
ACME_JUNE, BETA_JUNE = ("Acme Builders", "2025-06"), ("Beta Co", "2025-06")
FILTERS = [
    ({}, [ACME_JUNE, BETA_JUNE, ACME_MAY, BETA_MAY]),
    ({"search": "", "month": "", "status": ""}, [ACME_JUNE, BETA_JUNE, ACME_MAY, BETA_MAY]),
    ({"search": "  ACME "}, [ACME_JUNE, ACME_MAY]),
    ({"search": "bigger"}, [BETA_JUNE, BETA_MAY]),
    ({"search": "nothing like this"}, []),
    ({"search": "%"}, []),
    ({"search": "' OR '1'='1"}, []),
    ({"month": MAY}, [ACME_MAY, BETA_MAY]),
    ({"month": "not a month"}, []),
    ({"status": "paid"}, [ACME_MAY]),
    ({"status": "unpaid"}, [ACME_JUNE, BETA_JUNE, BETA_MAY]),
    ({"status": "overdue"}, [BETA_MAY]),
    ({"search": "beta", "month": "2025-06", "status": "unpaid"}, [BETA_JUNE]),
    ({"search": "acme", "status": "overdue"}, []),
]


@pytest.mark.parametrize("filters, expected", FILTERS)
def test_invoices_can_be_searched_and_filtered(filled, filters, expected):
    assert found(filled, **filters) == expected


# CSV

def test_the_export_is_a_csv_download_with_headings(owner, invoice):
    response = export(owner)

    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    assert ".csv" in response.headers["content-disposition"]
    assert csv_rows(owner) == [COLUMNS,
                               ["Acme Builders", MAY, TODAY.isoformat(), "Starter", "49.00", "Unpaid"]]


@pytest.mark.parametrize("filters, expected", FILTERS)
def test_the_csv_matches_the_filters(filled, filters, expected):
    header, *lines = csv_rows(filled, **filters)

    assert header == COLUMNS
    assert [(line[0], line[1]) for line in lines] == expected
    assert [line[5] for line in lines] == [each["status"].capitalize() for each in listed(filled, **filters)]


@pytest.mark.parametrize("name", ["=1+1", "+1", "-2+3", "@SUM(A1)", '=HYPERLINK("http://x.example","y")'])
def test_a_name_that_looks_like_a_formula_is_exported_as_text(owner, name):
    plan = add_plan(owner, name=name)
    add_customer(owner, plan, name=name, customer_since="2025-05-01")
    closed(owner)

    [_, line] = csv_rows(owner)

    assert (line[0], line[3]) == ("'" + name, "'" + name)
    assert listed(owner)[0]["customer_name"] == name


def test_commas_quotes_and_accents_stay_in_their_own_cell(owner, starter):
    name = 'Zoë, "The Builder"; Ltd'
    add_customer(owner, starter, name=name, customer_since="2025-05-01")
    closed(owner)

    [_, line] = csv_rows(owner)

    assert (line[0], len(line)) == (name, len(COLUMNS))


def test_an_export_with_nothing_to_show_has_only_the_headings(owner):
    assert csv_rows(owner) == [COLUMNS]


# Who may see and change

def test_another_owner_cannot_see_export_or_mark_the_invoice(owner, invoice):
    other = browser()
    sign_up(other, OTHER)

    assert listed(other) == []
    assert listed(other, search="Acme") == []
    assert listed(other, month=MAY, status="unpaid") == []
    assert csv_rows(other) == [COLUMNS]
    response = mark(other, invoice["id"])
    assert response.status_code == 404, response.text
    assert "Acme" not in response.text
    assert listed(owner)[0]["status"] == "unpaid"
    assert entries(other) == []


def test_invoices_need_a_sign_in(owner, invoice):
    visitor = browser()
    for response in (visitor.get("/api/invoices"), visitor.get("/api/invoices/export.csv"),
                     mark(visitor, invoice["id"])):
        assert response.status_code == 401
        assert "Acme" not in response.text
    assert listed(owner)[0]["status"] == "unpaid"


def test_a_customer_admin_cannot_mark_an_invoice_or_see_another_companys(owner, invoice):
    visitor = browser()
    add_customer_admin(visitor)

    assert mark(visitor, invoice["id"]).status_code == 403
    for response in (visitor.get("/api/invoices"), visitor.get("/api/invoices/export.csv")):
        assert "Acme" not in response.text
    assert listed(owner)[0]["status"] == "unpaid"


# Screen

def test_page_has_a_searchable_invoice_table_and_a_csv_export(client):
    page = Page(client.get("/").text)

    def has(tag, **wanted):
        return any(name == tag and all(a.get(key) == value for key, value in wanted.items())
                   for name, a in page.tags)

    assert has("form", id="invoice-filters", role="search")
    assert has("input", id="invoice-search", name="search", type="search")
    assert has("input", id="invoice-month", name="month", type="month")
    assert has("select", id="invoice-status", name="status")
    for label_for in ("invoice-search", "invoice-month", "invoice-status"):
        assert has("label", **{"for": label_for}), label_for
    for value in ("paid", "unpaid", "overdue"):
        assert has("option", value=value), value
    assert has("a", id="invoice-export")
    # The script gives the link its address, with the filters: the file needs a sign-in.
    assert "`api/invoices/export.csv?${filters}`" in client.get("/static/invoices.js").text
    assert has("table", id="invoices-table")
    assert has("tbody", id="invoice-rows")
    for words in ("Customer", "Month", "Plan", "Total", "Status", "Export CSV"):
        assert words in page.words, words
