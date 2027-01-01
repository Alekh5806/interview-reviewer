import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import Workbook
from pypdf import PdfWriter

from backend.app import create_app
from backend.config import MAX_RESUME_SIZE_BYTES
from resume_test_data import sample_stream


class LocalApp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        roster = self.root / "synthetic.xlsx"
        book = Workbook()
        for row in [("Enrollment", "DOB"), ("001", "01/01/2000"), ("002", "2000-01-01")]:
            book.active.append(row)
        book.save(roster)
        book.close()
        self.app = create_app(dict(TESTING=True, AUTH_MODE="local", STATE_DIR=self.root,
                                   ROSTER=roster, GEMINI_API_KEY=None, SECRET_KEY="t" * 48))
        self.agent = self.app.extensions["interviewer"]
        self.client = self.app.test_client()
        network = patch("requests.sessions.Session.request", side_effect=AssertionError("Offline tests"))
        self.network = network.start()
        self.addCleanup(network.stop)

    def tearDown(self):
        self.network.assert_not_called()

    def check(self, response, status):
        self.assertEqual(response.status_code, status, response.get_json())
        payload = response.get_json()
        self.assertEqual(set(payload), {"data", "requestId", "success", "message", "code"})
        self.assertEqual(payload["requestId"], response.headers["X-Request-ID"])
        self.assertEqual(payload["success"], status < 400)
        self.assertEqual(bool(payload["code"]), status >= 400)
        return payload["data"]

    def post(self, path, payload, status=200, client=None):
        client = client or self.client
        csrf = client.get("/api/session").json["data"]["csrfToken"]
        return self.check(client.post("/api/" + path, json=payload, headers={"X-CSRF-Token": csrf}), status)

    def login(self, enrollment="001", client=None):
        return self.post("login", {"enrollment": enrollment, "dob": "01012000"}, client=client)


