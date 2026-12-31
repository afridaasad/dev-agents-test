"""What a customer's admin sees: their own current month and invoices, all read-only.

Which customer is shown comes from the sign-in alone, never from the address.
"""
from fastapi import APIRouter, Depends, HTTPException

import auth
import customers
import db
import inputs
import invoices

router = APIRouter(prefix="/api/my")


def own_customer(connection, user):
    """The ids of the signed-in admin's customer and of its owner, and the customer's name."""
    row = connection.execute("SELECT id, owner_id, name FROM customers WHERE user_id = %s",
                             (user["id"],)).fetchone()
    if not row:
        raise HTTPException(404, customers.NOT_FOUND)
    return row


@router.get("/summary")
def my_summary(user=Depends(auth.current_admin)):
    with db.connect() as connection:
        customer_id, owner_id, name = own_customer(connection, user)
        customer = customers.find(connection, owner_id, customer_id)
        return {"customer_name": name, **customers.month_summary(connection, customer)}


@router.get("/invoices")
def my_invoices(search: str = "", month: str = "", status: str = "", user=Depends(auth.current_admin)):
    with db.connect() as connection:
        customer_id, owner_id, _ = own_customer(connection, user)
    # Outside the block above: it opens a connection of its own.
    return {"invoices": invoices.matching(owner_id, search, month, status, customer_id)}


@router.get("/invoices/{invoice_id}")
def my_invoice(invoice_id: str, user=Depends(auth.current_admin)):
    number = inputs.read_id(invoice_id, invoices.NOT_FOUND)
    with db.connect() as connection:
        customer_id, owner_id, _ = own_customer(connection, user)
        invoice = invoices.find(connection, owner_id, number, customer_id)
        return {**invoice, "lines": invoices.lines_of(connection, number)}
