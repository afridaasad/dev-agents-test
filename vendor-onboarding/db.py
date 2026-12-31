"""Postgres access: every table lives in DB_SCHEMA, with at most 3 connections."""
import os
import threading
from contextlib import contextmanager

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

_slots = threading.BoundedSemaphore(3)

TABLES = """
CREATE TABLE IF NOT EXISTS companies (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS vendors (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company_id bigint NOT NULL REFERENCES companies ON DELETE CASCADE,
    company_name text NOT NULL,
    contact_name text NOT NULL,
    email text NOT NULL,
    phone text NOT NULL,
    trade text NOT NULL,
    address text NOT NULL DEFAULT '',
    tax_id text NOT NULL DEFAULT '',
    trades text[] NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now(),
    removed_at timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS vendors_email ON vendors (company_id, lower(email)) WHERE removed_at IS NULL;
CREATE TABLE IF NOT EXISTS users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company_id bigint NOT NULL REFERENCES companies ON DELETE CASCADE,
    vendor_id bigint REFERENCES vendors ON DELETE CASCADE,  -- set for vendor logins only
    name text NOT NULL,
    email text NOT NULL,
    role text NOT NULL CHECK (role IN ('admin', 'reviewer', 'vendor')),
    password_hash text,  -- empty until the person sets a password
    created_at timestamptz NOT NULL DEFAULT now(),
    removed_at timestamptz,
    CHECK ((role = 'vendor') = (vendor_id IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS users_team_email ON users (company_id, lower(email))
    WHERE removed_at IS NULL AND role <> 'vendor';
CREATE UNIQUE INDEX IF NOT EXISTS users_vendor ON users (vendor_id) WHERE removed_at IS NULL;
CREATE TABLE IF NOT EXISTS sessions (
    token_hash text PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS password_links (
    token_hash text PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('invite', 'reset', 'set-password')),
    user_id bigint REFERENCES users ON DELETE CASCADE,
    vendor_id bigint REFERENCES vendors ON DELETE CASCADE,  -- invites: the vendor has no login yet
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    used_at timestamptz,
    CHECK ((kind = 'invite') = (vendor_id IS NOT NULL)),
    CHECK ((kind = 'invite') = (user_id IS NULL))
);
CREATE TABLE IF NOT EXISTS documents (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,  -- the highest id is the newest version
    vendor_id bigint NOT NULL REFERENCES vendors ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('insurance', 'w9', 'safety')),
    file_name text NOT NULL,
    content_type text NOT NULL,
    content bytea NOT NULL,
    expires_on date,
    uploaded_by bigint REFERENCES users ON DELETE SET NULL,
    uploaded_at timestamptz NOT NULL DEFAULT now(),
    decision text CHECK (decision IN ('approved', 'rejected')),
    reason text,
    decided_by bigint REFERENCES users ON DELETE SET NULL,
    decided_at timestamptz
);
CREATE INDEX IF NOT EXISTS documents_vendor ON documents (vendor_id, kind, id);
CREATE TABLE IF NOT EXISTS history (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company_id bigint NOT NULL REFERENCES companies ON DELETE CASCADE,
    vendor_id bigint NOT NULL REFERENCES vendors ON DELETE CASCADE,
    user_id bigint REFERENCES users ON DELETE SET NULL,
    who text NOT NULL,  -- the name at the time of the change
    what text NOT NULL,
    at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS history_vendor ON history (vendor_id, id);
"""


def _schema():
    return sql.Identifier(os.environ["DB_SCHEMA"])


@contextmanager
def connect():
    """One connection: saved on success, undone on error, always closed."""
    with _slots:
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=10) as conn:
            conn.execute(sql.SQL("SET search_path TO {}").format(_schema()))
            conn.commit()
            yield conn


def create_tables():
    with connect() as conn:
        conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(_schema()))
        conn.execute(TABLES)
