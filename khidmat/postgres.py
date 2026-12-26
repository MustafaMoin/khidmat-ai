"""PostgreSQL backend for the production WSGI service."""
import re
from contextlib import contextmanager
from types import SimpleNamespace

import psycopg
from psycopg.rows import dict_row

from .db import CURRENT_SCHEMA_VERSION, SCHEMA_V2_SQL, Database
from .validation import iso_utc

# The shared service uses positional SQLite parameters and generated integer keys.
_GENERATED = re.compile(r"INSERT INTO (users|requests|donations|allocations|deliveries)\b", re.I)


class Connection:
    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql, params=()):
        sql = sql.strip().replace("?", "%s")
        if _GENERATED.match(sql):
            row = self.raw.execute(sql + " RETURNING id", params).fetchone()
            return SimpleNamespace(lastrowid=row["id"], rowcount=1)
        return self.raw.execute(sql, params)


class PostgresDatabase:
    def __init__(self, url):
        self.url = url

    @contextmanager
    def connect(self):
        with psycopg.connect(self.url, row_factory=dict_row, prepare_threshold=None,
                             connect_timeout=8) as raw:
            yield Connection(raw)

    @contextmanager
    def transaction(self):
        with self.connect() as conn:
            # Serialize stock and reference number changes across serverless instances.
            conn.execute("SELECT pg_advisory_xact_lock(75342166)")
            yield conn

    def init_and_migrate(self, settings):
        if settings.demo_mode or settings.seed_demo_data or not settings.admin_password:
            raise RuntimeError("PostgreSQL requires private administrator credentials and no seed data.")
        schema = SCHEMA_V2_SQL.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
        schema = schema.replace(" COLLATE NOCASE", "")
        with self.transaction() as conn:
            for statement in schema.split(";"):
                if statement.strip():
                    conn.execute(statement)
            conn.execute("INSERT INTO schema_migrations(version, description, applied_at) "
                         "VALUES (?, ?, ?) ON CONFLICT (version) DO NOTHING",
                         (CURRENT_SCHEMA_VERSION, "Khidmat welfare operations", iso_utc()))
            Database._ensure_bootstrap_accounts(self, conn, settings)
