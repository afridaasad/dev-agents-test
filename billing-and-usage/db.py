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
    """CREATE TABLE IF NOT EXISTS plans (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        owner_id bigint NOT NULL REFERENCES users (id),
        name text NOT NULL,
        monthly_price_cents bigint NOT NULL CHECK (monthly_price_cents >= 0),
        included_ai_calls bigint NOT NULL CHECK (included_ai_calls >= 0),
        included_minutes bigint NOT NULL CHECK (included_minutes >= 0),
        extra_call_price_cents bigint NOT NULL CHECK (extra_call_price_cents >= 0),
        extra_minute_price_cents bigint NOT NULL CHECK (extra_minute_price_cents >= 0))""",
    "CREATE INDEX IF NOT EXISTS plans_by_owner ON plans (owner_id)",
    # A deleted plan that a customer was on in the past is hidden: those months still need its prices.
    "ALTER TABLE plans ADD COLUMN IF NOT EXISTS hidden boolean NOT NULL DEFAULT false",
    """CREATE TABLE IF NOT EXISTS customers (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        owner_id bigint NOT NULL REFERENCES users (id),
        name text NOT NULL,
        email text NOT NULL UNIQUE,
        customer_since date NOT NULL,
        user_id bigint REFERENCES users (id))""",
    "CREATE INDEX IF NOT EXISTS customers_by_owner ON customers (owner_id)",
    """CREATE TABLE IF NOT EXISTS customer_plans (
        customer_id bigint NOT NULL REFERENCES customers (id),
        plan_id bigint NOT NULL REFERENCES plans (id),
        starts_month date NOT NULL,
        PRIMARY KEY (customer_id, starts_month))""",
    "CREATE INDEX IF NOT EXISTS customer_plans_by_plan ON customer_plans (plan_id)",
    """CREATE TABLE IF NOT EXISTS invites (
        customer_id bigint PRIMARY KEY REFERENCES customers (id),
        token_hash text NOT NULL UNIQUE,
        expires_at timestamptz NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS usage_entries (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        customer_id bigint NOT NULL REFERENCES customers (id),
        used_on date NOT NULL,
        kind text NOT NULL CHECK (kind IN ('calls', 'minutes')),
        amount bigint NOT NULL CHECK (amount > 0),
        note text NOT NULL,
        cancelled_at timestamptz,
        cancel_reason text NOT NULL DEFAULT '')""",
    "CREATE INDEX IF NOT EXISTS usage_by_customer ON usage_entries (customer_id, used_on)",
    # An invoice keeps its own copy of names, prices and amounts, so later changes cannot alter it.
    # Amounts are numeric: the largest usage at the largest price does not fit in a bigint.
    """CREATE TABLE IF NOT EXISTS invoices (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        customer_id bigint NOT NULL REFERENCES customers (id),
        month date NOT NULL,
        invoice_date date NOT NULL,
        customer_name text NOT NULL,
        plan_name text NOT NULL,
        total_cents numeric NOT NULL,
        UNIQUE (customer_id, month))""",
    # Whether it has been paid is the one thing about an invoice that can change.
    "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS paid boolean NOT NULL DEFAULT false",
    """CREATE TABLE IF NOT EXISTS invoice_lines (
        invoice_id bigint NOT NULL REFERENCES invoices (id),
        position integer NOT NULL,
        description text NOT NULL,
        quantity numeric NOT NULL,
        unit_price_cents bigint NOT NULL,
        amount_cents numeric NOT NULL,
        PRIMARY KEY (invoice_id, position))""",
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
