import os
import sys
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

# The repository root has its own app.py and its pytest.ini puts the root on the path,
# so this folder has to come first.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def schema(monkeypatch):
    """A throwaway schema next to DB_SCHEMA, so tests never drop one that holds real data."""
    name = f"{os.environ['DB_SCHEMA'][:40]}_test_{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("DB_SCHEMA", name)
    yield name
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as connection:
        connection.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))
