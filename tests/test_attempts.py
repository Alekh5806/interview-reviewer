import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from openpyxl import Workbook

from backend.app import create_app
from backend.attempts import reconcile_grading
from backend.database import db, upgrade
from tests.test_phase1 import LocalApp


class Attempts(LocalApp):
    def setUp(self):
        super().setUp()
        self.state = self.login()
        self.headers = {"X-CSRF-Token": self.state["csrfToken"]}
        generation = patch.object(self.agent, "generate_interview", wraps=self.agent.generate_interview)
        self.generate = generation.start()
        self.addCleanup(generation.stop)

    def start(self, key="new"):
        self.token = self.uploaded()
        setup = self.post("attempts", {"resumeToken": self.token, "useAI": False})
        self.path = "/api/attempts/" + setup["id"]
        self.assertEqual(setup["status"], "setup")
        self.attempt = self.post(self.path[5:] + "/start", {})
        self.questions = self.attempt["questions"]

    def endpoint(self, index=0, operation="submission"):
        return self.path + "/questions/" + self.questions[index]["id"] + "/" + operation

    def save(self, index=0, answer="answer", status=200, version=0, key=None):
        data = {"requestId": key or f"key-{index}", "revision": version,
                "action": "skip" if answer is None else "answer"}
        if answer is not None:
            data["answer"] = answer
        return self.check(self.client.put(self.endpoint(index), headers=self.headers, json=data), status)

    def test_restart_reauth_and_draft(self):
        self.start()
        self.assertEqual(len(self.attempt["questions"]), 10)
        for q in self.attempt["questions"]:
            self.assertFalse({"answer", "rubric", "accepted"} & q.keys())
        payload = {"revision": 0, "text": "  print(42)\n"}
        for _ in range(2):
            saved = self.check(self.client.put(self.endpoint(0, "draft"), json=payload, headers=self.headers), 200)
            self.assertEqual(saved["revision"], 1)
        self.check(self.client.put(self.endpoint(0, "draft"), headers=self.headers,
                                   json={"revision": 0, "text": "stale"}), 409)
        self.save(status=409)
        self.post("logout", {})
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.headers = {"X-CSRF-Token": self.login()["csrfToken"]}
        data = self.check(self.client.get(self.path), 200)
        self.assertEqual(data["questions"][0]["draft"], payload["text"])
        self.assertEqual(data["questions"][0]["id"], self.questions[0]["id"])
        self.save(answer=payload["text"], version=1)
        for index in range(1, 10):
            self.save(index, None)
        report = self.check(self.client.get(self.path + "/report"), 200)
        self.assertEqual(report["answers"][0]["user_answer"], payload["text"])
        self.assertEqual(report["status"], "awaiting_evaluation")

    def test_receipts_retry_and_independent_reports(self):
        self.start()
        self.assertEqual(self.post(self.path[5:] + "/start", {}), self.attempt)
        self.assertEqual(self.generate.call_count, 1)
        self.save(1, status=409)
        self.check(self.client.get(self.path + "/report"), 409)
        receipt = self.save(answer="SKIPPED")
        self.assertEqual(self.save(answer="SKIPPED"), receipt)
        self.save(answer="changed", status=409)
        self.save(1, status=409, key="key-0")
        for index in range(1, 10):
            final = self.save(index, None)
        self.assertEqual(self.save(9, None), final)
        first = self.path
        self.start("second")
        for index in range(10):
            self.save(index, None)
        self.assertEqual(len(self.check(self.client.get("/api/attempts"), 200)["items"]), 2)
        first_report = self.check(self.client.get(first + "/report"), 200)
        self.assertEqual(first_report["answers"][0]["action"], "answer")
        self.assertEqual(first_report["answers"][0]["user_answer"], "SKIPPED")
        self.assertEqual(self.check(self.client.get(self.path + "/report"), 200)["status"], "complete")
        self.check(self.client.delete(self.path, headers=self.headers, json={}), 400)
        self.check(self.client.delete(self.path, headers=self.headers, json={"confirm": self.attempt["id"]}), 200)
        self.check(self.client.get(self.path), 404)
        self.assertEqual(self.check(self.client.get(first + "/report"), 200), first_report)

    def test_owner_isolation(self):
        self.start()
        other = self.app.test_client()
        headers = {"X-CSRF-Token": self.login("002", other)["csrfToken"]}
        self.assertEqual(self.check(other.get("/api/attempts"), 200)["items"], [])
        self.check(other.get("/api/attempts?userId=other"), 400)
        self.check(other.get(self.path), 404)
        self.check(other.get(self.path + "/report"), 404)
        self.check(other.post(self.path + "/start", json={}, headers=headers), 404)
        self.check(other.put(self.endpoint(), json={}, headers=headers), 404)
        self.check(other.put(self.endpoint(0, "draft"), json={"text": "x", "revision": 0}, headers=headers), 404)
        self.check(other.delete(self.path, headers=headers, json={"confirm": self.attempt["id"]}), 404)
        self.check(self.client.get(self.path), 200)

    def test_simultaneous_writes(self):
        self.start()
        cookie = self.client.get_cookie("reviewer_local")
        for index in (0, 1):
            barrier = Barrier(2)
            def write(n, barrier=barrier, index=index):
                client = self.app.test_client()
                client.set_cookie(cookie.key, cookie.value)
                barrier.wait(timeout=10)
                return client.put(self.endpoint(index), headers=self.headers, json={
                    "requestId": str(index), "action": "answer", "answer": "same" if not index else str(n),
                    "revision": 0,
                })
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(write, [1, 2]))
            self.assertEqual(sorted(r.status_code for r in results), [200, 200 if index == 0 else 409])
            if not index:
                self.assertEqual(results[0].json["data"], results[1].json["data"])
        with self.app.app_context():
            for table in ("submissions", "grading_jobs"):
                self.assertEqual(db().execute(f"SELECT count(*) FROM {table}").fetchone()[0], 2)

    def test_transaction_failure_keeps_draft_and_grading_failure_is_distinct(self):
        self.start()
        self.check(self.client.put(self.endpoint(0, "draft"), headers=self.headers,
                                   json={"text": "draft", "revision": 0}), 200)
        with patch("backend.attempts.queue_grading", side_effect=RuntimeError), self.assertLogs(self.app.logger):
            self.save(status=500, version=1)
        data = self.check(self.client.get(self.path), 200)
        self.assertEqual(data["questions"][0]["draft"], "draft")
        self.assertIsNone(data["questions"][0]["action"])
        self.save(version=1)
        for index in range(1, 10):
            self.save(index, None)
        with self.app.app_context(), db().transaction() as conn:
            conn.execute("UPDATE grading_jobs SET status='failed'")
            reconcile_grading(conn, self.attempt["id"])
        self.assertEqual(self.check(self.client.get(self.path + "/report"), 200)["status"], "grading_failed")

    def test_abandon_and_expiration(self):
        self.start()
        self.post(self.path[5:] + "/abandon", {})
        self.save(status=409)
        with self.app.app_context():
            db().execute("UPDATE attempts SET expires_at = 1")
            upgrade()
        self.check(self.client.get(self.path), 404)
        self.assertEqual(self.check(self.client.get("/api/attempts"), 200)["items"], [])
        cli = self.app.test_cli_runner()
        self.assertIn("Expired attempts: 1", cli.invoke(args=["purge-expired"]).output)
        self.assertIn("Deleted attempts: 1", cli.invoke(args=["purge-expired", "--apply"]).output)
        with self.app.app_context():
            self.assertEqual(db().execute("SELECT count(*) FROM questions").fetchone()[0], 0)

    def test_roster_dry_run_quarantine_and_reconciliation(self):
        path = self.root / "roster.xlsx"
        workbook = Workbook()
        for row in [("key", "date"), ("0002", "01012000"), ("bad", "no date"),
                    ("dup", "01012000"), ("dup", "01012000"), (123, "01012000")]:
            workbook.active.append(row)
        workbook.save(path)
        workbook.close()
        cli = self.app.test_cli_runner()
        args = ["import-roster", str(path)]
        self.assertIn("eligible new: 1, quarantined: 4", cli.invoke(args=args).output)
        self.assertIn("inserted: 1", cli.invoke(args=args + ["--apply"]).output)
        self.assertIn("existing: 1", cli.invoke(args=args).output)
        with self.app.app_context():
            self.assertTrue(db().execute("SELECT 1 FROM accounts WHERE identity = 'local:0002'").fetchone())

    def test_submission_validation(self):
        self.start()
        for answer in ("", [], " " * 10, "x" * 10001):
            self.save(answer=answer, status=400)
        self.check(self.client.put(self.endpoint(), headers=self.headers,
                                   json={"userId": "other", "expectedAnswer": "client"}), 400)
        self.check(self.client.put(self.endpoint(), json={}), 403)

    def test_legacy_account_transfer(self):
        if not self.config["DATABASE_URL"]:
            with self.app.app_context():
                upgrade()
                self.assertEqual(db().execute("SELECT count(*) FROM accounts").fetchone()[0], 1)
            return
        path = self.root / "prior.sqlite3"
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE accounts (id TEXT, identity TEXT, subject TEXT, active INTEGER)")
        conn.execute("INSERT INTO accounts VALUES ('prior', 'local:009', 'local:009', 0)")
        conn.commit()
        conn.close()
        cli = self.app.test_cli_runner()
        args = ["import-identities", str(path)]
        self.assertIn("eligible new: 1", cli.invoke(args=args).output)
        self.assertIn("inserted: 1", cli.invoke(args=args + ["--apply"]).output)
        self.assertIn("existing: 1", cli.invoke(args=args).output)
        with self.app.app_context():
            self.assertEqual(db().execute("SELECT active FROM accounts WHERE id='prior'").fetchone()[0], 0)

    def test_pagination_and_creation_retry(self):
        self.start()
        same = self.post("attempts", {"resumeToken": self.token, "useAI": False})
        self.assertEqual(same["id"], self.attempt["id"])
        self.post("attempts", {"resumeToken": self.token, "useAI": True}, 409)
        # Exercise pagination without bypassing upload limits on the HTTP endpoints.
        with self.app.test_request_context():
            from flask import g
            from backend.services.profile import issue_receipt, extract_profile
            g.owner = self.state["candidateId"]
            uploads = [issue_receipt(extract_profile("Skills: Java", ["Java"])) for _ in range(10)]
        for token in uploads:
            self.post("attempts", {"resumeToken": token, "useAI": False})
        first = self.check(self.client.get("/api/attempts?page=1"), 200)
        last = self.check(self.client.get("/api/attempts?page=2"), 200)
        self.assertTrue(first["hasMore"])
        self.assertFalse(last["hasMore"])
        self.assertEqual(len({row["id"] for row in first["items"] + last["items"]}), 11)
        self.check(self.client.get("/api/attempts?page=0"), 400)
