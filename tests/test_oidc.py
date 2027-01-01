"""Exercise the Authlib flow offline using a synthetic identity provider."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from joserfc import jwt
from joserfc.jwk import RSAKey

from backend.app import create_app

ORIGIN = "https://practice.example"
ISSUER = "https://login.example"
EMAIL = "candidate@example.test"


class HostedLogin(unittest.TestCase):
    database_url = None

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = create_app(dict(TESTING=True, DATABASE_URL=self.database_url, STATE_DIR=Path(tmp.name), AUTH_MODE="oidc",
                                   SECRET_KEY="s" * 48, PUBLIC_ORIGIN=ORIGIN,
                                   OIDC_ISSUER=ISSUER, OIDC_CLIENT_ID="practice",
                                   OIDC_CLIENT_SECRET="test-only", GEMINI_API_KEY=None))
        self.client = self.app.test_client()
        self.provider = self.app.extensions["institution"]
        self.key = RSAKey.generate_key()
        self.provider.server_metadata.update({
            "_loaded_at": time.time(), "issuer": ISSUER,
            "authorization_endpoint": ISSUER + "/authorize",
            "jwks": {"keys": [self.key.as_dict(private=False)]},
        })
        result = self.app.test_cli_runner().invoke(args=["candidate", "invite", EMAIL])
        self.assertEqual(result.exit_code, 0, result.output)

    def state(self):
        response = self.client.get("/api/session", base_url=ORIGIN)
        self.assertEqual(response.status_code, 200)
        return response.json["data"]

    def begin(self):
        response = self.client.post("/api/login", json={}, base_url=ORIGIN,
                                    headers={"X-CSRF-Token": self.state()["csrfToken"]})
        self.assertEqual(response.status_code, 200)
        query = parse_qs(urlsplit(response.json["data"]["redirect"]).query)
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["redirect_uri"], [ORIGIN + "/auth/callback"])
        return query

    def finish(self, **overrides):
        query = self.begin()
        now = int(time.time())
        claims = dict(iss=ISSUER, sub="123", email=EMAIL, email_verified=True, aud="practice",
                      exp=now+300, iat=now, nonce=query["nonce"][0])
        claims.update(overrides)
        token = jwt.encode({"alg": "RS256"}, claims, self.key)
        with patch.object(self.provider, "fetch_access_token", return_value={"id_token": token}):
            return self.client.get("/auth/callback", base_url=ORIGIN,
                                   query_string={"state": query["state"][0], "code": "synthetic"})

    def test_verified_invite_and_subject_binding(self):
        response = self.finish()
        self.assertEqual(response.location, "/selection.html")
        cookie = response.headers["Set-Cookie"]
        for attribute in ("__Host-reviewer", "Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(attribute, cookie)
        self.assertTrue(self.state()["authenticated"])
        self.assertEqual(self.finish(sub="different").location, "/login.html?error=signin")
        self.assertFalse(self.state()["authenticated"])

    def test_reject_unverified_uninvited_and_invalid_identity(self):
        for claims in ({"email_verified": False}, {"email": "other@example.test"},
                       {"nonce": "incorrect"}, {"aud": "other"}, {"iss": "https://other.example"}):
            with self.subTest(claims=claims):
                self.assertEqual(self.finish(**claims).location, "/login.html?error=signin")
                self.assertFalse(self.state()["authenticated"])

    def test_wrong_state_and_no_dob_fallback(self):
        self.begin()
        with patch.object(self.provider, "fetch_access_token") as fetch:
            response = self.client.get("/auth/callback?state=wrong&code=test", base_url=ORIGIN)
            self.assertEqual(response.location, "/login.html?error=signin")
            fetch.assert_not_called()
        response = self.client.post("/api/login", base_url=ORIGIN,
                                    json={"enrollment": "001", "dob": "01012000"},
                                    headers={"X-CSRF-Token": self.state()["csrfToken"]})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.state()["authenticated"])

    def test_missing_configuration_fails_closed(self):
        with self.assertRaises(RuntimeError):
            create_app(dict(TESTING=True, AUTH_MODE="oidc", SECRET_KEY=""))
