"""A vendor's status, worked out from what is saved each time it is asked for. It is never stored or typed."""

STATUSES = ("Invited", "In progress", "Waiting for review", "Changes needed", "Approved", "Expired")

# Every vendor with its status, and expires_on: the expiry date of the insurance that counts, if any. Use it as a subquery and filter on the outside, so that every page agrees.
# The first line that fits wins. "Newest" is the latest version of each of the three kinds of document.
# A certificate is still valid on its expiry day, and "today" is the date in UTC.
VENDORS = """
SELECT v.*, certificate.expires_on, CASE
    WHEN NOT EXISTS (SELECT 1 FROM users u WHERE u.vendor_id = v.id AND u.removed_at IS NULL
                     AND u.password_hash IS NOT NULL) THEN 'Invited'
    WHEN certificate.expires_on < (now() AT TIME ZONE 'UTC')::date THEN 'Expired'
    WHEN newest.rejected > 0 THEN 'Changes needed'
    WHEN v.address = '' OR v.tax_id = '' OR cardinality(v.trades) = 0 OR newest.uploaded < 3 THEN 'In progress'
    WHEN newest.approved < 3 THEN 'Waiting for review'
    ELSE 'Approved'
END AS status
FROM vendors v LEFT JOIN LATERAL (
    SELECT d.expires_on FROM documents d WHERE d.vendor_id = v.id AND d.kind = 'insurance'
    AND d.decision IS DISTINCT FROM 'rejected' ORDER BY d.id DESC LIMIT 1
) certificate ON true CROSS JOIN LATERAL (
    SELECT count(*) AS uploaded,
           count(*) FILTER (WHERE decision = 'approved') AS approved,
           count(*) FILTER (WHERE decision = 'rejected') AS rejected
    FROM (SELECT DISTINCT ON (kind) decision FROM documents WHERE vendor_id = v.id ORDER BY kind, id DESC) latest
) newest
"""


def of(conn, vendor_id):
    """The status of one vendor. The caller has already checked that it may be seen."""
    return conn.execute(f"SELECT status FROM ({VENDORS}) s WHERE id = %s", (vendor_id,)).fetchone()["status"]