class API(LocalApp):
    def test_unauthenticated_before_parsing(self):
        self.check(self.client.get("/api/history"), 401)
        with patch.object(self.agent, "parse_resume") as parser, patch.object(self.agent, "generate_interview") as generate:
            for path in ("clear-session", "evaluate-answer", "generate-questions", "parse-resume", "logout"):
                self.check(self.client.post("/api/" + path, data=b"invalid"), 401)
            parser.assert_not_called()
            generate.assert_not_called()

    def test_rotation_csrf_logout_and_replay(self):
        before = self.client.get("/api/session").json["data"]
        self.check(self.client.post("/api/login", json={}), 403)
        signed = self.login()
        self.assertNotEqual(before["csrfToken"], signed["csrfToken"])
        self.check(self.client.post("/api/clear-session", json={},
                                    headers={"X-CSRF-Token": before["csrfToken"]}), 403)
        cookie = self.client.get_cookie("reviewer_local")
        self.assertTrue(cookie.http_only)
        self.assertEqual(cookie.same_site, "Lax")
        self.post("logout", {})
        self.client.set_cookie("reviewer_local", cookie.value)
        self.check(self.client.get("/api/history"), 401)

    def test_expiry_and_disabling(self):
        self.login()
        with sqlite3.connect(self.app.config["IDENTITY_DB"]) as conn:
            conn.execute("UPDATE sessions SET expires = 1")
        conn.close()
        self.check(self.client.get("/api/history"), 401)
        self.login()
        result = self.app.test_cli_runner().invoke(args=["candidate", "disable", "001"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.check(self.client.get("/api/history"), 401)
        self.post("login", {"enrollment": "001", "dob": "01012000"}, 403)

    def test_scoped_history_and_literal_text(self):
        a = self.login()
        other = self.app.test_client()
        b = self.login("002", other)
        self.assertNotEqual(a["candidateId"], b["candidateId"])
        text = "if (x < y && y > 1) { return '<b>ok</b>'; }"
        answer = {"question": "Example", "userAnswer": text, "expectedAnswer": "Example"}
        self.post("evaluate-answer", answer)
        self.check(other.get("/api/history", query_string={"userId": a["candidateId"]}), 400)
        self.post("clear-session", {"userId": a["candidateId"]}, 400, other)
        self.post("evaluate-answer", dict(answer, userId=a["candidateId"]), 400, other)
        self.assertEqual(self.check(other.get("/api/history"), 200), [])
        self.post("clear-session", {}, client=other)
        rows = self.check(self.client.get("/api/history"), 200)
        self.assertEqual([r["user_answer"] for r in rows], [text])

    def test_api_contracts_and_failure_redaction(self):
        self.login()
        headers = {"X-CSRF-Token": self.client.get("/api/session").json["data"]["csrfToken"]}
        self.check(self.client.post("/api/evaluate-answer", data="hello", headers=headers), 415)
        self.check(self.client.post("/api/evaluate-answer", json={"userAnswer": "x"*70000}, headers=headers), 413)
        self.check(self.client.get("/api/unknown"), 404)
        self.check(self.client.get("/api/login"), 405)
        for value in ([], {"skills": []}, {"skills": ["x"]*11}, {"skills": [None]},
                      {"skills": ["Python"], "persona": "other"}):
            self.post("generate-questions", value, 400)
        for value in ([], None, "a"*10001, " "):
            self.post("evaluate-answer", {"question": "Example", "userAnswer": value}, 400)
        self.assertEqual(len(self.post("generate-questions", {"skills": ["Python"]})), 10)
        with patch("backend.app.os.replace", side_effect=OSError("private sample")), \
                self.assertLogs(self.app.logger, level="ERROR") as logs:
            self.post("evaluate-answer", {"question": "Example", "userAnswer": "private sample"}, 500)
        self.assertNotIn("private sample", str(logs.output))

    def test_local_boundary_and_login_limits(self):
        self.check(self.client.get("/api/session", environ_overrides={"REMOTE_ADDR": "192.0.2.1"}), 403)
        self.check(self.client.get("/api/session", headers={"X-Forwarded-For": "127.0.0.1"}), 403)
        self.post("login", {"enrollment": "002", "dob": "31132001"}, 400)
        with patch("backend.identity.matches", return_value=False):
            for _ in range(5):
                self.post("login", {"enrollment": "001", "dob": "01012000"}, 401)
            self.post("login", {"enrollment": "001", "dob": "01012000"}, 429)

    def test_provider_limit(self):
        self.login()
        with patch.object(self.agent, "generate_interview", return_value=[{"question": "Example"}]) as mock:
            for _ in range(30):
                self.post("generate-questions", {"skills": ["Python"]})
            self.post("generate-questions", {"skills": ["Python"]}, 429)
            self.assertEqual(mock.call_count, 30)

    def test_source_limits_survive_new_sessions(self):
        with patch("backend.identity.matches", return_value=False):
            for i in range(21):
                self.post("login", {"enrollment": str(i), "dob": "01012000"},
                          429 if i == 20 else 401, self.app.test_client())

    def test_upload_limit_applies_before_parsing(self):
        self.login()
        with patch("backend.app.extract_isolated") as extract:
            for _ in range(5):
                self.post("parse-resume", {}, 415)
            self.post("parse-resume", {}, 429)
            extract.assert_not_called()

    def test_pages(self):
        for name in ("login", "instruction", "selection", "interview", "result"):
            with self.client.get("/" + name + ".html") as page:
                self.assertEqual(page.status_code, 200)
                self.assertIn("script-src 'self';", page.headers["Content-Security-Policy"])
                self.assertNotRegex(page.text, r"on(click|submit|change)=|<script>")
            with self.client.get("/" + name + ".js") as module:
                self.assertEqual(module.status_code, 200)
                self.assertNotRegex(module.text, r"\.innerHTML|127\.0\.0\.1|userId|isLoggedIn")
        self.check(self.client.get("/backend/Users.xlsx"), 404)


class ResumeAPI(LocalApp):
    def setUp(self):
        super().setUp()
        self.headers = {"X-CSRF-Token": self.login()["csrfToken"]}

    def upload(self, file, status):
        return self.check(self.client.post("/api/parse-resume", data={"resume": file} if file else {},
                          headers=self.headers, content_type="multipart/form-data"), status)

    def test_invalid(self):
        with patch.object(self.agent, "parse_resume") as parser:
            self.upload(None, 400)
            self.upload((io.BytesIO(b"text"), "resume.txt"), 400)
            self.upload((io.BytesIO(b"fake"), "resume.pdf"), 400)
            self.upload((io.BytesIO(b"x" * (MAX_RESUME_SIZE_BYTES + 1)), "resume.pdf"), 413)
            self.upload((io.BytesIO(b"PKbroken"), "resume.docx"), 400)
            parser.assert_not_called()

    def test_document_limits(self):
        invalid = io.BytesIO()
        with ZipFile(invalid, "w") as archive:
            archive.writestr("readme.txt", "Example")
        invalid.seek(0)
        pdf = PdfWriter()
        for _ in range(16):
            pdf.add_blank_page(width=100, height=100)
        pages = io.BytesIO()
        pdf.write(pages)
        pages.seek(0)
        with patch.object(self.agent, "parse_resume") as parser:
            self.upload((invalid, "example.docx"), 400)
            self.upload((pages, "example.pdf"), 413)
            with patch("backend.services.upload.MAX_SECONDS", 0):
                self.upload((sample_stream("sample.pdf"), "sample.pdf"), 413)
            parser.assert_not_called()

    def test_valid(self):
        with patch.object(self.agent, "parse_resume", return_value={"skills": ["Python"]}) as mock:
            for name in ("sample.pdf", "sample.docx"):
                result = self.upload((sample_stream(name), name), 200)
                self.assertEqual(result["skills"], ["Python"])
                self.assertIn("Python", mock.call_args.args[0])
            self.assertEqual(mock.call_count, 2)

    def test_provider_errors(self):
        for value, status in [({"skills": []}, 422), ({"skills": [5]}, 502)]:
            with patch.object(self.agent, "parse_resume", return_value=value):
                self.upload((sample_stream("sample.pdf"), "sample.pdf"), status)
