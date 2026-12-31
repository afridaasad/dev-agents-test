"""Billing and Usage: start from this folder with  python -m uvicorn app:app"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import auth
import customers
import dashboard
import db
import history
import invoices
import my
import plans
import usage

FOLDER = Path(__file__).resolve().parent
COMMIT_FILE = FOLDER / "COMMIT"


@asynccontextmanager
async def lifespan(_app):
    db.init()
    yield


# No documentation pages: they load scripts from outside the app and need no sign-in.
app = FastAPI(title="Billing and Usage", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=FOLDER / "static"), name="static")
app.include_router(auth.router)
app.include_router(history.router)
app.include_router(plans.router)
app.include_router(customers.router)
app.include_router(usage.router)
app.include_router(invoices.router)
app.include_router(my.router)
app.include_router(dashboard.router)


@app.get("/health")
def health():
    commit = COMMIT_FILE.read_text().strip() if COMMIT_FILE.is_file() else "dev"
    return {"commit": commit}


@app.get("/")
def page():
    return FileResponse(FOLDER / "static" / "index.html")
