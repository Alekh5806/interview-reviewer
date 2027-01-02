"""Aggregate operational data. No request bodies, URLs, account details or answer IDs."""

from contextlib import contextmanager
import json
import logging
import sqlite3
import time

import click
from flask import current_app, g, has_app_context, request
import psycopg

from .api import ApiError, reply
from .database import db, migrations

events = logging.getLogger("reviewer.events")
events.propagate = False
events.setLevel(logging.INFO)
if not events.handlers:
    events.addHandler(logging.StreamHandler())


def emit(event, **values):
    if has_app_context() and current_app.config["OPS_LOG"]:
        events.info(
            json.dumps(
                dict(
                    event=event,
                    environment=current_app.config["APP_ENV"],
                    request_id=g.get("request_id"),
                    timestamp=int(time.time()),
                    **values,
                ),
                separators=(",", ":"),
            )
        )


def reserve_call(usage):
    """Reserve one hosted Gemini attempt across processes, including retries and CLI workers."""
    if not has_app_context() or current_app.config["APP_ENV"] == "development":
        return True
    limit = current_app.config["GEMINI_DAILY_CALL_LIMIT"]
    if limit <= 0:
        return False
    day = int(time.time()) // 86400
    with db().transaction() as conn:
        row = conn.execute(
            """INSERT INTO limits (bucket, key_hash, hits, expires) VALUES ('gemini_daily', ?, 1, ?)
               ON CONFLICT(bucket, key_hash) DO UPDATE SET hits = limits.hits + 1
               WHERE limits.hits < ? RETURNING hits""",
            (str(day), (day + 1) * 86400, limit),
        ).fetchone()
    usage["daily_limit"] = limit
    usage["daily_remaining"] = limit - row[0] if row else 0
    return row is not None


@contextmanager
def provider_call(operation):
    """One logical request, including retries, even when running the grading CLI."""
    start = time.monotonic()
    usage = dict(calls=0, timeouts=0)
    outcome = "ok"
    try:
        yield usage
    except Exception as exc:
        reason = str(exc)
        outcome = (
            reason
            if reason
            in {
                "timeout",
                "connection",
                "quota",
                "daily_limit",
                "service_busy",
                "blocked",
                "access_denied",
                "model_unavailable",
                "not_configured",
                "incomplete",
                "response_limit",
                "invalid_response",
            }
            else "error"
        )
        raise
    finally:
        emit(
            "provider",
            operation=operation,
            outcome=outcome,
            elapsed_ms=round((time.monotonic() - start) * 1000, 2),
            **usage,
        )


def snapshot():
    """An operator-only consistent view. Ignore expired interviews awaiting deletion."""
    now = int(time.time())
    with db().transaction(write=False) as conn:
        attempts = dict(
            conn.execute(
                """
            SELECT state, COUNT(*) FROM attempts WHERE expires_at > ? GROUP BY state
        """,
                (now,),
            ).fetchall()
        )
        sources = dict(
            conn.execute(
                """
            SELECT question_source, COUNT(*) FROM attempts WHERE expires_at > ? GROUP BY question_source
        """,
                (now,),
            ).fetchall()
        )
        ai_completed = conn.execute(
            """SELECT COUNT(*) FROM attempts WHERE state = 'complete'
               AND question_source = 'gemini' AND updated_at >= ? AND expires_at > ?""",
            (now - 3600, now),
        ).fetchone()[0]
        daily = conn.execute(
            "SELECT hits FROM limits WHERE bucket = 'gemini_daily' AND key_hash = ?", (str(now // 86400),)
        ).fetchone()
        backlog = conn.execute(
            """
            SELECT j.status, COUNT(*), MIN(a.submitted_at)
            FROM grading_jobs j JOIN submissions s ON s.question_id = j.question_id
            JOIN attempts a ON a.id = s.attempt_id
            WHERE a.expires_at > ? AND a.submitted_at IS NOT NULL AND j.status IN ('pending', 'failed')
            GROUP BY j.status
        """,
            (now,),
        ).fetchall()
    jobs = {name: dict(count=count, oldest_seconds=max(0, now - oldest)) for name, count, oldest in backlog}
    summary = dict(
        attempts=attempts,
        sources=sources,
        grading=jobs,
        ai_completed_last_hour=ai_completed,
        unfinished=sum(attempts.get(state, 0) for state in ("setup", "active")),
    )
    if current_app.config["APP_ENV"] != "development":
        summary["gemini_daily"] = dict(
            limit=current_app.config["GEMINI_DAILY_CALL_LIMIT"], used=daily[0] if daily else 0
        )
    return summary


def install_operations(app):
    versions = {path.stem for path in migrations()}
    if not versions:
        raise RuntimeError("Release is missing database migrations.")

    @app.before_request
    def begin():
        g.started = time.monotonic()

    @app.after_request
    def record(response):
        if app.config["OPS_LOG"]:
            database = g.get("database")
            emit(
                "http",
                endpoint=request.endpoint or "unmatched",
                status=response.status_code,
                error=g.get("error_code"),
                source=g.get("source"),
                elapsed_ms=round((time.monotonic() - g.get("started", time.monotonic())) * 1000, 2),
                queries=database.queries if database else 0,
                sql_ms=round(database.query_seconds * 1000, 2) if database else 0,
            )
        return response

    @app.get("/health/live")
    def live():
        return reply({"live": True})

    @app.get("/health/ready")
    def ready():
        try:
            with db().transaction(write=False) as conn:
                if conn.postgres:
                    conn.execute("SET LOCAL statement_timeout = '1500ms'")
                applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
                # A migration table alone is insufficient after a partial restore.
                conn.execute("""SELECT a.state, q.rubric, s.received_at, j.result, u.active, l.hits, t.expires
                                FROM attempts a, questions q, submissions s, grading_jobs j,
                                     accounts u, limits l, sessions t WHERE 1=0""")
            if applied == versions:
                return reply({"ready": True})
        except (psycopg.Error, sqlite3.Error, ApiError):
            pass
        return reply({"ready": False}, "Not ready.", 503, "not_ready")

    @app.cli.command("ops-status")
    def status():
        """Print aggregate interview and grading counts. No candidate details."""
        click.echo(json.dumps(snapshot(), sort_keys=True))
