"""Mini Vendor List: FastAPI, SQLite, one web page."""
import math
import operator
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

HERE = Path(__file__).parent
app = FastAPI()


class Vendor(BaseModel):
    name: str
    email: str
    trade: str = ""
    phone: str | None = ""


def db():
    conn = sqlite3.connect(os.environ.get("VENDOR_DB", str(HERE / "vendors.db")), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE IF NOT EXISTS vendors (id INTEGER PRIMARY KEY, name TEXT, email TEXT, trade TEXT)")
    if "phone" not in [column["name"] for column in conn.execute("PRAGMA table_info(vendors)")]:
        try:
            conn.execute("ALTER TABLE vendors ADD COLUMN phone TEXT DEFAULT ''")
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc):  # another request may have just added it
                raise
    return closing(conn)


def error(status, message):
    return JSONResponse({"error": message}, status_code=status)


@app.exception_handler(RequestValidationError)
async def bad_request(request: Request, exc):
    return error(400, "Name and a valid email are required")  # never show internals


@app.exception_handler(Exception)
async def unexpected(request: Request, exc):
    return error(500, "Something went wrong")


@app.get("/", response_class=HTMLResponse)
def page():
    return (HERE / "index.html").read_text()


@app.get("/calculator", response_class=HTMLResponse)
def calculator():
    return (HERE / "calculator.html").read_text()


@app.get("/health")
def health():
    commit = HERE / "COMMIT"
    return {"status": "ok", "commit": commit.read_text().strip() if commit.exists() else "unknown"}


def calculate(operation, a, b):
    try:
        result = round(operation(float(a), float(b)), 10)
    except ValueError:  # missing or not a number
        result = math.nan
    if not math.isfinite(result):  # nan, inf, a too-large input or an overflowing result
        return error(400, "a and b must be numbers")
    if result.is_integer() and abs(result) < 2**53:
        result = int(result)  # 4, not 4.0
    return {"result": result}


@app.get("/add")
def add(a: str = "", b: str = ""):  # text, so bad input never reaches the vendor validation message
    return calculate(operator.add, a, b)


@app.get("/multiply")
def multiply(a: str = "", b: str = ""):
    return calculate(operator.mul, a, b)


@app.get("/vendors")
def list_vendors():
    with db() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM vendors ORDER BY id")]


@app.post("/vendors", status_code=201)
def add_vendor(vendor: Vendor):
    name, email = vendor.name.strip(), vendor.email.strip()
    if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return error(400, "Name and a valid email are required")
    trade, phone = vendor.trade.strip(), (vendor.phone or "").strip()
    with db() as conn:
        cur = conn.execute("INSERT INTO vendors (name, email, trade, phone) VALUES (?, ?, ?, ?)",
                           (name, email, trade, phone))
        return {"id": cur.lastrowid, "name": name, "email": email, "trade": trade, "phone": phone}
