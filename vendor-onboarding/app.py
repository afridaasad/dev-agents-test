"""Vendor Onboarding: FastAPI and Postgres."""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import auth
import dashboard
import db
import documents
import portal
import team
import vendors

HERE = Path(__file__).parent
log = logging.getLogger("vendor_onboarding")


@asynccontextmanager
async def lifespan(app):
    db.create_tables()
    yield


# The built-in documentation pages load files from outside the app, so they are off.
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def error(status, message):
    return JSONResponse({"error": message}, status_code=status)


app.include_router(auth.router)
app.include_router(team.router)
app.include_router(vendors.router)
app.include_router(portal.router)
app.include_router(portal.profile_router)
app.include_router(documents.router)
app.include_router(dashboard.router)


@app.middleware("http")
async def refuse_huge_uploads(request: Request, call_next):
    # Judged by the stated size, before any of the file is received.
    if request.method == "POST" and request.url.path.startswith("/api/portal/documents/"):
        size = request.headers.get("content-length", "")
        if not size.isdigit() or int(size) > documents.REQUEST_LIMIT:
            return JSONResponse({"error": "Check the marked fields and try again.",
                                 "fields": {"file": documents.TOO_BIG}}, status_code=400)
    return await call_next(request)


@app.middleware("http")
async def refuse_forged_writes(request: Request, call_next):
    # Another site cannot add this header to a request, so it cannot act as the signed-in person.
    if (request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path.startswith("/api/")
            and request.headers.get("x-requested-with") != "vendor-onboarding"):
        return error(403, "This request could not be accepted. Reload the page and try again.")
    return await call_next(request)


@app.exception_handler(auth.Refused)
async def refused(request: Request, exc):
    return JSONResponse(exc.body, status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def bad_request(request: Request, exc):
    return error(400, "Some details are missing or not valid. Check them and try again.")


@app.exception_handler(Exception)
async def unexpected(request: Request, exc):
    # The route pattern, not the address, so a secret in an address is never logged.
    route = getattr(request.scope.get("route"), "path", "unknown")
    log.error("Unexpected error on %s %s", request.method, route, exc_info=exc)
    return error(500, "Something went wrong. Please try again.")


app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.get("/")
def page():
    return FileResponse(HERE / "static" / "index.html")


@app.get("/health")
def health():
    commit = HERE / "COMMIT"
    return {"commit": commit.read_text().strip() if commit.exists() else "dev"}
