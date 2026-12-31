"""The versions of a vendor's documents as they are shown: everything about them except the file itself."""

SHOWN = "id, kind, file_name, expires_on, uploaded_at, decision, reason"


def of(conn, vendor_id):
    """Every version, newest first. The caller has already checked that the vendor may be seen."""
    return conn.execute(f"SELECT {SHOWN} FROM documents WHERE vendor_id = %s ORDER BY id DESC",
                        (vendor_id,)).fetchall()
