"""Vendors of a company, and the record of every change to them."""
import psycopg
from fastapi import APIRouter, Depends
from pydantic import BaseModel

import auth
import db

# The same list is offered on the pages (static/index.html).
TRADES = ("Carpentry", "Concrete", "Drywall", "Electrical", "Excavation", "Flooring", "HVAC", "Landscaping",
          "Masonry", "Painting", "Plumbing", "Roofing", "Steel", "Other")

router = APIRouter(prefix="/api/vendors")


class NewVendor(BaseModel):
    company_name: str = ""
    contact_name: str = ""
    email: str = ""
    phone: str = ""
    trade: str = ""


def record(conn, user, vendor_id, what):
    """Writes who did what to a vendor. Use the connection of the change, so both are saved or neither."""
    conn.execute("INSERT INTO history (company_id, vendor_id, user_id, who, what) VALUES (%s, %s, %s, %s, %s)",
                 (user["company_id"], vendor_id, user["id"], user["name"], what))


@router.post("", status_code=201)
def add_vendor(details: NewVendor, user=Depends(auth.require("admin"))):
    vendor = {field: value.strip() for field, value in details.model_dump().items()}
    auth.refuse_bad_fields({
        "company_name": auth.name_error(vendor["company_name"], "the company name"),
        "contact_name": auth.name_error(vendor["contact_name"], "the contact's name"),
        "email": auth.email_error(vendor["email"]),
        "phone": auth.name_error(vendor["phone"], "a phone number"),
        "trade": None if vendor["trade"] in TRADES else "Choose a trade from the list.",
    })
    try:
        with db.connect() as conn:
            vendor_id = conn.execute(
                "INSERT INTO vendors (company_id, company_name, contact_name, email, phone, trade)"
                " VALUES (%(owner)s, %(company_name)s, %(contact_name)s, %(email)s, %(phone)s, %(trade)s)"
                " RETURNING id", {**vendor, "owner": user["company_id"]}).fetchone()["id"]
            record(conn, user, vendor_id, "Added the vendor")
    except psycopg.errors.UniqueViolation:
        message = "You already have a vendor with this email. Use a different email."
        raise auth.Refused(409, message, fields={"email": message}) from None
    return {"vendor": {"id": vendor_id, **vendor}}
