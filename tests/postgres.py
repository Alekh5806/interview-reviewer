"""Run the integration suite on an isolated, disposable local PostgreSQL server."""

from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import unittest

import psycopg
from psycopg import sql

from tests.test_phase1 import API, LocalApp
from tests.test_attempts import Attempts
from tests.test_grading import Grading
from tests.test_oidc import HostedLogin
from tests.test_operations import Operations


@contextmanager
def isolated_postgres(*, tls=False):
    with tempfile.TemporaryDirectory(prefix="reviewer-pg-") as folder:
        root = Path(folder)
        password = secrets.token_hex(24)
        pwfile = root / "pw"
        pwfile.write_text(password, encoding="ascii")
        if os.name != "nt":
            pwfile.chmod(0o600)
        data = root / "data"
        subprocess.run(
            [
                "initdb",
                "-D",
                data,
                "-U",
                "reviewer_test",
                "-A",
                "scram-sha-256",
                "--pwfile",
                pwfile,
                "--no-locale",
                "-E",
                "UTF8",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        pwfile.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        ctl = ["pg_ctl", "-D", data, "-w"]
        options = f"-h 127.0.0.1 -p {port}"
        if tls:
            executable = shutil.which("openssl") or "C:/Program Files/Git/usr/bin/openssl.exe"
            config = root / "test.cnf"
            config.write_text("[req]\ndistinguished_name=dn\n[dn]\n", encoding="ascii")
            subprocess.run(
                [
                    executable,
                    "req",
                    "-config",
                    config,
                    "-x509",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-subj",
                    "/CN=127.0.0.1",
                    "-addext",
                    "subjectAltName=IP:127.0.0.1",
                    "-days",
                    "1",
                    "-keyout",
                    data / "server.key",
                    "-out",
                    data / "server.crt",
                ],
                check=True,
                stderr=subprocess.PIPE,
            )
            (data / "server.key").chmod(0o600)
            options += " -c ssl=on"
        if os.name != "nt":
            options += f" -k '{root}'"
        subprocess.run(ctl + ["-l", root / "postgres.log", "-o", options, "start"], check=True)
        try:
            url = f"postgresql://reviewer_test:{password}@127.0.0.1:{port}/postgres"
            yield url, root
        finally:
            subprocess.run(ctl + ["-m", "fast", "stop"], check=True)


def run():
    with isolated_postgres() as (url, _root), psycopg.connect(url, autocommit=True) as admin:

        def test_database(self):
            name = "suite_" + secrets.token_hex(8)
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
            return url + "?options=-csearch_path%3D" + name

        LocalApp.database_url = HostedLogin.database_url = property(test_database)
        try:
            suite = unittest.TestSuite(
                unittest.defaultTestLoader.loadTestsFromTestCase(case)
                for case in [API, Attempts, HostedLogin, Grading, Operations]
            )
            return unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()
        finally:
            LocalApp.database_url = HostedLogin.database_url = None


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
