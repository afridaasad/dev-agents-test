"""The vendor's documents: uploading new versions and opening the files."""
import re
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile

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
SHOWN = "id, kind, file_name, expires_on, uploaded_at"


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
