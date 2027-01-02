"""Offline restart and rollback exercise, using only the temporary cluster in tests.release."""

from contextlib import contextmanager
from http.client import HTTPConnection
from io import BytesIO
import json
import secrets
import subprocess
import sys
import time
from urllib.parse import quote, urlsplit
from zipfile import ZipFile

import psycopg
from psycopg import sql

from backend.config import PROJECT_ROOT
from tests.rehearsal import Candidate, fixture

BASELINE = "661bc22ec4681220d3316449a19a4e4f0b91f3de"


@contextmanager
def source_server(root, env):
    code = """
from backend.app import create_app
from werkzeug.serving import make_server
server = make_server('127.0.0.1', 0, create_app())
print(server.server_port, flush=True)
server.serve_forever()
"""
    with subprocess.Popen(
        [sys.executable, "-B", "-c", code],
        cwd=root,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as server:
        try:
            port = server.stdout.readline()
            if not port:
                raise RuntimeError("Local release worker failed to start")
            yield int(port)
        finally:
            server.terminate()
            server.wait(timeout=10)


def previous_source(root):
    previous = root / "baseline"
    archive = subprocess.check_output(
        [
            "git",
            "archive",
            "--format=zip",
            BASELINE,
            "backend/*.py",
            "backend/migrations/*.sql",
            "backend/questions/*.json",
        ],
        cwd=PROJECT_ROOT,
    )
    with ZipFile(BytesIO(archive)) as files:
        files.extractall(previous)
    return previous


def verify_continuity(env, cert, root, container=None, image=None, previous_image=None):
    # Use the temporary owner's URL only to seed a synthetic session and apply runtime grants.
    info = urlsplit(env["DATABASE_URL"])
    if info.hostname != "127.0.0.1" or info.username != "reviewer_test":
        raise RuntimeError("Expected the isolated local test cluster")
    params = "?sslmode=verify-full&sslrootcert=" + quote(cert.as_posix())
    owner_url = env["DATABASE_URL"].split("?")[0] + params
    app = fixture(owner_url, root, 0)
    app.secret_key = env["SESSION_SECRET"]
    candidate = Candidate(app, 1)
    password = secrets.token_hex(24)
    with psycopg.connect(owner_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE reviewer_web LOGIN PASSWORD {}").format(sql.Literal(password)))
        admin.execute((PROJECT_ROOT / "deploy/runtime-grants.sql").read_text(encoding="utf8"))
    web_url = f"postgresql://reviewer_web:{password}@127.0.0.1:{info.port}/postgres"
    app.config["DATABASE_URL"] = web_url + params
    token = candidate.upload("pdf")
    service = dict(env, DATABASE_URL=web_url + "?" + info.query)
    cookie = candidate.client.get_cookie("__Host-reviewer", domain="practice.example")
    headers = {
        **candidate.headers,
        "Host": "practice.example",
        "X-Forwarded-Proto": "https",
        "Cookie": f"{cookie.key}={cookie.value}",
        "Content-Type": "application/json",
    }

    @contextmanager
    def run(previous=False):
        if container:
            with container(previous_image if previous else image, service, cert):
                yield 8000
        else:
            with source_server(previous_source(root) if previous else PROJECT_ROOT, service) as port:
                yield port

    def call(method, path, payload=None):
        conn = HTTPConnection("127.0.0.1", port, timeout=8)
        try:
            conn.request(method, path, body=json.dumps(payload) if payload is not None else None, headers=headers)
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"Unexpected HTTP status {response.status} in continuity check")
            return json.loads(response.read())["data"]
        finally:
            conn.close()

    def wait_ready():
        for _ in range(40):
            try:
                if call("GET", "/health/ready")["ready"]:
                    return
            except (OSError, RuntimeError):
                pass
            time.sleep(0.25)
        raise RuntimeError("Web role could not reach a migrated database")

    with run() as port:
        wait_ready()
        setup = call("POST", "/api/attempts", {"resumeToken": token, "useAI": False})
        path = "/api/attempts/" + setup["id"]
        questions = call("POST", path + "/start", {})["questions"]
        qpath = path + "/questions/" + questions[0]["id"]
        answer = "Synthetic answer"
        draft = call("PUT", qpath + "/draft", {"text": answer, "revision": 0})
        payload = {"action": "answer", "answer": answer, "requestId": "first", "revision": draft["revision"]}
        receipt = call("PUT", qpath + "/submission", payload)
        second = path + "/questions/" + questions[1]["id"]
        call("PUT", second + "/draft", {"text": "Unsubmitted draft", "revision": 0})
    with run(previous=True) as port:
        wait_ready()
        restored = call("GET", path)["questions"]
        if restored[1]["draft"] != "Unsubmitted draft" or call("PUT", qpath + "/submission", payload) != receipt:
            raise RuntimeError("Rollback changed a draft or an accepted receipt")
        for index, item in enumerate(restored[1:], 1):
            call(
                "PUT",
                path + "/questions/" + item["id"] + "/submission",
                {"action": "skip", "requestId": str(index), "revision": item["revision"]},
            )
        call("POST", path + "/grade", {})
        report = call("GET", path + "/report")
    with run() as port:
        wait_ready()
        if report["status"] != "complete" or report != call("GET", path + "/report"):
            raise RuntimeError("Completed report changed after roll-forward")
    with psycopg.connect(owner_url) as admin:
        if admin.execute("SELECT count(*) FROM submissions").fetchone()[0] != 10:
            raise RuntimeError("Submission count mismatch")
    print("Restricted role, session, saved draft, replay and completed report survived the version switches.")
