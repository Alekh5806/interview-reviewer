"""Candidate-owned interview lifecycle. All writes serialize on the parent attempt."""
import json
import time
from typing import NamedTuple
from uuid import uuid4

import click
from flask import current_app, g, request

from .agent import ProviderError
from .api import ApiError, body, field, reply
from .services.profile import read_receipt
from .database import db
from .evaluator import build_report


class Attempt(NamedTuple):
    id: str
    skills: str
    persona: str
    state: str
    created: int
    submitted: int | None
    expires: int
    use_ai: int
    source: str


COLUMNS = "id, skills, persona, state, created_at, submitted_at, expires_at, use_ai, question_source"


def now():
    return int(time.time())


def conflict(message="This interview changed. Reload to resume."):
    raise ApiError(409, "attempt_conflict", message)


def owned(conn, attempt_id, *, lock=False):
    suffix = " FOR UPDATE" if lock and conn.postgres else ""
    row = conn.execute(
        f"SELECT {COLUMNS} FROM attempts WHERE id = ? AND owner = ? AND expires_at > ?" + suffix,
        (attempt_id, g.owner, now()),
    ).fetchone()
    if row is None:
        raise ApiError(404, "attempt_not_found", "Interview not found or expired.")
    return Attempt(*row)


def summary(attempt):
    return dict(id=attempt.id, skills=json.loads(attempt.skills), persona=attempt.persona,
                status=attempt.state, createdAt=attempt.created, submittedAt=attempt.submitted,
                expiresAt=attempt.expires, useAI=bool(attempt.use_ai), questionSource=attempt.source)


def snapshot(conn, attempt):
    if attempt.state == "setup":
        return dict(summary(attempt), questions=[])
    items = conn.execute("""
        SELECT q.id, q.position, q.prompt, q.kind, q.draft, q.revision, s.action, q.rubric
        FROM questions q LEFT JOIN submissions s ON s.question_id = q.id
        WHERE q.attempt_id = ? ORDER BY q.position
    """, (attempt.id,)).fetchall()
    questions = [dict(id=qid, position=pos, question=prompt, type=kind, draft=draft,
                      revision=revision, action=action,
                      **{k: v for k, v in json.loads(raw or "{}").items()
                         if k in ("maximum", "difficulty", "topic", "mode")})
                 for qid, pos, prompt, kind, draft, revision, action, raw in items]
    return dict(summary(attempt), questions=questions)


# Only these vetted categories can appear in logs and API responses.
GENERATION_ERRORS = {
    "not_configured": "Gemini is not configured. Ask the administrator to set up AI access.",
    "quota": "Gemini reached a rate or quota limit. Wait for the limit to reset before retrying.",
    "daily_limit": "AI practice has reached its daily limit. Choose local practice or try after midnight UTC.",
    "access_denied": "Gemini denied access. Ask the administrator to check the API key and permissions.",
    "model_unavailable": "Gemini could not find the configured model. Ask the administrator to check the model name.",
    "provider_rejected": "Gemini rejected the request. Ask the administrator to check the model and request settings.",
    "timeout": "Gemini took too long to respond. Retry when the service is available.",
    "connection": "The server could not connect to Gemini. Check the server connection and retry.",
    "service_busy": "Gemini is temporarily unavailable. Try again later.",
    "blocked": "Gemini blocked this request. Review your resume for sensitive content before trying again.",
    "response_limit": "Gemini reached its response limit. Retry to request a new set of questions.",
    "incomplete": "Gemini stopped before finishing the questions. Retry to request a new set.",
    "invalid_response": "Gemini returned an unreadable response. Retry to request a new set.",
    "invalid_code": "Gemini returned an incomplete code sample. Retry for a new question set.",
    "invalid_sections": "Gemini returned an incomplete set of questions. Retry to request all ten.",
    "invalid_topic": "Gemini used a topic outside the requested section. Retry for a new set.",
    "missing_projects": "Gemini missed the required project details. Review the Projects section and retry.",
    "missing_language": "Gemini missed your programming languages. Review the extracted languages and retry.",
    "invalid_interview": "Gemini returned duplicate or invalid questions or grading criteria. Retry for a new set.",
    "unavailable": "AI interview generation is unavailable. Check with the administrator before retrying.",
}


