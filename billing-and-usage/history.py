"""Who added, changed or cancelled what, and when. Each owner sees only their own entries."""
from datetime import timezone

from fastapi import APIRouter, Depends

import auth
import db

router = APIRouter(prefix="/api")


def record(connection, owner_id, actor, action, what):
    """Call on the connection that makes the change, so both are saved or neither is.

    actor is the signed-in account, action a word such as "added", what a name a person would know.
    """
    connection.execute(
        "INSERT INTO history (owner_id, actor_id, action, what) VALUES (%s, %s, %s, %s)",
        (owner_id, actor["id"], action, what))


def record_many(connection, owner_id, actor, action, whats):
    """record() for several things changed at once, sent to the database together."""
    connection.cursor().executemany(
        "INSERT INTO history (owner_id, actor_id, action, what) VALUES (%s, %s, %s, %s)",
        [(owner_id, actor["id"], action, what) for what in whats])


@router.get("/history")
def list_history(search: str = "", action: str = "", owner=Depends(auth.current_owner)):
    # The database cannot take a zero character. strpos treats the rest of the text literally.
    search, action = (text.replace("\x00", "").strip() for text in (search, action))
    with db.connect() as connection:
        rows = connection.execute(
            "SELECT h.at, u.email, h.action, h.what FROM history h JOIN users u ON u.id = h.actor_id"
            " WHERE h.owner_id = %(owner)s"
            " AND (%(action)s = '' OR h.action = %(action)s)"
            " AND (%(search)s = ''"
            "      OR strpos(lower(h.what), lower(%(search)s)) > 0"
            "      OR strpos(lower(u.email), lower(%(search)s)) > 0"
            "      OR strpos(lower(h.action), lower(%(search)s)) > 0)"
            " ORDER BY h.id DESC",
            {"owner": owner["id"], "action": action, "search": search}).fetchall()
    return {"entries": [
        {"at": at.astimezone(timezone.utc).isoformat(), "who": who, "action": done, "what": what}
        for at, who, done, what in rows]}
