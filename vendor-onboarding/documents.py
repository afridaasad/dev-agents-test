"""The vendor's documents: uploading new versions, opening the files and reviewing them."""
import re
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel

import auth
import db
import portal
import vendors

router = APIRouter(prefix="/api")

# Each kind with the name it has in the history.
KINDS = {"insurance": "insurance certificate", "w9": "W-9", "safety": "signed safety form"}
LIMIT = 10 * 1024 * 1024
# Room for the rest of the form around a file of exactly the limit.
REQUEST_LIMIT = LIMIT + 64 * 1024
TOO_BIG = "This file is larger than 10 MB. Choose a smaller one."
WRONG_TYPE = "Choose a PDF, JPG or PNG file."
# By file ending: what the content must start with, and the type it is served as.
TYPES = {
    "pdf": (b"%PDF-", "application/pdf"),
    "png": (b"\x89PNG\r\n\x1a\n", "image/png"),
    "jpg": (b"\xff\xd8\xff", "image/jpeg"),
    "jpeg": (b"\xff\xd8\xff", "image/jpeg"),
}
SHOWN = "id, kind, file_name, expires_on, uploaded_at, decision, reason"


def _safe_name(name):
    """The name without folders or characters that could break out of the download header."""
    name = re.split(r"[/\\]", name)[-1]
    name = "".join(c if c.isprintable() and c not in '";%' else "_" for c in name)
    stem, dot, ending = name.rpartition(".")
    return stem[:199 - len(ending)] + dot + ending if dot else name[:200]


def _checked_file(file):
    """(name, content type, content, None), or a message in the last place."""
    if file is None or not file.filename:
        return None, None, None, "Choose a file to upload."
    name = _safe_name(file.filename)
    start, content_type = TYPES.get(name.rpartition(".")[2].lower(), (None, None))
    content = file.file.read(LIMIT + 1)
    message = None
    if len(content) > LIMIT:
        message = TOO_BIG
    elif not content:
        message = "This file is empty. Choose another one."
    elif not start or not content.startswith(start):
        message = WRONG_TYPE
    return name, content_type, content, message


def _date(text):
    """The date written as YYYY-MM-DD, or None."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


@router.get("/portal/documents")
def own_documents(user=Depends(auth.require("vendor"))):
    with db.connect() as conn:
        portal.own_record(conn, user)
        return {"documents": conn.execute(
            f"SELECT {SHOWN} FROM documents WHERE vendor_id = %s ORDER BY id DESC", (user["vendor_id"],)).fetchall()}


@router.post("/portal/documents/{kind}", status_code=201)
def upload(kind: str, file: UploadFile | None = File(None), expires_on: str = Form(""),
           user=Depends(auth.require("vendor"))):
    """Adds a new version. Earlier versions are kept."""
    if kind not in KINDS:
        raise auth.Refused(404, "There is no such document to upload.")
    name, content_type, content, file_message = _checked_file(file)
    expires = _date(expires_on) if kind == "insurance" else None
    auth.refuse_bad_fields({
        "file": file_message,
        "expires_on": "Enter the date the certificate expires." if kind == "insurance" and not expires else None,
    })
    with db.connect() as conn:
        portal.own_record(conn, user, lock=True)  # so this cannot cross with a removal
        document = conn.execute(
            "INSERT INTO documents (vendor_id, kind, file_name, content_type, content, expires_on, uploaded_by)"
            f" VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING {SHOWN}",
            (user["vendor_id"], kind, name, content_type, content, expires, user["id"])).fetchone()
        vendors.record(conn, user, user["vendor_id"], "Uploaded the " + KINDS[kind])
    return {"document": document}


@router.get("/review-queue")
def review_queue(user=Depends(auth.require("admin", "reviewer"))):
    """The newest versions still waiting for a decision, oldest first."""
    with db.connect() as conn:
        return {"documents": conn.execute(
            "SELECT d.id, d.kind, d.file_name, d.expires_on, d.uploaded_at, v.id AS vendor_id, v.company_name"
            " FROM documents d JOIN vendors v ON v.id = d.vendor_id"
            " WHERE v.company_id = %s AND v.removed_at IS NULL AND d.decision IS NULL"
            " AND NOT EXISTS (SELECT 1 FROM documents n WHERE n.vendor_id = d.vendor_id AND n.kind = d.kind"
            " AND n.id > d.id)"
            " ORDER BY d.id", (user["company_id"],)).fetchall()}


class Rejection(BaseModel):
    reason: str = ""


def _decide(user, document_id, decision, reason=None):
    """Saves the one decision on a newest version, and records it."""
    with db.connect() as conn:
        # Holding the vendor means an upload, a removal or another decision cannot cross with this one.
        found = conn.execute(
            "SELECT d.kind, v.id AS vendor_id FROM documents d JOIN vendors v ON v.id = d.vendor_id"
            " WHERE d.id = %s AND v.company_id = %s AND v.removed_at IS NULL FOR UPDATE OF v",
            (document_id, user["company_id"])).fetchone()
        if not found:
            raise auth.Refused(404, "This document was not found. The vendor may have been removed.")
        # A statement of its own, so it sees whatever was saved while waiting for the vendor.
        document = conn.execute(
            "UPDATE documents d SET decision = %s, reason = %s, decided_by = %s, decided_at = now()"
            " WHERE d.id = %s AND d.decision IS NULL AND NOT EXISTS (SELECT 1 FROM documents n"
            f" WHERE n.vendor_id = d.vendor_id AND n.kind = d.kind AND n.id > d.id) RETURNING {SHOWN}",
            (decision, reason, user["id"], document_id)).fetchone()
        if not document:
            raise auth.Refused(409, "This document has already been decided, or the vendor has uploaded a newer"
                                    " version. Check the review queue again.")
        vendors.record(conn, user, found["vendor_id"], f"{decision.capitalize()} the {KINDS[found['kind']]}")
    return {"document": document}


@router.post("/documents/{document_id}/approve")
def approve(document_id: int, user=Depends(auth.require("admin", "reviewer"))):
    return _decide(user, document_id, "approved")


@router.post("/documents/{document_id}/reject")
def reject(document_id: int, rejection: Rejection, user=Depends(auth.require("admin", "reviewer"))):
    reason = rejection.reason.replace("\r\n", "\n").strip()
    auth.refuse_bad_fields({
        "reason": None if reason and len(reason) <= 500 and reason.replace("\n", "").isprintable()
        else "Say why, as plain text of up to 500 characters. The vendor will see it.",
    })
    return _decide(user, document_id, "rejected", reason)


@router.get("/documents/{document_id}/file")
def open_file(document_id: int, user=Depends(auth.require("admin", "reviewer", "vendor"))):
    """Staff may open any file of their company's vendors, a vendor only their own."""
    with db.connect() as conn:
        document = conn.execute(
            "SELECT d.file_name, d.content_type, d.content FROM documents d JOIN vendors v ON v.id = d.vendor_id"
            " WHERE d.id = %s AND v.company_id = %s AND v.removed_at IS NULL"
            " AND (%s <> 'vendor' OR v.id = %s)",
            (document_id, user["company_id"], user["role"], user["vendor_id"])).fetchone()
    if not document:
        raise auth.Refused(404, "This file was not found.")
    name = document["file_name"]
    # Other alphabets cannot go in a header as they are.
    named = f'filename="{name}"' if name.isascii() else f"filename*=UTF-8''{quote(name)}"
    return Response(bytes(document["content"]), media_type=document["content_type"], headers={
        "Content-Disposition": "attachment; " + named,
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })
