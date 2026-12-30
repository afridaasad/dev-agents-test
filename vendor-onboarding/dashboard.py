"""The numbers on the dashboard. Each one is counted the same way as the list it opens."""
from fastapi import APIRouter, Depends

import auth
import db
import documents
import status
import vendors

router = APIRouter(prefix="/api")


@router.get("/dashboard")
def dashboard(user=Depends(auth.require("admin", "reviewer"))):
    values = {"owner": user["company_id"], "days": vendors.EXPIRING_DAYS}
    with db.connect() as conn:
        rows = conn.execute(
            f"SELECT status, count(*) AS total, count(*) FILTER (WHERE {vendors.EXPIRING_SOON}) AS soon"
            f" FROM ({status.VENDORS}) s WHERE company_id = %(owner)s AND removed_at IS NULL GROUP BY status",
            values).fetchall()
        waiting = conn.execute("SELECT count(*) AS total" + documents.WAITING, values).fetchone()["total"]
    counted = {row["status"]: row["total"] for row in rows}
    return {"statuses": {name: counted.get(name, 0) for name in status.STATUSES},
            "waiting_for_review": waiting, "expiring_soon": sum(row["soon"] for row in rows)}
