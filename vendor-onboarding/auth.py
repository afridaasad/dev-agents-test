"""Sign up, sign in, sign out and role checks."""
import hashlib
import hmac
import re
import secrets

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

import db

COOKIE = "vendor_onboarding_session"
SESSION_DAYS = 7
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

router = APIRouter(prefix="/api/auth")


class Refused(Exception):
    """A request that is turned down, with a message the person can read."""

    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status = status
        self.body = {"error": message, **extra}


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode("utf-8", "surrogatepass"), salt=salt, n=2**14, r=8, p=1)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def password_matches(password, stored):
    salt, digest = stored.split("$")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)), bytes.fromhex(digest))


def hash_token(token):
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def current_user(request: Request):
    """The signed-in person, read from the database on every request."""
    token = request.cookies.get(COOKIE)
    user = None
    if token:
        with db.connect() as conn:
            user = conn.execute(
                "SELECT u.id, u.company_id, u.vendor_id, u.name, u.email, u.role, c.name AS company_name"
                " FROM sessions s JOIN users u ON u.id = s.user_id JOIN companies c ON c.id = u.company_id"
                " WHERE s.token_hash = %s AND s.expires_at > now() AND u.removed_at IS NULL",
                (hash_token(token),)).fetchone()
    if not user:
        raise Refused(401, "Please sign in to continue.")
    return user


def require(*roles):
    """A dependency that lets in only these roles. The route must still filter by user["company_id"]."""
    def check(request: Request):
        user = current_user(request)
        if user["role"] not in roles:
            raise Refused(403, "You do not have access to this. Ask your company's admin if you need it.")
        return user

    return check


def _public(user):
    return {"name": user["name"], "email": user["email"], "role": user["role"],
            "company": {"id": user["company_id"], "name": user["company_name"]}}


def _new_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at)"
                 " VALUES (%s, %s, now() + make_interval(days => %s))",
                 (hash_token(token), user_id, SESSION_DAYS))
    return token


def _set_cookie(request, response, token):
    https = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 24 * 3600, path="/",
                        httponly=True, samesite="lax", secure=https)


class SignUp(BaseModel):
    company_name: str = ""
    name: str = ""
    email: str = ""
    password: str = ""


def name_error(value, label):
    if not value or len(value) > 200 or not value.isprintable():
        return f"Enter {label}, up to 200 characters."
    return None


def email_error(email):
    if len(email) > 254 or not email.isprintable() or not EMAIL.fullmatch(email):
        return "Enter an email address, like name@company.com."
    return None


def password_error(password):
    return None if 8 <= len(password) <= 200 else "Use a password of 8 to 200 characters."


def refuse_bad_fields(errors):
    """Takes {field: message or None} and turns the request down if any field has a message."""
    errors = {field: message for field, message in errors.items() if message}
    if errors:
        raise Refused(400, "Check the marked fields and try again.", fields=errors)


@router.post("/signup", status_code=201)
def sign_up(details: SignUp, request: Request, response: Response):
    company_name, name, email = (value.strip() for value in (details.company_name, details.name, details.email))
    refuse_bad_fields({"company_name": name_error(company_name, "your company name"),
                       "name": name_error(name, "your name"), "email": email_error(email),
                       "password": password_error(details.password)})
    password_hash = hash_password(details.password)  # slow on purpose, so done before taking a connection
    with db.connect() as conn:
        company_id = conn.execute("INSERT INTO companies (name) VALUES (%s) RETURNING id",
                                  (company_name,)).fetchone()["id"]
        user_id = conn.execute("INSERT INTO users (company_id, name, email, role, password_hash)"
                               " VALUES (%s, %s, %s, 'admin', %s) RETURNING id",
                               (company_id, name, email, password_hash)).fetchone()["id"]
        token = _new_session(conn, user_id)
    _set_cookie(request, response, token)
    return _public({"name": name, "email": email, "role": "admin",
                    "company_id": company_id, "company_name": company_name})


class SignIn(BaseModel):
    email: str = ""
    password: str = ""
    company_id: int | None = None


def _logins(email):
    """Every login with this email that has a password, team logins first."""
    if not email.isprintable():
        return []
    with db.connect() as conn:
        return conn.execute(
            "SELECT u.id, u.company_id, u.name, u.email, u.role, u.password_hash, c.name AS company_name"
            " FROM users u JOIN companies c ON c.id = u.company_id"
            " WHERE lower(u.email) = lower(%s) AND u.removed_at IS NULL AND u.password_hash IS NOT NULL"
            " ORDER BY u.role = 'vendor', u.id", (email,)).fetchall()


@router.post("/signin")
def sign_in(details: SignIn, request: Request, response: Response):
    logins = _logins(details.email.strip())
    if not logins:
        hash_password(details.password)  # takes as long as a wrong password, so emails cannot be guessed
    matches = {}  # one login per company
    for user in logins:
        if details.company_id in (None, user["company_id"]) and password_matches(details.password,
                                                                               user["password_hash"]):
            matches.setdefault(user["company_id"], user)
    if not matches:
        raise Refused(401, "The email or password is not right. Check them and try again.")
    if len(matches) > 1:
        raise Refused(409, "Choose which company to sign in to.",
                      companies=[{"id": u["company_id"], "name": u["company_name"]} for u in matches.values()])
    [user] = matches.values()
    with db.connect() as conn:
        token = _new_session(conn, user["id"])
    _set_cookie(request, response, token)
    return _public(user)


class SetPassword(BaseModel):
    token: str = ""
    password: str = ""


@router.post("/set-password")
def set_password(details: SetPassword, request: Request, response: Response):
    """Uses up a reset or new-member link. Every earlier sign-in of that person ends."""
    refuse_bad_fields({"password": password_error(details.password)})
    password_hash = hash_password(details.password)
    with db.connect() as conn:
        # Marking it used in the same statement that checks it means it cannot be used twice at once.
        link = conn.execute(
            "UPDATE password_links l SET used_at = now() FROM users u"
            " WHERE l.token_hash = %s AND l.kind IN ('reset', 'set-password') AND l.used_at IS NULL"
            " AND l.expires_at > now() AND u.id = l.user_id AND u.removed_at IS NULL RETURNING l.user_id",
            (hash_token(details.token),)).fetchone()
        if not link:
            raise Refused(400, "This link does not work any more. Ask your company's admin for a new one.")
        conn.execute("UPDATE users SET password_hash = %s WHERE id = %s", (password_hash, link["user_id"]))
        # A vendor's new password goes in their history. A team login has no vendor, so nothing is added.
        conn.execute("INSERT INTO history (company_id, vendor_id, user_id, who, what)"
                     " SELECT company_id, vendor_id, id, name, 'Set a new password from a reset link' FROM users"
                     " WHERE id = %s AND vendor_id IS NOT NULL", (link["user_id"],))
        # Also signs this browser out, whoever was using it.
        conn.execute("DELETE FROM sessions WHERE user_id = %s OR token_hash = %s",
                     (link["user_id"], hash_token(request.cookies.get(COOKIE, ""))))
    response.delete_cookie(COOKIE, path="/")
    return {}


@router.post("/signout")
def sign_out(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        with db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = %s", (hash_token(token),))
    response.delete_cookie(COOKIE, path="/")
    return {}


@router.get("/me")
def me(request: Request):
    return _public(current_user(request))
