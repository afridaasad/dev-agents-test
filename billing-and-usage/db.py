"""Database connections. Every table lives in the schema named by DB_SCHEMA."""
import os
import threading
from contextlib import contextmanager

import psycopg
from psycopg import sql

# The database server allows few connections.
SLOTS = threading.BoundedSemaphore(3)

TABLES = (
    """CREATE TABLE IF NOT EXISTS users (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        email text NOT NULL UNIQUE,
        password_hash text NOT NULL,
        role text NOT NULL CHECK (role IN ('owner', 'customer_admin')),
        created_at timestamptz NOT NULL DEFAULT now())""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token_hash text PRIMARY KEY,
        user_id bigint NOT NULL REFERENCES users (id),
        expires_at timestamptz NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS history (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        owner_id bigint NOT NULL REFERENCES users (id),
        actor_id bigint NOT NULL REFERENCES users (id),
        action text NOT NULL,
        what text NOT NULL,
        at timestamptz NOT NULL DEFAULT clock_timestamp())""",
    "CREATE INDEX IF NOT EXISTS history_by_owner ON history (owner_id, id)",
)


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
        for table in TABLES:
            connection.execute(table)