def generate_set(attempt, profile=None):
    agent = current_app.extensions["interviewer"]
    if profile and attempt.use_ai:
        try:
            items, source = agent.from_resume(profile)
        except ProviderError as exc:
            reason = str(exc) if str(exc) in GENERATION_ERRORS else "unavailable"
            current_app.logger.warning("request=%s generation_failed reason=%s", g.request_id, reason)
            raise ApiError(503, "generation_" + reason, GENERATION_ERRORS[reason]) from None
    else:
        items, source = agent.generate_interview(json.loads(attempt.skills), attempt.persona, use_ai=bool(attempt.use_ai))
        if profile and source == "general":
            raise ApiError(422, "unsupported_topics", "Local practice requires Python, SQL, Java or data structures.")
    g.source = source
    rows = [(uuid4().hex, attempt.id, pos, item["question"], item["answer"],
             item["type"], json.dumps(item["rubric"])) for pos, item in enumerate(items, 1)]
    return rows, source


def store_questions(conn, rows):
    for row in rows:
        conn.execute("""INSERT INTO questions(id, attempt_id, position, prompt, reference_answer, kind, rubric)
                        VALUES (?, ?, ?, ?, ?, ?, ?)""", row)


def current_question(conn, attempt, qid, revision):
    if attempt.state != "active":
        conflict()
    row = conn.execute("""
        SELECT q.id, q.revision, q.draft FROM questions q
        LEFT JOIN submissions s ON q.id = s.question_id
        WHERE q.attempt_id = ? AND s.question_id IS NULL ORDER BY q.position LIMIT 1
    """, (attempt.id,)).fetchone()
    if not row or row[0] != qid:
        conflict("This question is no longer current. Reload to resume.")
    if type(revision) is not int or revision < 0:
        raise ApiError(400, "invalid_revision", "A draft revision is required.")
    return row[1], row[2]


def queue_grading(conn, qid):
    conn.execute("INSERT INTO grading_jobs(question_id, status) VALUES (?, 'pending')", (qid,))


def reconcile_grading(conn, attempt_id):
    """Called at submission and by the grader with the attempt lock held."""
    states = {r[0] for r in conn.execute("""
        SELECT j.status FROM grading_jobs j JOIN submissions s ON j.question_id = s.question_id
        WHERE s.attempt_id = ?
    """, (attempt_id,))}
    status = "complete"
    if "failed" in states:
        status = "grading_failed"
    elif "pending" in states:
        status = "awaiting_evaluation"
    conn.execute("""UPDATE attempts SET state = ?, updated_at = ? WHERE id = ?
                    AND state IN ('submitted', 'awaiting_evaluation', 'grading_failed')""",
                 (status, now(), attempt_id))


