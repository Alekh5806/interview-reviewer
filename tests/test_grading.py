"""Offline question quality, grading, retry and privacy regressions."""
import io
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import MagicMock, patch

import requests

from backend.agent import InterviewAgent, ProviderError
from backend.database import db
from backend.evaluator import evaluate
from backend.services.grading import claim, process_one
from backend.services.questions import catalog, generated_set, local_set, POINTS
from tests.calibrate import run
from tests.test_phase1 import LocalApp


def generated():
    rows = [dict(type="theory" if i < 6 else "code", difficulty="medium",
                 question=f"What is the role of index {i}?", topic="SQL", answer="Speeds up reads at a write cost.",
                 criteria=["Describe faster lookups", "Explain extra work when writing"]) for i in range(10)]
    for i, row in enumerate(rows[6:]):
        row.update(language="sql", codeLines=["SELECT *", "FROM jobs", f"WHERE id = {i};"])
    return rows


def grade(first=True, second=False):
    return {"checks": [{"met": first, "quote": "faster" if first else ""},
                       {"met": second, "quote": "writes" if second else ""}],
            "nextStep": "Compare plans for a scan and an indexed query."}


class Rubric(unittest.TestCase):
    def setUp(self):
        self.agent = InterviewAgent("test")
        self.question = generated_set(generated(), ["SQL"])[0]

    def assess(self, raw):
        with patch.object(self.agent, "grade", return_value=raw):
            return evaluate(self.agent, "Question", "Reference", self.question["rubric"], "faster reads, slower writes")

    def test_synthetic_review_sheets(self):
        with patch("backend.agent.requests.post") as post:
            offline = list(run())
            post.assert_not_called()
        self.assertEqual(len({(r["rubric"]["topic"], r["rubric"]["difficulty"]) for r in offline}), 12)
        self.assertTrue(all("result" not in r for r in offline))
        with patch.object(self.agent, "_call_llm", side_effect=[generated()] + [grade(False, False)] * 12):
            self.assertTrue(all(r["result"]["points"] == 0 for r in run(self.agent)))

    def test_complete_partial_and_wrong(self):
        self.assertEqual(self.assess(grade(True, True))["points"], 10)
        self.assertEqual(self.assess(grade())["points"], 5)
        self.assertEqual(self.assess(grade(False, False))["points"], 0)
        with self.assertRaises(ProviderError):
            evaluate(self.agent, "Q", "R", self.question["rubric"], " ")

    def test_unsupported_or_fabricated_evidence(self):
        fake = grade()
        fake["checks"][0]["quote"] = "not in the answer"
        for raw in (None, [], {}, fake, dict(grade(), points=100), grade(1), dict(grade(), checks=[])):
            with self.subTest(raw=raw), self.assertRaises(ProviderError):
                self.assess(raw)

    def test_balanced_reviewed_pool(self):
        ids = set()
        for topic, items in catalog().items():
            for item in items:
                rubric = item["rubric"]
                ids.add(rubric["bankId"])
                if item["type"] == "code":
                    self.assertRegex(item["question"], r"^[^\n]+\n```\w+\n[\s\S]+\n```$")
                self.assertEqual(rubric["maximum"], POINTS[rubric["difficulty"]])
                good = evaluate(self.agent, item["question"], item["answer"], rubric, rubric["accepted"][0])
                self.assertEqual(good["points"], rubric["maximum"])
                self.assertEqual(evaluate(self.agent, "", "", rubric, "clearly wrong")["points"], 0)
            for _ in range(5):
                questions, source = local_set([topic])
                self.assertEqual(source, "bank")
                self.assertEqual(len({q["question"] for q in questions}), 10)
                self.assertEqual(sum(q["type"] == "code" for q in questions), 4)
        self.assertEqual(len(ids), 64)
        self.assertNotIn("Java:196", ids)
        self.assertEqual(local_set(["unlisted"])[1], "general")
        empty = next(r for r in catalog()["python"] if r["rubric"]["bankId"] == "python:65")
        self.assertEqual(empty["answer"], "")
        self.assertEqual(evaluate(self.agent, "", "", empty["rubric"], "''")["points"], 10)

    def test_wrong_count_mix_and_duplicate_use_labeled_fallback(self):
        for bad in (None, [dict(generated()[0], question="...")] + generated()[1:],
                    [dict(generated()[0], criteria=["?", "Second"])] + generated()[1:],
                    generated()[:9], generated()[:9] + [generated()[8]],
                    [dict(q, type="theory") for q in generated()],
                    [dict(q, answer="") for q in generated()]):
            with patch.object(self.agent, "_call_llm", return_value=bad):
                items, source = self.agent.generate_interview(["SQL"], use_ai=True)
                self.assertEqual(source, "fallback_bank")
                self.assertEqual(len(items), 10)

    def test_redaction_dedup_and_no_invented_skills(self):
        resume = "Candidate Name\nprivate@example.test\n" + "irrelevant\n" * 400 + "Skills: Python, Elixir, JavaScript"
        with patch.object(self.agent, "_call_llm", return_value={"skills": ["python", "Elixir", "PHP"]}) as call:
            result = self.agent.parse_resume(resume)
            call.assert_not_called()
            self.assertEqual(result["skills"], ["Python", "JavaScript"])
            result = self.agent.parse_resume(resume, use_ai=True)
            self.assertEqual(result["skills"], ["Python", "JavaScript", "Elixir"])
            self.assertEqual(call.call_args.args[1], {"lists": "Python, Elixir, JavaScript"})

    def test_transient_errors_and_quota(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status_code = 200
        payload = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(grade())}]}}]}
        response.iter_content.return_value = [json.dumps(payload).encode()]
        with patch("backend.agent.requests.post", side_effect=[requests.Timeout(), response]) as post:
            self.assertEqual(self.agent.grade("Q", "R", ["A", "B"], "x"), grade())
            self.assertEqual(post.call_count, 2)
            self.assertNotIn("?key", post.call_args.args[0])
            self.assertEqual(post.call_args.kwargs["headers"]["x-goog-api-key"], "test")
        response.status_code = 429
        with patch("backend.agent.requests.post", return_value=response) as post:
            with self.assertRaisesRegex(ProviderError, "quota"):
                self.agent.grade("Q", "R", ["A", "B"], "x")
            self.assertEqual(post.call_count, 1)


