"""Hosted configuration and privacy checks without a real host or provider."""

import json
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import requests
from psycopg import OperationalError

from backend.agent import InterviewAgent, ProviderError
from backend.app import create_app
from backend.bundle import build
from backend.config import settings
from backend.database import db
from backend.install_vision import ASSETS
from backend.operations import reserve_call, snapshot
from tests.test_phase1 import LocalApp


class HostedConfig(unittest.TestCase):
    def test_fail_closed(self):
        env = dict(
            APP_ENV="staging",
            AUTH_MODE="oidc",
            SESSION_SECRET="s" * 48,
            PUBLIC_ORIGIN="https://practice.example",
            OIDC_ISSUER="https://login.example",
            OIDC_CLIENT_ID="practice",
            OIDC_CLIENT_SECRET="test-only",
            DATABASE_URL="postgresql://reviewer@db.example/test?sslmode=verify-full",
        )
        with patch.dict(os.environ, env, clear=True), patch("backend.config.load_dotenv") as dotenv:
            cfg = settings({})
            self.assertTrue(cfg["OPS_LOG"])
            self.assertFalse(cfg["DEBUG"])
            self.assertTrue(cfg["SESSION_COOKIE_SECURE"])
            self.assertEqual(cfg["TRUSTED_PROXY_HOPS"], 0)
            dotenv.assert_not_called()
            for key, value in (
                ("GEMINI_API_KEY", "dummy"),
                ("FLASK_DEBUG", "1"),
                ("AUTH_MODE", "local"),
                ("PUBLIC_ORIGIN", "http://other"),
                ("SESSION_SECRET", "weak"),
                ("DB_POOL_SIZE", "99"),
                ("TRUSTED_PROXY_HOPS", "2"),
                ("DATABASE_URL", "postgresql://db.example/test?sslmode=require"),
                ("DATABASE_URL", "postgresql://db.example/test"),
                ("DATABASE_URL", ""),
            ):
                with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                    with self.assertRaises(RuntimeError):
                        settings({})

    def test_versioned_assets_only_cache_public_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ASSETS:
                (root / name).write_bytes(b"fixture")
            frontend = root / "frontend"
            version = build(frontend, root)
            self.assertEqual(version, build(root / "repeat", root))
            (root / "vision_bundle.mjs").write_bytes(b"changed")
            self.assertNotEqual(version, build(root / "changed", root))
            prefix = "/static/" + version
            app = create_app(dict(TESTING=True, AUTH_MODE="local", FRONTEND=frontend, STATE_DIR=root))
            client = app.test_client()
            for path in ("/interview.html", "/api/session", "/health/ready"):
                with client.get(path) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.cache_control.no_store, True)
                    if path.endswith("html"):
                        self.assertIn(prefix + "/interview.js", response.text)
            with client.get(prefix + "/vision-worker.js") as response:
                self.assertTrue(response.cache_control.immutable)
                self.assertIn(prefix + "/camera/vision_bundle.mjs", response.text)
                self.assertIn("wasm-unsafe-eval", response.headers["Content-Security-Policy"])
            for path in (prefix + "/api/session", prefix + "/assets/Users.xlsx", "/static/other/ui.js"):
                with client.get(path) as response:
                    self.assertEqual(response.status_code, 404)
                    self.assertTrue(response.cache_control.no_store)