def record(conn, attempt, qid, data):
    action = data.get("action")
    key = field(data.get("requestId"), "request ID", 80)
    if action == "answer":
        answer = data.get("answer")
        field(answer, "answer", 10000)  # Preserve code indentation and line breaks.
    elif action == "skip" and "answer" not in data:
        answer = None
    else:
        raise ApiError(400, "invalid_action", "Submit an answer or explicitly skip.")
    previous = conn.execute("""
        SELECT question_id, request_id, action, answer, received_at FROM submissions
        WHERE attempt_id = ? AND (question_id = ? OR request_id = ?)
    """, (attempt.id, qid, key)).fetchall()
    if previous:
        if len(previous) != 1 or previous[0][:4] != (qid, key, action, answer):
            conflict("A different submission was already saved. Reload to resume.")
        return previous[0][4]

    version, _ = current_question(conn, attempt, qid, data.get("revision"))
    if version != data["revision"]:
        conflict("A newer draft exists. Reload before submitting.")
    received = now()
    conn.execute("""INSERT INTO submissions(question_id, attempt_id, request_id, action, answer, received_at)
                    VALUES (?, ?, ?, ?, ?, ?)""", (qid, attempt.id, key, action, answer, received))
    if action == "answer":
        queue_grading(conn, qid)
    conn.execute("UPDATE questions SET draft = '' WHERE id = ?", (qid,))
    remaining = conn.execute("""
        SELECT 1 FROM questions q WHERE q.attempt_id = ?
        AND NOT EXISTS (SELECT 1 FROM submissions s WHERE s.question_id = q.id) LIMIT 1
    """, (attempt.id,)).fetchone()
    if remaining:
        conn.execute("UPDATE attempts SET updated_at = ? WHERE id = ?", (received, attempt.id))
    else:
        conn.execute("UPDATE attempts SET state = 'submitted', submitted_at = ? WHERE id = ?",
                     (received, attempt.id))
        reconcile_grading(conn, attempt.id)
    return received


