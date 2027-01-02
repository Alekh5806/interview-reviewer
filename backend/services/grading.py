"""Lease one persisted answer at a time. Never hold a transaction across a provider call."""
import json
import time
from uuid import uuid4

import click
from flask import current_app, g

from ..agent import ProviderError
from ..api import body, reply
from ..attempts import owned, reconcile_grading
from ..database import db
from ..evaluator import evaluate

LEASE_SECONDS = 75
MAX_TRIES = 3


def claim(attempt_id=None, owner=None):
    stamp = int(time.time())
    with db().transaction() as conn:
        where = ""
        params = [stamp, stamp]
        if owner is not None:
            where = " AND a.id = ? AND a.owner = ?"
            params.extend((attempt_id, owner))
        lock = " FOR UPDATE OF a, j SKIP LOCKED" if conn.postgres else ""
        row = conn.execute("""
            SELECT a.id, q.id, q.prompt, q.reference_answer, q.rubric, s.answer, j.tries, a.use_ai
            FROM grading_jobs j JOIN submissions s ON s.question_id = j.question_id
            JOIN questions q ON q.id = s.question_id JOIN attempts a ON a.id = s.attempt_id
            WHERE a.submitted_at IS NOT NULL AND a.expires_at > ? AND j.status = 'pending'
            AND (j.lease_until IS NULL OR j.lease_until <= ?)
        """ + where + " ORDER BY a.submitted_at, q.position LIMIT 1" + lock, tuple(params)).fetchone()
        if not row:
            return None
        token = uuid4().hex
        conn.execute("UPDATE grading_jobs SET lease = ?, lease_until = ?, tries = tries + 1 WHERE question_id = ?",
                     (token, stamp + LEASE_SECONDS, row[1]))
    return token, row


def process_one(attempt_id=None, owner=None):
    job = claim(attempt_id, owner)
    if not job:
        return False
    token, (aid, qid, prompt, reference, raw, answer, tries, use_ai) = job
    error = result = None
    try:
        if tries >= MAX_TRIES or not raw:
            raise ProviderError("ungradable")
        rubric = json.loads(raw)
        if rubric["mode"] == "open" and not use_ai:
            raise ProviderError("ungradable")
        result = evaluate(current_app.extensions["interviewer"], prompt, reference, rubric, answer)
    except ProviderError as exc:
        error = str(exc)
    except Exception as exc:
        current_app.logger.error("Grading unavailable (%s)", type(exc).__name__)
        error = "unavailable"

    with db().transaction() as conn:
        lock = " FOR UPDATE" if conn.postgres else ""
        if not conn.execute("SELECT id FROM attempts WHERE id = ? AND expires_at > ?" + lock,
                            (aid, int(time.time()))).fetchone():
            return True  # Deleted or expired during the provider request.
        # A shared daily cap can delay a grade until tomorrow. Keep the candidate's retries.
        used = tries if error == "daily_limit" else tries + 1
        saved = conn.execute("""
            UPDATE grading_jobs SET status = ?, result = ?, error_code = ?, tries = ?, lease = NULL, lease_until = NULL
            WHERE question_id = ? AND lease = ? AND status = 'pending'
        """, ("failed" if error else "complete", json.dumps(result) if result else None, error, used, qid, token))
        if saved.rowcount:
            reconcile_grading(conn, aid)
    return True


def install_grading(app):
    @app.post("/api/attempts/<aid>/grade")
    def grade_attempt(aid):
        body()
        attempt = owned(db(), aid)
        if not attempt.submitted:
            return reply({"processed": False})
        processed = process_one(aid, g.owner)
        return reply({"processed": processed})

    @app.post("/api/attempts/<aid>/retry-grading")
    def retry_grading(aid):
        body()
        with db().transaction() as conn:
            attempt = owned(conn, aid, lock=True)
            count = 0
            if attempt.submitted:
                count = conn.execute("""
                    UPDATE grading_jobs SET status = 'pending', error_code = NULL
                    WHERE status = 'failed' AND tries < ? AND error_code NOT IN ('legacy', 'ungradable')
                    AND question_id IN (SELECT id FROM questions WHERE attempt_id = ? AND rubric IS NOT NULL)
                """, (MAX_TRIES, aid)).rowcount
                reconcile_grading(conn, aid)
        return reply({"queued": count})

    @app.cli.command("grade-pending")
    @click.option("--limit", type=click.IntRange(1, 500), default=50)
    def grade_pending(limit):
        """Process a bounded batch for submitted, unexpired attempts."""
        count = 0
        while count < limit and process_one():
            count += 1
        click.echo(f"Processed {count} jobs.")
