"""Vendor Onboarding: FastAPI and Postgres."""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import db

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


@app.exception_handler(RequestValidationError)
async def bad_request(request: Request, exc):
    return error(400, "Some details are missing or not valid. Check them and try again.")


@app.exception_handler(Exception)
async def unexpected(request: Request, exc):
    # The route pattern, not the address, so a secret in an address is never logged.
    route = getattr(request.scope.get("route"), "path", "unknown")
    log.error("Unexpected error on %s %s", request.method, route, exc_info=exc)
    return error(500, "Something went wrong. Please try again.")


@app.get("/health")
def health():
    commit = HERE / "COMMIT"
    return {"commit": commit.read_text().strip() if commit.exists() else "dev"}
