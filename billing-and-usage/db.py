"""Database connections. Every table lives in the schema named by DB_SCHEMA."""
import os
import threading
from contextlib import contextmanager

import psycopg
from psycopg import sql

# The database server allows few connections.
SLOTS = threading.BoundedSemaphore(3)


def schema_name():
    return sql.Identifier(os.environ["DB_SCHEMA"])


@contextmanager
def connect():
    """One transaction: saved if the block finishes, undone if it fails, then closed."""
    with SLOTS:
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as connection:
            connection.execute(sql.SQL("SET search_path TO {}").format(schema_name()))
            yield connection


def init():
    """Run at every start-up, so it only creates what is missing."""
    with connect() as connection:
        connection.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(schema_name()))
