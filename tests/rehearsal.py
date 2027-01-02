"""Offline WSGI exercise. Never targets an existing database, network service or candidate."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import math
import secrets
from threading import Barrier, Event, Thread
import time

from flask import g, request, session
import psutil

from backend.app import create_app
from backend.database import db
from backend.identity import sign_in
from backend.services.profile import issue_receipt
from resume_test_data import sample_stream
from tests.postgres import isolated_postgres
from tests.test_grading import generated, grade
from tests.test_oidc import ISSUER, ORIGIN


def stub(instruction, data, schema, tokens):
    if "criteria" in data:
        return grade(False, False)
    rows = generated()
    return dict(theory=rows[:6], code=rows[6:])


def fixture(url, root, pool_size):
    app = create_app(
        dict(
            TESTING=True,
            AUTH_MODE="oidc",
            PUBLIC_ORIGIN=ORIGIN,
            STATE_DIR=root,
            SECRET_KEY=secrets.token_hex(32),
            OIDC_ISSUER=ISSUER,
            OIDC_CLIENT_ID="practice",
            OIDC_CLIENT_SECRET="fixture",
            GEMINI_API_KEY=None,
            DATABASE_URL=url,
            DB_POOL_SIZE=pool_size,
        )
    )
    app.extensions["interviewer"]._call_llm = stub

    @app.after_request
    def measure(response):
        if "database" in g:
            response.headers["X-Test-Queries"] = str(g.database.queries)
            response.headers["X-Test-SQL-ms"] = str(g.database.query_seconds * 1000)
        return response

    return app


class Candidate:
    def __init__(self, app, index):
        self.client = app.test_client()
        self.app = app
        self.index = index
        self.timings = defaultdict(list)
        self.receipts = {}
        # Synthetic verified identity. Keep session, CSRF, ownership and rate limits enabled.
        identity = f"email:c{index}@example.test"
        with app.test_request_context(base_url=ORIGIN):
            db().execute("INSERT INTO accounts VALUES (?, ?, NULL, 1)", (str(index), identity))
            sign_in(identity, f"test|{index}")
            cookie = app.session_interface.get_signing_serializer(app).dumps(dict(session))
            self.client.set_cookie(app.config["SESSION_COOKIE_NAME"], cookie, domain=request.host)
            self.headers = {"X-CSRF-Token": session["csrf"]}
            self.owner = g.owner

    def call(self, name, method, path, **kwargs):
        start = time.perf_counter()
        response = self.client.open(
            "/api/" + path,
            method=method,
            base_url=ORIGIN,
            headers=self.headers,
            environ_overrides={"REMOTE_ADDR": f"192.0.2.{self.index}"},
            **kwargs,
        )
        elapsed = (time.perf_counter() - start) * 1000
        if response.status_code >= 400:
            raise RuntimeError(f"{name} returned {response.status_code} ({response.json['code']})")
        self.timings[name].append(
            (elapsed, int(response.headers["X-Test-Queries"]), float(response.headers["X-Test-SQL-ms"]))
        )
        return response.json["data"]

    def upload(self, suffix):
        data = {"resume": (sample_stream("sample." + suffix), "sample." + suffix)}
        return self.call("parse", "POST", "parse-resume", data=data)["resumeToken"]

    def interview(self, pace):
        with self.app.test_request_context():
            g.owner = self.owner
            token = issue_receipt(dict(topics=["SQL"], languages=["SQL"], experience="", projects=""))
        setup = self.call("create", "POST", "attempts", json={"resumeToken": token, "useAI": True})
        path = "attempts/" + setup["id"]
        questions = self.call("start", "POST", path + "/start", json={})["questions"]
        if len(questions) != 10:
            raise RuntimeError("Incomplete question set")
        for pos, question in enumerate(questions):
            key = question["id"]
            endpoint = f"{path}/questions/{key}/"
            answer = f"Synthetic response {self.index} {pos}"
            draft = self.call("draft", "PUT", endpoint + "draft", json=dict(text=answer, revision=0))
            if pace:
                time.sleep(pace)
            payload = dict(action="answer", requestId=f"save-{pos}", revision=draft["revision"], answer=answer)
            receipt = self.call("submit", "PUT", endpoint + "submission", json=payload)
            if pos == 0 and self.call("retry", "PUT", endpoint + "submission", json=payload) != receipt:
                raise RuntimeError("A retry changed the accepted receipt")
            if (
                receipt["questionId"] != key
                or receipt["requestId"] != payload["requestId"]
                or key in self.receipts
            ):
                raise RuntimeError("Incorrect or repeated receipt")
            self.receipts[key] = (setup["id"], payload["requestId"], answer, receipt["receivedAt"])
        for _ in questions:
            self.call("grade", "POST", path + "/grade", json={})
        report = self.call("report", "GET", path + "/report")
        if report["status"] != "complete" or report["answered"] != 10 or report["score"] != 0:
            raise RuntimeError("Incomplete or incorrect report")


@contextmanager
def measure_processes():
    stop = Event()
    peak = {"app": 0, "parsers": 0}
    process = psutil.Process()

    def sample():
        while not stop.is_set():
            peak["app"] = max(peak["app"], process.memory_info().rss)
            workers = 0
            for child in process.children(recursive=True):
                try:
                    if child.name() == process.name():
                        workers += child.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            peak["parsers"] = max(peak["parsers"], workers)
            stop.wait(0.05)

    thread = Thread(target=sample)
    thread.start()
    try:
        yield peak
    finally:
        stop.set()
        thread.join()


def exercise(app, users, seconds):
    candidates = [Candidate(app, i + 1) for i in range(users)]
    barrier = Barrier(users, timeout=60)
    rounds = max(1, math.ceil(seconds / 90))

    def run(candidate):
        barrier.wait()
        started = time.monotonic()
        for index in range(rounds):
            remaining = started + seconds * (index + 1) / rounds - time.monotonic()
            candidate.interview(max(0, remaining / 10))

    with measure_processes() as peak, ThreadPoolExecutor(max_workers=users) as pool:
        # Both real parser slots, one synthetic file of each format. No provider request.
        uploads = [
            pool.submit(c.upload, suffix) for c, suffix in zip(candidates[:2], ["pdf", "docx"], strict=True)
        ]
        for future in uploads:
            future.result()
        started = time.monotonic()
        list(pool.map(run, candidates))
        duration = time.monotonic() - started
    receipts = {key: row for c in candidates for key, row in c.receipts.items()}
    with app.app_context():
        saved = (
            db()
            .execute("SELECT question_id, attempt_id, request_id, answer, received_at FROM submissions")
            .fetchall()
        )
        if (
            len(receipts) != users * rounds * 10
            or len(saved) != len(receipts)
            or dict((row[0], row[1:]) for row in saved) != receipts
        ):
            raise RuntimeError("Lost, duplicated or mismatched submissions")
    stats = {}
    for name in candidates[0].timings:
        times = sorted(t for c in candidates for t in c.timings[name])
        p95 = math.ceil(len(times) * 0.95) - 1
        stats[name] = dict(
            count=len(times),
            p95_ms=round(times[p95][0], 2),
            max_queries=max(t[1] for t in times),
            sql_p95_ms=round(sorted(t[2] for t in times)[p95], 2),
        )
    print(
        json.dumps(
            dict(
                users=users,
                seconds=round(duration, 1),
                accepted=len(saved),
                unexpected_errors=0,
                peak_rss_mib={k: round(v / 1048576, 1) for k, v in peak.items()},
                requests=stats,
            )
        ),
        flush=True,
    )
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users", type=int, default=25)
    parser.add_argument("--seconds", type=int, default=0)
    parser.add_argument("--pool-size", type=int, default=8)
    args = parser.parse_args()
    if not 2 <= args.users <= 100 or not 0 <= args.seconds <= 1800 or not 1 <= args.pool_size <= 32:
        parser.error("Choose 2–100 users, 0–1800 seconds and 1–32 connections.")
    with isolated_postgres() as (url, root):
        app = fixture(url, root, args.pool_size)
        try:
            stats = exercise(app, args.users, args.seconds)
            if max(stats[name]["p95_ms"] for name in ("submit", "report")) >= 500:
                raise SystemExit("Provisional latency target missed")
        finally:
            app.extensions["db_pool"].close()


if __name__ == "__main__":
    main()
