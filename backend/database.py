"""One connection per request, explicit transactions and ordered SQL migrations."""
from contextlib import contextmanager
import sqlite3
import time

import click
from flask import current_app, g
import psycopg

from .config import BACKEND_DIR


class Database:
    def __init__(self, config):
        url = config["DATABASE_URL"]
        self.postgres = bool(url)
        if self.postgres:
            self.conn = psycopg.connect(url, autocommit=True, connect_timeout=5)
        else:
            self.conn = sqlite3.connect(config["IDENTITY_DB"], isolation_level=None, timeout=10)
            self.conn.execute("PRAGMA foreign_keys = ON")

    def execute(self, sql, params=()):
        # Shared SQL files and statements use qmark placeholders exclusively.
        return self.conn.execute(sql.replace("?", "%s") if self.postgres else sql, params)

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
        g.database = Database(current_app.config)
    return g.database


def upgrade():
    """Run each version once, under one transactional migration lock."""
    with db().transaction() as conn:
        if conn.postgres:
            conn.execute("SELECT pg_advisory_xact_lock(42173002)")
        conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                        version TEXT PRIMARY KEY, applied_at BIGINT NOT NULL)""")
        versions = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
        files = sorted((BACKEND_DIR / "migrations").glob("*.sql"))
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

    @app.teardown_appcontext
    def close(_error):
        database = g.pop("database", None)
        if database:
            database.conn.close()

    @app.cli.command("db-upgrade")
    def db_upgrade():
        upgrade()
        click.echo("Schema is current.")

    if not config["DATABASE_URL"] or config["TESTING"]:
        with app.app_context():
            upgrade()
