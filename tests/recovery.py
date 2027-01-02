"""Exercise backup, restore, migrations and rollback only on synthetic disposable data."""

from io import BytesIO
import json
import os
import secrets
import subprocess
import sys
import time
from urllib.parse import urlsplit
from zipfile import ZipFile

import psycopg
from cryptography.fernet import Fernet
from psycopg import sql

from backend.config import PROJECT_ROOT
from backend.database import db, upgrade
from tests.postgres import isolated_postgres
from tests.rehearsal import Candidate, fixture

PREVIOUS = "a3cfc008db310c7d999c06c0e0c9bb7adfc512ae"
TABLES = (
    "schema_migrations",
    "accounts",
    "sessions",
    "limits",
    "attempts",
    "questions",
    "submissions",
    "grading_jobs",
)


def contents(url):
    with psycopg.connect(url) as conn:
        return {
            name: conn.execute(sql.SQL("SELECT * FROM {} ORDER BY 1,2").format(sql.Identifier(name))).fetchall()
            for name in TABLES
        }


def restore(url, root):
    info = urlsplit(url)
    env = dict(os.environ, PGPASSWORD=info.password)
    args = ["-w", "-h", "127.0.0.1", "-p", str(info.port), "-U", info.username]
    # Tiny synthetic fixture only. Plaintext travels over pipes, and the one-use
    # key never goes on disk. Managed snapshots need independently held keys.
    backup = root / "sample.dump.enc"
    cipher = Fernet(Fernet.generate_key())
    backup.write_bytes(cipher.encrypt(subprocess.check_output(["pg_dump", *args, "-Fc", "postgres"], env=env)))
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("CREATE DATABASE rehearsal_restore")
    start = time.monotonic()
    subprocess.run(
        [
            "pg_restore",
            *args,
            "--no-owner",
            "--no-privileges",
            "--single-transaction",
            "-d",
            "rehearsal_restore",
        ],
        input=cipher.decrypt(backup.read_bytes()),
        env=env,
        check=True,
    )
    return url.rsplit("/", 1)[0] + "/rehearsal_restore", round(time.monotonic() - start, 3)


def rollback(root, url, attempt):
    # Only the reviewed Phase 4 backend, with no .env, roster, history or working-tree changes.
    archive = subprocess.check_output(
        [
            "git",
            "archive",
            "--format=zip",
            PREVIOUS,
            "backend/*.py",
            "backend/migrations/*.sql",
            "backend/questions/*.json",
        ],
        cwd=PROJECT_ROOT,
    )
    with ZipFile(BytesIO(archive)) as files:
        files.extractall(root)
    env = {
        k: os.environ[k] for k in ("SystemRoot", "SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP") if k in os.environ
    }
    env.update(
        DATABASE_URL=url,
        AUTH_MODE="oidc",
        SESSION_SECRET=secrets.token_hex(32),
        OIDC_CLIENT_SECRET="synthetic",
        OIDC_CLIENT_ID="fixture",
        OIDC_ISSUER="https://login.example",
        PUBLIC_ORIGIN="https://practice.example",
    )
    # Read a restored report and retry its first submission using the previous API.
    code = """
import sys
from flask import session
from backend.app import create_app
from backend.identity import sign_in
app = create_app()
client = app.test_client()
origin = app.config["PUBLIC_ORIGIN"]
with app.test_request_context(base_url=origin):
    sign_in("email:c1@example.test", "test|1")
    client.set_cookie(app.config["SESSION_COOKIE_NAME"], app.session_interface.get_signing_serializer(app).dumps(
        dict(session)), domain="practice.example")
    headers = {"X-CSRF-Token": session["csrf"]}
path = "/api/attempts/" + sys.argv[1]
report = client.get(path + "/report", base_url=origin).json["data"]
if report["status"] != "complete" or len(report["answers"]) != 10 or report["score"] != 0:
    raise RuntimeError("Previous report read failed")
qid = client.get(path, base_url=origin).json["data"]["questions"][0]["id"]
retry = client.put(path + "/questions/" + qid + "/submission", base_url=origin, headers=headers,
                   json=dict(requestId="save-0", revision=1, action="answer", answer="Synthetic response 1 0"))
if retry.status_code != 200 or retry.json["data"]["questionId"] != qid:
    raise RuntimeError("Previous receipt retry failed")
"""
    subprocess.run([sys.executable, "-B", "-c", code, attempt], cwd=root, env=env, check=True)


def main():
    with isolated_postgres() as (url, root):
        app = fixture(url, root, 0)
        candidate = Candidate(app, 1)
        password = secrets.token_hex(24)
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE ROLE reviewer_web LOGIN PASSWORD {}").format(sql.Literal(password)))
            admin.execute((PROJECT_ROOT / "deploy/runtime-grants.sql").read_text(encoding="utf8"))
        # The web role must complete the interview without DDL or invitation privileges.
        web = f"postgresql://reviewer_web:{password}@127.0.0.1:{urlsplit(url).port}/postgres"
        app.config["DATABASE_URL"] = web
        candidate.interview(0)
        with app.app_context():
            if db().execute(
                "SELECT has_schema_privilege('public','CREATE'), has_table_privilege('accounts','INSERT')"
            ).fetchone() != (False, False):
                raise RuntimeError("Excess web role privileges")
        before = contents(url)
        restored, seconds = restore(url, root)
        app.config["DATABASE_URL"] = restored
        with app.app_context():
            upgrade()
            upgrade()
        if before != contents(restored):
            raise RuntimeError("Restored rows or migration ledger differ from source")
        with psycopg.connect(restored, autocommit=True) as admin:
            admin.execute((PROJECT_ROOT / "deploy/runtime-grants.sql").read_text(encoding="utf8"))
        rollback(root / "previous", web.rsplit("/", 1)[0] + "/rehearsal_restore", before["attempts"][0][0])
        after = contents(restored)
        if any(before[name] != after[name] for name in TABLES if name != "sessions"):
            raise RuntimeError("Rollback changed durable data")
        print(
            json.dumps(
                dict(
                    restore_seconds=seconds,
                    previous=PREVIOUS,
                    rollback="passed",
                    matched={name: len(rows) for name, rows in before.items()},
                )
            )
        )


if __name__ == "__main__":
    main()