class Operations(LocalApp):
    def test_shared_quota_is_atomic_and_resets_at_midnight(self):
        self.app.config.update(APP_ENV="staging", GEMINI_DAILY_CALL_LIMIT=4)

        def reserve(_):
            with self.app.app_context():
                return reserve_call({})

        with patch("backend.operations.time.time", return_value=172799):
            with ThreadPoolExecutor(max_workers=8) as pool:
                self.assertEqual(sum(pool.map(reserve, range(12))), 4)
            with self.app.app_context():
                self.assertEqual(snapshot()["gemini_daily"], {"limit": 4, "used": 4})
        with patch("backend.operations.time.time", return_value=172800):
            self.assertTrue(reserve(1))

    def test_retries_stop_at_the_hosted_limit(self):
        self.app.config.update(APP_ENV="staging", GEMINI_DAILY_CALL_LIMIT=1)
        with self.app.app_context(), patch("backend.agent.requests.post", side_effect=requests.Timeout()) as send:
            with self.assertRaisesRegex(ProviderError, "daily_limit"):
                InterviewAgent("fixture").grade("test", "reference", ["criterion"], "answer")
            self.assertEqual(send.call_count, 1)

    def test_readiness_is_independent_of_liveness_and_ai(self):
        self.assertEqual(self.client.get("/health/ready").status_code, 200)
        with patch("backend.operations.db", side_effect=OperationalError("private db address")):
            self.assertEqual(self.client.get("/health/live").status_code, 200)
            failure = self.client.get("/health/ready")
            self.assertEqual(failure.status_code, 503)
            self.assertNotIn("private", failure.text)
        with self.app.app_context():
            db().execute("DELETE FROM schema_migrations WHERE version = ?", ("003_grading",))
        self.assertEqual(self.client.get("/health/ready").status_code, 503)
        self.assertEqual(self.client.get("/health/live").status_code, 200)

    def test_requests_do_not_record_private_fields(self):
        self.app.config["OPS_LOG"] = True
        with self.assertLogs("reviewer.events", "INFO") as logs:
            self.login()
            response = self.client.get("/api/attempts/private-attempt?state=private-secret")
            self.client.get("/not-a-route/private-path")
        records = [json.loads(r.getMessage()) for r in logs.records]
        self.assertNotIn("private-", str(records))
        self.assertNotIn("01012000", str(records))
        self.assertEqual(records[-2]["request_id"], response.headers["X-Request-ID"])
        self.assertEqual(records[-2]["endpoint"], "get_attempt")
        self.assertEqual(records[-2]["error"], "unexpected_query")
        self.assertEqual(records[-2]["status"], 400)
        self.assertGreater(records[-2]["queries"], 0)
        self.assertIn("elapsed_ms", records[-2])
        self.assertEqual(records[-1]["endpoint"], "unmatched")

    def test_provider_events_are_sanitized_and_count_retries(self):
        self.app.config["OPS_LOG"] = True
        agent = InterviewAgent("private-key")
        response = MagicMock(status_code=200)
        response.__enter__.return_value = response
        payload = {
            "usageMetadata": {"totalTokenCount": 42, "promptTokenCount": "private-token"},
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "{}"}]}}],
        }
        response.iter_content.return_value = [json.dumps(payload).encode()]
        with self.app.app_context(), self.assertLogs("reviewer.events", "INFO") as logs:
            with patch("backend.agent.requests.post", side_effect=[requests.Timeout(), response]):
                agent.grade("private-question", "reference", ["criterion"], "private-answer")
            response.status_code = 429
            with patch("backend.agent.requests.post", return_value=response), self.assertRaises(ProviderError):
                agent.grade("private-question", "reference", [], "private-answer")
        records = [json.loads(r.getMessage()) for r in logs.records]
        self.assertNotIn("private-", str(records))
        self.assertEqual(records[0]["calls"], 2)
        self.assertEqual(records[0]["timeouts"], 1)
        self.assertEqual(records[0]["totalTokenCount"], 42)
        self.assertEqual(records[1]["outcome"], "quota")

    def test_operator_summary_is_cli_only(self):
        self.login()
        self.post("attempts", dict(resumeToken=self.uploaded(), useAI=False))
        result = self.app.test_cli_runner().invoke(args=["ops-status"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(
            json.loads(result.output),
            {
                "attempts": {"setup": 1},
                "sources": {"bank": 1},
                "grading": {},
                "unfinished": 1,
                "ai_completed_last_hour": 0,
            },
        )
        self.assertEqual(self.client.get("/api/ops-status").status_code, 404)
