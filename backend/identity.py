"""Server-side session revocation, invitation records and bounded rate windows."""
import hashlib
import secrets
import sqlite3
import time
from datetime import datetime
from uuid import uuid4

import click
from authlib.integrations.flask_client import OAuth
from flask import current_app, g, redirect, request, session

from .api import ApiError, body, field, reply
from .roster import matches


def db():
    if "identity_db" not in g:
        g.identity_db = sqlite3.connect(current_app.config["IDENTITY_DB"], timeout=5)
    return g.identity_db


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def limit(bucket, key, maximum, seconds=60):
    now = int(time.time())
    with db() as conn:
        conn.execute("DELETE FROM limits WHERE expires <= ?", (now,))
        count = conn.execute("""
            INSERT INTO limits VALUES (?, ?, 1, ?)
            ON CONFLICT(bucket, key_hash) DO UPDATE SET hits = hits + 1
            RETURNING hits
        """, (bucket, digest(key), now + seconds)).fetchone()[0]
    if count > maximum:
        raise ApiError(429, "rate_limited", "Too many requests. Please try again later.")


def revoke():
    if "sid" in session:
        with db() as conn:
            conn.execute("DELETE FROM sessions WHERE sid = ?", (digest(session["sid"]),))
    session.clear()


def sign_in(identity, subject):
    """Bind a verified invitation to one immutable provider subject on first use."""
    revoke()
    sid = secrets.token_urlsafe(32)
    now = int(time.time())
    with db() as conn:
        conn.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
        if current_app.config["AUTH_MODE"] == "local":
            conn.execute("INSERT OR IGNORE INTO accounts VALUES (?, ?, ?, 1)",
                         (uuid4().hex, identity, subject))
        conn.execute("UPDATE OR IGNORE accounts SET subject = ? WHERE identity = ? AND subject IS NULL AND active = 1",
                     (subject, identity))
        row = conn.execute("SELECT id FROM accounts WHERE identity = ? AND subject = ? AND active = 1",
                           (identity, subject)).fetchone()
        if not row:
            raise ApiError(403, "not_invited", "Account unavailable. Contact your administrator.")
        expires = now + int(current_app.permanent_session_lifetime.total_seconds())
        conn.execute("INSERT INTO sessions VALUES (?, ?, ?)", (digest(sid), row[0], expires))
    session.update(sid=sid, csrf=secrets.token_urlsafe(32))
    g.owner = row[0]


def session_data():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return {"authenticated": bool(g.owner), "candidateId": g.owner,
            "csrfToken": session["csrf"], "mode": current_app.config["AUTH_MODE"]}


def guard():
    cfg = current_app.config
    if cfg["AUTH_MODE"] == "local" and (
        request.remote_addr not in {"127.0.0.1", "::1"} or
        any(h in request.headers for h in ("Forwarded", "X-Forwarded-For", "X-Real-IP"))
    ):
        raise ApiError(403, "local_only", "Local mode requires a direct loopback connection.")

    g.owner = None
    if not request.path.startswith("/api/"):
        return
    if request.endpoint is None:
        return
    if "sid" in session:
        row = db().execute("""
            SELECT a.id FROM accounts a JOIN sessions s ON s.owner = a.id
            WHERE s.sid = ? AND s.expires > ? AND a.active = 1
        """, (digest(session["sid"]), int(time.time()))).fetchone()
        if row:
            g.owner = row[0]
        else:
            session.clear()

    if request.endpoint not in {"current_session", "login"} and not g.owner:
        raise ApiError(401, "login_required", "Please sign in again.")
    if request.args:
        raise ApiError(400, "unexpected_query", "Query parameters are not accepted.")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        token = request.headers.get("X-CSRF-Token", "")
        if not token.isascii() or not token or not secrets.compare_digest(token, session.get("csrf", "")):
            raise ApiError(403, "csrf_failed", "Your session changed. Reload and try again.")
        if request.endpoint != "parse_resume":
            request.max_content_length = 64 * 1024
        if request.endpoint in {"parse_resume", "generate", "evaluate"}:
            limit("provider_ip", request.remote_addr, 120)
            limit("provider_user", g.owner, 30)
        if request.endpoint == "parse_resume":
            limit("uploads", g.owner, 5)