def install_attempts(app):
    @app.post("/api/attempts")
    def create_attempt():
        data = body("resumeToken", "useAI")
        key, profile = read_receipt(data.get("resumeToken"))
        use_ai = data.get("useAI")
        if type(use_ai) is not bool:
            raise ApiError(400, "invalid_consent", "Confirm your interview mode.")
        skills = json.dumps(profile["topics"])
        stamp = now()
        expiry = stamp + app.config["RETENTION_DAYS"] * 86400

        def existing(conn):
            row = conn.execute(f"SELECT {COLUMNS} FROM attempts WHERE owner = ? AND creation_key = ?",
                               (g.owner, key)).fetchone()
            if not row:
                return None
            result = Attempt(*row)
            if result.expires <= now() or result.use_ai != use_ai:
                conflict("Upload your résumé again to start a different interview.")
            return result

        prior = existing(db())
        if prior:
            return reply(summary(prior))
        attempt = Attempt(uuid4().hex, skills, "Formal", "setup", stamp, None, expiry, int(use_ai), "legacy")
        # Generate outside the write transaction. Only questions persist, never the source excerpts.
        rows, source = generate_set(attempt, profile)
        with db().transaction() as conn:
            saved = conn.execute("""
                INSERT INTO attempts(id, owner, creation_key, skills, persona, state, created_at, updated_at,
                                     expires_at, use_ai, question_source)
                VALUES (?, ?, ?, ?, 'Formal', 'setup', ?, ?, ?, ?, ?) ON CONFLICT(owner, creation_key) DO NOTHING
            """, (attempt.id, g.owner, key, skills, stamp, stamp, expiry, int(use_ai), source))
            if saved.rowcount:
                store_questions(conn, rows)
            result = existing(conn)
        return reply(summary(result))

    @app.get("/api/attempts")
    def list_attempts():
        page = request.args.get("page", "1")
        if (request.args.keys() - {"page"} or len(request.args.getlist("page")) > 1
                or not page.isascii() or not page.isdigit() or len(page) > 6 or int(page) < 1):
            raise ApiError(400, "invalid_page", "Invalid history page.")
        rows = db().execute(f"""
            SELECT {COLUMNS} FROM attempts WHERE owner = ? AND expires_at > ?
            ORDER BY created_at DESC, id DESC LIMIT 11 OFFSET ?
        """, (g.owner, now(), (int(page) - 1) * 10)).fetchall()
        return reply({"items": [summary(Attempt(*r)) for r in rows[:10]], "hasMore": len(rows) > 10})

    @app.get("/api/attempts/<aid>")
    def get_attempt(aid):
        with db().transaction(write=False) as conn:
            return reply(snapshot(conn, owned(conn, aid)))

    @app.post("/api/attempts/<aid>/start")
    def start_attempt(aid):
        body()
        existing = owned(db(), aid)
        # Keep the external provider outside the transaction. Concurrent starts reuse the winner.
        legacy = existing.state == "setup" and existing.source == "legacy"
        rows, source = generate_set(existing) if legacy else ([], existing.source)
        with db().transaction() as conn:
            attempt = owned(conn, aid, lock=True)
            if attempt.state == "setup":
                store_questions(conn, rows)
                conn.execute("UPDATE attempts SET state = 'active', updated_at = ?, question_source = ? WHERE id = ?",
                             (now(), source, aid))
            elif attempt.state != "active":
                conflict()
            result = snapshot(conn, owned(conn, aid))
        return reply(result)

    @app.put("/api/attempts/<aid>/questions/<qid>/draft")
    def save_draft(aid, qid):
        data = body("text", "revision")
        text = data.get("text")
        field(text, "draft", 10000, allow_empty=True)
        with db().transaction() as conn:
            attempt = owned(conn, aid, lock=True)
            version, saved = current_question(conn, attempt, qid, data.get("revision"))
            if saved != text:
                if data["revision"] != version:
                    conflict("A newer draft exists. Copy your text and reload.")
                version += 1
                conn.execute("UPDATE questions SET draft = ?, revision = ? WHERE id = ?", (text, version, qid))
                conn.execute("UPDATE attempts SET updated_at = ? WHERE id = ?", (now(), aid))
        return reply({"revision": version})

    @app.put("/api/attempts/<aid>/questions/<qid>/submission")
    def submit(aid, qid):
        data = body("requestId", "revision", "action", "answer")
        with db().transaction() as conn:
            received = record(conn, owned(conn, aid, lock=True), qid, data)
        return reply({"questionId": qid, "requestId": data["requestId"], "receivedAt": received},
                     "Submission saved.")

    @app.get("/api/attempts/<aid>/report")
    def report(aid):
        with db().transaction(write=False) as conn:
            attempt = owned(conn, aid)
            if attempt.submitted is None:
                conflict("Finish this interview before opening the report.")
            rows = conn.execute("""
                SELECT q.prompt, q.reference_answer, s.action, s.answer, j.status, q.rubric, j.result, j.error_code, j.tries
                FROM questions q JOIN submissions s ON s.question_id = q.id
                LEFT JOIN grading_jobs j ON j.question_id = q.id
                WHERE q.attempt_id = ? ORDER BY q.position
            """, (aid,)).fetchall()
        entries = [(q, ref, action, answer, state, json.loads(rubric) if rubric else None,
                    json.loads(result) if result else None, error, tries)
                   for q, ref, action, answer, state, rubric, result, error, tries in rows]
        return reply(dict(summary(attempt), **build_report(entries)))

    @app.post("/api/attempts/<aid>/abandon")
    def abandon(aid):
        body()
        with db().transaction() as conn:
            attempt = owned(conn, aid, lock=True)
            if attempt.state not in ("setup", "active"):
                conflict()
            conn.execute("UPDATE attempts SET state = 'abandoned', updated_at = ? WHERE id = ?", (now(), aid))
        return reply(message="Interview ended.")

    @app.delete("/api/attempts/<aid>")
    def delete_attempt(aid):
        if body("confirm").get("confirm") != aid:
            raise ApiError(400, "confirmation_required", "Confirm which interview to delete.")
        with db().transaction() as conn:
            owned(conn, aid, lock=True)
            conn.execute("DELETE FROM attempts WHERE id = ? AND owner = ?", (aid, g.owner))
        return reply(message="Interview deleted.")

    @app.cli.command("purge-expired")
    @click.option("--apply", is_flag=True, help="Permanently remove expired attempts and their child records.")
    def purge_expired(apply):
        with db().transaction(write=apply) as conn:
            cutoff = now()
            if apply:
                count = conn.execute("DELETE FROM attempts WHERE expires_at <= ?", (cutoff,)).rowcount
            else:
                count = conn.execute("SELECT count(*) FROM attempts WHERE expires_at <= ?", (cutoff,)).fetchone()[0]
        click.echo(f"{'Deleted' if apply else 'Expired'} attempts: {count}")
