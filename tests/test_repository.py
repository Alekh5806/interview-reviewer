"""Guard against including real records or runtime settings in a public revision."""

from pathlib import PurePosixPath
import subprocess
import unittest

from backend.config import PROJECT_ROOT
from tests.image_policy import assess


def private_file(name):
    path = PurePosixPath(name.casefold())
    return (
        path.name in {"users.xlsx", "interview_history.json", ".env", ".pgpass"}
        or (path.name.startswith(".env.") and path.name != ".env.example")
        or path.parts[0] == "instance"
        or path.suffix in {".sqlite3", ".sqlite", ".pgdump", ".pem", ".key", ".p12"}
    )


class PublicTree(unittest.TestCase):
    def test_image_gate(self):
        expected = "sha256:" + "a" * 64
        report = dict(
            source=dict(target=dict(imageID=expected)),
            descriptor=dict(db=dict(status=dict(valid=True))),
            matches=[],
        )
        for i, (level, status) in enumerate(
            [("Critical", "not-fixed"), ("High", "fixed"), ("High", "unknown"), ("Medium", "fixed")]
        ):
            report["matches"].append(
                dict(
                    artifact=dict(name="fixture"),
                    vulnerability=dict(id=str(i), severity=level, fix=dict(state=status)),
                )
            )
        counts, blockers = assess(report, expected)
        self.assertEqual(counts["high"], 2)
        self.assertEqual(blockers, {("0", "fixture"), ("1", "fixture")})
        with self.assertRaises(ValueError):
            assess(report, "sha256:" + "b" * 64)
        report["descriptor"]["db"]["status"]["valid"] = False
        with self.assertRaises(ValueError):
            assess(report, expected)

    def test_guard(self):
        self.assertTrue(private_file("BACKEND/users.XLSX"))
        self.assertTrue(private_file("archive/interview_history.json"))
        self.assertTrue(private_file("config/.env.production"))
        self.assertTrue(private_file("instance/test.json"))
        self.assertFalse(private_file(".env.example"))
        self.assertFalse(private_file("backend/questions/python.json"))

    @unittest.skipUnless((PROJECT_ROOT / ".git").exists(), "Requires the repository index")
    def test_index_excludes_private_data(self):
        paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=PROJECT_ROOT).decode().split("\0")
        self.assertEqual([name for name in paths if name and private_file(name)], [])