def install_identity(app):
    cfg = app.config
    cfg["IDENTITY_DB"] = cfg["STATE_DIR"] / (cfg["AUTH_MODE"] + "-identity.sqlite3")

    @app.teardown_appcontext
    def close(_error):
        conn = g.pop("identity_db", None)
        if conn:
            conn.close()

    with app.app_context():
        db().executescript("""
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY, identity TEXT UNIQUE NOT NULL,
                subject TEXT UNIQUE, active INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                sid TEXT PRIMARY KEY, owner TEXT NOT NULL, expires INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS limits (
                bucket TEXT, key_hash TEXT, hits INTEGER, expires INTEGER,
                PRIMARY KEY(bucket, key_hash)
            );
            CREATE INDEX IF NOT EXISTS limit_expiry ON limits(expires);
        """)
    app.before_request(guard)

    @app.cli.command("candidate")
    @click.argument("action", type=click.Choice(["invite", "disable", "enable"]))
    @click.argument("identifier")
    def candidate(action, identifier):
        """Manage hosted email invitations or disable/enable a local enrollment."""
        identifier = identifier.strip()
        if cfg["AUTH_MODE"] == "oidc":
            if identifier.count("@") != 1 or not all(identifier.split("@")):
                raise click.ClickException("Supply an invited email address.")
            key = "email:" + identifier.casefold()
        else:
            key = "local:" + identifier
        with db() as conn:
            if action == "invite":
                if cfg["AUTH_MODE"] != "oidc":
                    raise click.ClickException("Invitations require hosted mode.")
                conn.execute("INSERT OR IGNORE INTO accounts VALUES (?, ?, NULL, 1)", (uuid4().hex, key))
            else:
                if not conn.execute("UPDATE accounts SET active = ? WHERE identity = ?",
                                    (action == "enable", key)).rowcount:
                    raise click.ClickException("No matching account.")
                if action == "disable":
                    conn.execute("DELETE FROM sessions WHERE owner IN (SELECT id FROM accounts WHERE identity = ?)",
                                 (key,))
        click.echo("Account operation complete.")

    @app.get("/api/session")
    def current_session():
        return reply(session_data())

    @app.post("/api/logout")
    def logout():
        body()
        revoke()
        return reply(message="Signed out.")

    @app.post("/api/login")
    def login():
        limit("login_ip", request.remote_addr, 20, 300)
        if cfg["AUTH_MODE"] == "oidc":
            body()
            revoke()
            session["started"] = int(time.time())
            try:
                response = provider.authorize_redirect(cfg["PUBLIC_ORIGIN"] + "/auth/callback")
            except Exception:
                raise ApiError(502, "provider_error", "Sign-in service unavailable.") from None
            return reply({"redirect": response.location})

        data = body("enrollment", "dob")
        enrollment = field(data.get("enrollment"), "enrollment", 64)
        dob = field(data.get("dob"), "date of birth", 8)
        limit("login_account", enrollment, 5, 300)
        try:
            if len(dob) != 8 or not dob.isascii() or not dob.isdigit():
                raise ValueError
            date = datetime.strptime(dob, "%d%m%Y").date()
        except ValueError:
            raise ApiError(400, "invalid_dob", "Enter a valid date in DDMMYYYY format.") from None
        if not matches(cfg["ROSTER"], enrollment, date):
            raise ApiError(401, "invalid_credentials", "Invalid enrollment number or date of birth.")
        sign_in("local:" + enrollment, "local:" + enrollment)
        return reply(session_data(), "Login successful.")

    if cfg["AUTH_MODE"] == "oidc":
        issuer = cfg["OIDC_ISSUER"]
        provider = OAuth(app).register(
            name="institution",
            client_id=cfg["OIDC_CLIENT_ID"], client_secret=cfg["OIDC_CLIENT_SECRET"],
            server_metadata_url=issuer.rstrip("/") + "/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email", "code_challenge_method": "S256", "default_timeout": 10},
        )
        app.extensions["institution"] = provider

        @app.get("/auth/callback")
        def callback():
            limit("callback_ip", request.remote_addr, 20, 300)
            try:
                if time.time() - session.pop("started", 0) > 300:
                    raise ValueError
                claims = provider.authorize_access_token()["userinfo"]
                email = field(claims.get("email"), "email", 254).casefold()
                subject = field(claims.get("sub"), "subject", 255)
                if claims.get("iss") != issuer or claims.get("email_verified") is not True:
                    raise ValueError
            except Exception:
                session.clear()
                return redirect("/login.html?error=signin")
            limit("oidc_account", email, 5, 300)
            try:
                sign_in("email:" + email, issuer + "|" + subject)
            except ApiError:
                return redirect("/login.html?error=signin")
            return redirect("/selection.html")