class Grading(LocalApp):
    def setUp(self):
        super().setUp()
        self.session = self.login()
        self.headers = {"X-CSRF-Token": self.session["csrfToken"]}

    def interview(self, use_ai=False, skip_from=10):
        token = self.uploaded("Skills: SQL, sql")
        with patch.object(self.agent, "_call_llm", return_value={"theory": generated()[:6], "code": generated()[6:]}) as call:
            setup = self.post("attempts", {"resumeToken": token, "useAI": use_ai})
            self.aid = setup["id"]
            self.route = "attempts/" + self.aid
            attempt = self.post(self.route + "/start", {})
            self.assertEqual(call.call_count, int(use_ai))
        self.assertEqual(attempt["skills"], ["SQL"])
        self.assertEqual(len(attempt["questions"]), 10)
        self.assertNotIn("criteria", json.dumps(attempt))
        self.assertNotIn("Speeds up reads", json.dumps(attempt))
        for i, q in enumerate(attempt["questions"]):
            data = {"action": "skip", "revision": 0, "requestId": str(i)}
            if i < skip_from:
                data.update(action="answer", answer="faster reads, slower writes")
            self.check(self.client.put("/api/" + self.route + "/questions/" + q["id"] + "/submission",
                                       json=data, headers=self.headers), 200)

    def report(self):
        return self.check(self.client.get("/api/" + self.route + "/report"), 200)

    def drain(self):
        command = self.app.test_cli_runner().invoke(args=["grade-pending"])
        self.assertEqual(command.exit_code, 0, command.output)

    def test_explicit_consent(self):
        self.post("attempts", {"skills": ["SQL"], "useAI": "false", "requestId": "bad"}, 400)
        with patch("backend.app.extract_isolated", return_value="Skills: SQL") as extract, \
                patch.object(self.agent, "_call_llm", return_value={"skills": ["SQL"]}) as call:
            for consent, status in ((["true", "false"], 400), ("yes", 400), ("false", 200), ("true", 200)):
                response = self.client.post("/api/parse-resume", headers=self.headers,
                                            data={"useAI": consent, "resume": (io.BytesIO(b"x"), "sample.pdf")})
                self.check(response, status)
                self.assertEqual(call.call_count, int(consent == "true"))
            self.assertEqual(extract.call_count, 2)

    def test_resume_generation_categories_and_local_recovery(self):
        token = self.uploaded("Skills: Python, SQL")
        payload = {"resumeToken": token, "useAI": True}
        for reason in ("daily_limit", "quota", "timeout", "provider_rejected", "missing_language", "private@example.test"):
            with patch.object(self.agent, "_call_llm", side_effect=ProviderError(reason)) as call, \
                    self.assertLogs(self.app.logger, level="WARNING") as logs:
                result = self.client.post("/api/attempts", json=payload, headers=self.headers)
                self.assertEqual(result.status_code, 503)
                self.assertEqual(call.call_count, 1)
                category = "unavailable" if "@" in reason else reason
                self.assertEqual(result.json["code"], "generation_" + category)
                self.assertIn("reason=" + category, str(logs.output))
                for sensitive in ("private@example.test", token):
                    self.assertNotIn(sensitive, str(logs.output) + result.text)
        with patch.object(self.agent, "_call_llm") as call:
            local = self.post("attempts", dict(payload, useAI=False))
            self.assertEqual(local["questionSource"], "bank")
            self.assertFalse(local["useAI"])
            call.assert_not_called()

    def test_resume_schema_and_project_validation(self):
        profile = dict(topics=["Projects", "Experience", "Python", "SQL"], languages=["Python"],
                       projects="Atlas scheduler", experience="Built internal tools")
        rows = generated()
        rows[0].update(topic="Projects", question="How did you test Atlas?")
        rows[1].update(topic="Projects", question="What failure did you prevent?")
        rows[2].update(topic="Experience")
        rows[6].update(topic="Python", language="python", codeLines=["def job():", "", "    return 42"])
        data = dict(projects=rows[:2], experience=rows[2:3], theory=rows[3:6], code=rows[6:])
        with patch.object(self.agent, "_call_llm", return_value=data) as call:
            with self.assertRaisesRegex(ProviderError, "missing_projects"):
                self.agent.from_resume(profile)
            rows[1].update(question="How did Atlas handle a failure?")
            result, source = self.agent.from_resume(profile)
            self.assertEqual(source, "gemini")
            self.assertEqual([q["type"] for q in result], ["theory"] * 6 + ["code"] * 4)
            schema = call.call_args.args[2]["properties"]
            for key, count in {"projects": 2, "experience": 1, "theory": 3, "code": 4}.items():
                self.assertEqual(schema[key]["minItems"], count)
                self.assertEqual(schema[key]["maxItems"], count)
            self.assertTrue({"language", "codeLines"}.issubset(schema["code"]["items"]["required"]))
            self.assertNotIn("codeLines", schema["theory"]["items"]["properties"])
            self.assertIn("\n```python\ndef job():\n\n    return 42\n```", result[6]["question"])
            for malformed in ([], [""], [None], ["```"], ["line"] * 41, "no array"):
                rows[6]["codeLines"] = malformed
                with self.assertRaisesRegex(ProviderError, "invalid_code"):
                    self.agent.from_resume(profile)
            data["code"].pop()
            with self.assertRaisesRegex(ProviderError, "invalid_sections"):
                self.agent.from_resume(profile)

    def test_resume_scope_grounding_privacy_and_retry(self):
        token = self.uploaded("Full Name\nLanguages: Python\nSkills: SQL, Docker\nProjects\n"
                              "Atlas - built a scheduler in Python\nemail: private@example.test\n"
                              "Education\nPrivate school")
        other = self.app.test_client()
        self.login("002", other)
        request = {"resumeToken": token, "useAI": True}
        self.post("attempts", request, 400, client=other)
        self.post("attempts", dict(request, resumeToken="invalid"), 400)
        self.post("attempts", dict(request, skills=["Rust"]), 400)
        self.post("attempts", {"requestId": "manual", "skills": ["Python"]}, 400)
        from backend.services.profile import read_receipt
        from backend.api import ApiError
        with self.app.test_request_context(), patch("itsdangerous.timed.TimestampSigner.get_timestamp", return_value=9999999999):
            with self.assertRaises(ApiError):
                read_receipt(token)
        questions = generated()
        sections = {"projects": questions[:2], "theory": questions[2:6], "code": questions[6:]}
        with patch.object(self.agent, "_call_llm", return_value=sections) as call:
            self.post("attempts", request, 503)
            for i in range(2):
                questions[i].update(topic="Projects", question=f"Which Atlas scheduler tradeoff {i}?")
            questions[2]["topic"] = "Python"
            setup = self.post("attempts", request)
            self.assertEqual(self.post("attempts", request)["id"], setup["id"])
            self.assertEqual(call.call_count, 2)
            profile = call.call_args.args[1]
            self.assertIn("Atlas", profile["projects"])
            self.assertIn("Python", profile["languages"])
            self.assertNotIn("private", str(profile).lower())
            self.assertNotIn("Full Name", str(profile))
        path = "attempts/" + setup["id"]
        self.assertEqual(self.check(self.client.get("/api/" + path), 200)["questions"], [])
        active = self.post(path + "/start", {})
        self.assertIn("Atlas", active["questions"][0]["question"])
        self.assertNotIn("criteria", str(active))

    def test_all_skipped(self):
        self.interview(skip_from=0)
        self.assertEqual(self.report()["score"], 0)
        self.assertEqual(self.report()["skipped"], 10)

    def test_local_grading_and_replay(self):
        self.interview()
        self.assertIsNone(self.report()["score"])
        self.drain()
        report = self.report()
        self.assertEqual(report["score"], 0)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(self.post(self.route + "/grade", {}), {"processed": False})
        self.assertEqual(self.report(), report)

    def test_partial_weight_and_hidden_score(self):
        self.interview(True, skip_from=2)
        other = self.app.test_client()
        self.login("002", other)
        self.post(self.route + "/grade", {}, 404, client=other)
        with patch.object(self.agent, "grade", return_value=grade()):
            self.post(self.route + "/grade", {})
            self.assertIsNone(self.report()["score"])
            self.drain()
        report = self.report()
        self.assertEqual(report["score"], 10)
        self.assertEqual(report["maximum"], 100)
        self.assertEqual(report["answers"][0]["evidence"], ["faster"])
        self.assertEqual(report["answers"][0]["missing"], ["Explain extra work when writing"])

    def test_all_unavailable_then_retry(self):
        self.interview(True)
        with patch.object(self.agent, "grade", side_effect=ProviderError("quota")):
            self.drain()
        report = self.report()
        self.assertEqual(report["failed"], 10)
        self.assertIsNone(report["score"])
        self.assertEqual(report["status"], "grading_failed")
        self.assertEqual(self.post(self.route + "/retry-grading", {})["queued"], 10)
        with patch.object(self.agent, "grade", return_value=grade(True, True)):
            self.drain()
        self.assertEqual(self.report()["score"], 100)

    def test_retry_limit_preserves_answers(self):
        self.interview(True, skip_from=1)
        with patch.object(self.agent, "grade", side_effect=ProviderError("quota")) as grader:
            for remaining in (1, 1, 0):
                self.drain()
                self.assertEqual(self.post(self.route + "/retry-grading", {})["queued"], remaining)
            self.assertEqual(grader.call_count, 3)
        report = self.report()
        self.assertFalse(report["retryable"])
        self.assertIsNone(report["score"])
        self.assertEqual(report["answers"][0]["user_answer"], "faster reads, slower writes")

    def test_daily_limit_keeps_grading_retries_available(self):
        self.interview(True, skip_from=1)
        with patch.object(self.agent, "grade", side_effect=ProviderError("daily_limit")):
            for _ in range(3):
                self.drain()
                report = self.report()
                self.assertEqual(report["answers"][0]["error"], "daily_limit")
                self.assertTrue(report["retryable"])
                self.assertIsNone(report["score"])
                self.assertEqual(self.post(self.route + "/retry-grading", {})["queued"], 1)
        with patch.object(self.agent, "grade", return_value=grade()):
            self.drain()
        self.assertEqual(self.report()["score"], 5)

    def test_lease_recovered_after_worker_exit(self):
        self.interview(True, skip_from=1)
        with self.app.app_context():
            self.assertIsNotNone(claim())
            self.assertFalse(process_one())
            db().execute("UPDATE grading_jobs SET lease_until = 1")
            with patch.object(self.agent, "grade", return_value=grade()):
                self.assertTrue(process_one())
        self.assertEqual(self.report()["score"], 5)

    def test_concurrent_workers(self):
        self.interview(True, skip_from=1)
        gate = Barrier(2)

        def work(_):
            with self.app.app_context():
                gate.wait(timeout=5)
                return process_one()

        with patch.object(self.agent, "grade", return_value=grade()) as grader, ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(work, range(2))), 1)
            self.assertEqual(grader.call_count, 1)
        self.assertEqual(self.report()["score"], 5)
