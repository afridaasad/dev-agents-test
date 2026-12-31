"""Accounts and sign-in. Passwords and session tokens are stored only as hashes."""
import hashlib
import hmac
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response

import db

router = APIRouter(prefix="/api")

COOKIE = "billing_session"
SESSION_DAYS = 30
PASSWORD_MIN, PASSWORD_MAX = 8, 200
EMAIL_MAX = 254


async def json_body(request: Request):
    """For every changing request. Another site's form cannot send JSON."""
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(415, "This request could not be read. Reload the page and try again.")
    try:
        return await request.json()
    except ValueError:
        raise HTTPException(400, "This request could not be read. Reload the page and try again.")


def read_credentials(body):
    """The email and password as sent, each empty if missing or not text."""
    body = body if isinstance(body, dict) else {}
    email, password = body.get("email"), body.get("password")
    email = email.strip().lower() if isinstance(email, str) else ""
    return email, password if isinstance(password, str) else ""


def valid_email(email):
    name, _, domain = email.partition("@")
    return bool(name and domain and "@" not in domain and len(email) <= EMAIL_MAX
                and email.isprintable() and " " not in email)


def check_password(password):
    """For a password being chosen."""
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise HTTPException(400, f"Use a password of {PASSWORD_MIN} to {PASSWORD_MAX} characters.")


def scrypt(password, salt):
    return hashlib.scrypt(password.encode("utf-8", "surrogatepass"), salt=salt, n=2**14, r=8, p=1)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${scrypt(password, salt).hex()}"


def password_matches(password, stored):
    salt, expected = stored.split("$")
    return hmac.compare_digest(scrypt(password, bytes.fromhex(salt)).hex(), expected)


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def start_session(connection, user_id):
    token = secrets.token_urlsafe(32)
    connection.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at)"
        " VALUES (%s, %s, now() + make_interval(days => %s))",
        (token_hash(token), user_id, SESSION_DAYS))
    return token


def set_cookie(request, response, token):
    https = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 24 * 60 * 60,
                        httponly=True, samesite="lax", secure=https)


def current_user(request: Request):
    """The signed-in account. Every private address depends on this."""
    token = request.cookies.get(COOKIE)
    row = None
    if token:
        with db.connect() as connection:
            row = connection.execute(
                "SELECT u.id, u.email, u.role FROM sessions s JOIN users u ON u.id = s.user_id"
                " WHERE s.token_hash = %s AND s.expires_at > now()",
                (token_hash(token),)).fetchone()
    if not row:
        raise HTTPException(401, "Please sign in.")
    return {"id": row[0], "email": row[1], "role": row[2]}


def current_owner(user=Depends(current_user)):
    """For addresses only an owner may use."""
    if user["role"] != "owner":
        raise HTTPException(403, "Only the owner can see this.")
    return user


def current_admin(user=Depends(current_user)):
    """For addresses only a customer's admin may use."""
    if user["role"] != "customer_admin":
        raise HTTPException(403, "Only a customer's admin can see this.")
    return user


@router.post("/signup", status_code=201)
def sign_up(request: Request, response: Response, body=Depends(json_body)):
    email, password = read_credentials(body)
    if not valid_email(email):
        raise HTTPException(400, "Enter an email address such as name@company.com.")
    check_password(password)
    hashed = hash_password(password)  # before connecting: it is slow on purpose
    with db.connect() as connection:
        # An owner account on a customer admin's email would leave their invite link unusable for good.
        if connection.execute("SELECT 1 FROM customers WHERE email = %s AND user_id IS NULL",
                              (email,)).fetchone():
            raise HTTPException(409, "That email has been invited as a customer's admin. Use your invite link"
                                     " to set a password, or ask whoever invited you for a new one.")
        row = connection.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'owner')"
            " ON CONFLICT (email) DO NOTHING RETURNING id",
            (email, hashed)).fetchone()
        if not row:
            raise HTTPException(409, "That email already has an account. Sign in instead.")
        token = start_session(connection, row[0])
    set_cookie(request, response, token)
    return {"email": email, "role": "owner"}


@router.post("/signin")
def sign_in(request: Request, response: Response, body=Depends(json_body)):
    email, password = read_credentials(body)
    row = None
    if valid_email(email) and len(password) <= PASSWORD_MAX:
        with db.connect() as connection:
            row = connection.execute(
                "SELECT id, password_hash, role FROM users WHERE email = %s", (email,)).fetchone()
    if not row or not password_matches(password, row[1]):
        raise HTTPException(401, "The email or password is not right. Check both and try again.")
    with db.connect() as connection:
        token = start_session(connection, row[0])
    set_cookie(request, response, token)
    return {"email": email, "role": row[2]}


@router.post("/signout", dependencies=[Depends(json_body)])
def sign_out(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        with db.connect() as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash(token),))
    response.delete_cookie(COOKIE)
    return {"signed_out": True}


@router.get("/me")
def me(user=Depends(current_user)):
    return {"email": user["email"], "role": user["role"]}
