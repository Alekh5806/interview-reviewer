"""Bounded PostgreSQL connections, explicit transactions and ordered SQL migrations."""
from contextlib import contextmanager
import sqlite3
import time

import click
from flask import current_app, g
import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout

from .config import BACKEND_DIR
from .api import ApiError


class Database:
    def __init__(self, config, pool=None):
        self.pool = pool
        self.queries = 0
        self.query_seconds = 0.0
        url = config["DATABASE_URL"]
        self.postgres = bool(url)
        if pool is not None:
            try:
                self.conn = pool.getconn()
            except PoolTimeout:
                raise ApiError(503, "database_busy", "Database busy. Try again shortly.") from None
        elif self.postgres:
            self.conn = psycopg.connect(url, autocommit=True, connect_timeout=5)
        else:
            self.conn = sqlite3.connect(config["IDENTITY_DB"], isolation_level=None, timeout=10)
            self.conn.execute("PRAGMA foreign_keys = ON")

    def execute(self, sql, params=()):
        # Shared SQL files and statements use qmark placeholders exclusively.
        start = time.monotonic()
        try:
            return self.conn.execute(sql.replace("?", "%s") if self.postgres else sql, params)
        finally:
            self.queries += 1
            self.query_seconds += time.monotonic() - start

    def close(self):
        if self.pool is not None:
            self.pool.putconn(self.conn)
        else:
            self.conn.close()

    @contextmanager
    def transaction(self, *, write=True):
        if self.postgres:
            with self.conn.transaction():
                if not write:
                    self.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                yield self
            return
        self.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield self
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise


def db():
    if "database" not in g:
        g.database = Database(current_app.config, current_app.extensions.get("db_pool"))
    return g.database


def migrations():
    return sorted((BACKEND_DIR / "migrations").glob("*.sql"))


def upgrade():
    """Run each version once, under one transactional migration lock."""
    with db().transaction() as conn:
        if conn.postgres:
            conn.execute("SELECT pg_advisory_xact_lock(42173002)")
        conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                        version TEXT PRIMARY KEY, applied_at BIGINT NOT NULL)""")
        versions = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
        files = migrations()
        if versions != {p.stem for p in files[:len(versions)]}:
            raise RuntimeError("Database migration history does not match this application.")
        for path in files[len(versions):]:
            # Migrations are simple DDL statements without embedded semicolons.
            for statement in path.read_text(encoding="utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
            conn.execute("INSERT INTO schema_migrations VALUES (?, ?)", (path.stem, int(time.time())))


def install_database(app):
    config = app.config
    config["IDENTITY_DB"] = config["STATE_DIR"] / (config["AUTH_MODE"] + "-identity.sqlite3")
    if config["DATABASE_URL"] and config["DB_POOL_SIZE"]:
        # One pool per WSGI worker. Never preload the application before forking.
        app.extensions["db_pool"] = ConnectionPool(
            config["DATABASE_URL"], min_size=0, max_size=config["DB_POOL_SIZE"],
            timeout=3, max_idle=60, open=True, check=ConnectionPool.check_connection,
            kwargs={"autocommit": True, "connect_timeout": 3, "application_name": "interview-reviewer"},
        )

    @app.teardown_appcontext
    def close(_error):
        database = g.pop("database", None)
        if database:
            database.close()

    @app.cli.command("db-upgrade")
    def db_upgrade():
        upgrade()
        click.echo("Schema is current.")

    if not config["DATABASE_URL"] or config["TESTING"]:
        with app.app_context():
            upgrade()
