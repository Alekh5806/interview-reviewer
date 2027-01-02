"""Synthetic hosted startup and TLS migration checks. --image requires an isolated Linux Docker runner."""

import argparse
from contextlib import contextmanager
from http.client import HTTPConnection
import os
import secrets
import shutil
import subprocess
import time
from unittest.mock import patch
from urllib.parse import quote

from backend.app import create_app
from backend.database import db, upgrade
from resume_test_data import sample_stream
from tests.postgres import isolated_postgres
from tests.switchback import verify_continuity
from tests.test_oidc import ISSUER, ORIGIN


def hosted():
    app = create_app()
    try:
        client = app.test_client()
        for path, expected in (("live", 200), ("ready", 503)):
            if client.get("/health/" + path, base_url=ORIGIN).status_code != expected:
                raise RuntimeError("Unexpected pre-migration health")
        with app.app_context():
            if not db().execute("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()").fetchone()[0]:
                raise RuntimeError("TLS not negotiated")
            upgrade()
        if client.get("/health/ready", base_url=ORIGIN).status_code != 200:
            raise RuntimeError("Migrated database did not become ready")
        print("Verified TLS, hosted startup and readiness transition.")
    finally:
        app.extensions["db_pool"].close()


@contextmanager
def container(image, env, cert):
    # Only synthetic settings are forwarded. The CI server and database bind to loopback.
    name = "reviewer-" + secrets.token_hex(6)
    flags = [flag for key in env for flag in ("--env", key)]
    subprocess.run(
        [
            "docker",
            "run",
            "--detach",
            "--rm",
            "--name",
            name,
            "--network",
            "host",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=128m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--mount",
            f"type=bind,src={cert},dst=/ca.crt,readonly",
            *flags,
            "--env",
            "GUNICORN_CMD_ARGS=--bind=127.0.0.1:8000",
            image,
        ],
        env={**os.environ, **env},
        check=True,
    )
    try:
        yield ["docker", "exec", name]
    finally:
        subprocess.run(["docker", "stop", "--time", "10", name], check=True)


def expect_status(path, status):
    for _ in range(30):
        connection = HTTPConnection("127.0.0.1", 8000, timeout=6)
        try:
            connection.request("GET", path, headers={"Host": "practice.example"})
            response = connection.getresponse()
            if response.status == status:
                return response.read()
        except OSError:
            pass
        finally:
            connection.close()
        time.sleep(0.5)
    raise RuntimeError(f"Expected {status} on {path}")


def check_image(image, env, cert):
    with container(image, env, cert) as command:
        expect_status("/health/live", 200)
        expect_status("/health/ready", 503)
        subprocess.run([*command, "flask", "--app", "backend.wsgi", "db-upgrade"], check=True)
        expect_status("/health/ready", 200)
        expect_status("/api/attempts", 401)
        if b"/static/" not in expect_status("/interview.html", 200):
            raise RuntimeError("Unversioned frontend")
        # Pass a synthetic PDF into the production parser with the read-only root filesystem.
        check = """
import io, os, sys
from pathlib import Path
from werkzeug.datastructures import FileStorage
from backend.services.upload import extract_isolated
assert os.getuid() != 0
assert not any(Path(p).exists() for p in ('.env', 'backend/Users.xlsx', 'backend/interview_history.json', '.git'))
assert 'Python' in extract_isolated(FileStorage(io.BytesIO(sys.stdin.buffer.read()), filename='sample.pdf'))
"""
        subprocess.run(
            ["docker", "exec", "-i", command[-1], "python", "-c", check],
            input=sample_stream("sample.pdf").read(),
            check=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image")
    parser.add_argument("--previous-image", help="Reopen and retry the saved interview on this previous image")
    args = parser.parse_args()
    if args.previous_image and not args.image:
        parser.error("--previous-image requires --image")
    with isolated_postgres(tls=True) as (url, root):
        cert = root / "ca.crt"
        shutil.copyfile(root / "data/server.crt", cert)
        cert.chmod(0o644)
        path = "/ca.crt" if args.image else cert.as_posix()
        env = dict(
            APP_ENV="staging",
            AUTH_MODE="oidc",
            PUBLIC_ORIGIN=ORIGIN,
            OIDC_ISSUER=ISSUER,
            OIDC_CLIENT_ID="fixture",
            OIDC_CLIENT_SECRET=secrets.token_hex(24),
            DB_POOL_SIZE="4",
            SESSION_SECRET=secrets.token_hex(32),
            TRUSTED_PROXY_HOPS="1",
            DATABASE_URL=url + "?sslmode=verify-full&sslrootcert=" + quote(path),
        )
        if args.image:
            check_image(args.image, env, cert)
            if args.previous_image:
                verify_continuity(env, cert, root, container, args.image, args.previous_image)
        else:
            # The Windows TLS library needs the OS environment to initialize.
            for key in ("SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
                if key in os.environ:
                    env[key] = os.environ[key]
            with patch.dict(os.environ, env, clear=True):
                hosted()
            verify_continuity(env, cert, root)


if __name__ == "__main__":
    main()
