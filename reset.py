"""Delete all vendors: python reset.py"""
from app import db

with db() as conn:
    conn.execute("DELETE FROM vendors")
print("reset")
