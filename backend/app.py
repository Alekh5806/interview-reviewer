"""Same-origin web application and protected interview endpoints."""
import json
import os
import tempfile
from threading import Lock

from flask import Flask, g, redirect, request, send_from_directory

from .agent import InterviewAgent
from .api import ApiError, body, field, install_errors, reply
from .config import PROJECT_ROOT, settings
from .identity import install_identity
from .services.resume_parser import ResumeParsingError
from .services.upload import extract_isolated

FRONTEND = PROJECT_ROOT / "frontend"
PAGES = {"login", "selection", "instruction", "interview", "result"}


def create_app(test_config=None):
    app = Flask(__name__, static_folder=None)
    app.config.update(settings(test_config or {}))
    state = app.config["STATE_DIR"]
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    interviewer = InterviewAgent(app.config["GEMINI_API_KEY"])
    app.extensions["interviewer"] = interviewer
    install_errors(app)
    install_identity(app)

    @app.after_request
    def secure(response):
        response.headers.update({
            "X-Request-ID": g.request_id,
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(self), microphone=(self), geolocation=()",
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'self'; connect-src 'self'; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; "
                "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
            ),
        })
        return response

    @app.get("/")
    def home():
        return redirect("/login.html")

    @app.get("/<name>.html")
    @app.get("/<name>.js")
    def page(name):
        suffix = request.path.rsplit(".", 1)[1]
        if name not in PAGES and not (name == "api" and suffix == "js"):
            raise ApiError(404, "not_found", "Page not found.")
        return send_from_directory(FRONTEND, f"{name}.{suffix}")

    # Transitional per-owner JSON storage until the Phase 2 attempt migration.
    history_lock = Lock()

    def history_file():
        return state / f"{g.owner}.json"

    def read_history():
        path = history_file()
        if not path.exists():
            return []
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            raise ValueError("Invalid history format")
        return rows

    def write_history(rows):
        stream = tempfile.NamedTemporaryFile(dir=state, delete=False, mode="w", encoding="utf-8")
        try:
            with stream:
                json.dump(rows, stream)
            os.replace(stream.name, history_file())
        finally:
            if os.path.exists(stream.name):
                os.unlink(stream.name)

    @app.get("/api/history")
    def history():
        with history_lock:
            return reply(read_history())

    @app.post("/api/clear-session")
    def clear_session():
        body()
        with history_lock:
            write_history([])
        return reply({"status": "cleared"}, "Interview history cleared.")

    @app.post("/api/generate-questions")
    def generate():
        data = body("skills", "persona")
        skills = data.get("skills")
        if not isinstance(skills, list) or not 1 <= len(skills) <= 10:
            raise ApiError(400, "invalid_skills", "Select between one and ten skills.")
        skills = [field(skill, "skill", 80) for skill in skills]
        persona = data.get("persona", "Formal")
        if persona not in ("Formal", "Friendly"):
            raise ApiError(400, "invalid_persona", "Select Formal or Friendly.")
        questions = interviewer.generate_interview(skills, persona)
        if not isinstance(questions, list) or not 1 <= len(questions) <= 10 or any(
            not isinstance(item, dict) or not isinstance(item.get("question"), str)
            or not item["question"].strip() or len(item["question"]) > 2000
            or not isinstance(item.get("answer", ""), str) or len(item.get("answer", "")) > 4000
            for item in questions
        ):
            raise ApiError(502, "bad_questions", "Question generation returned an invalid response.")
        return reply([{"question": item["question"], "answer": item.get("answer", "")}
                      for item in questions])

    @app.post("/api/evaluate-answer")
    def evaluate():
        data = body("question", "userAnswer", "expectedAnswer")
        question = field(data.get("question"), "question", 2000)
        answer = field(data.get("userAnswer"), "answer", 10000)
        expected = field(data.get("expectedAnswer", ""), "reference", 4000, allow_empty=True)
        # The current agent has no grading method. Never represent a saved answer as graded.
        skipped = answer == "SKIPPED"
        feedback = "Question skipped by candidate." if skipped else "Evaluation unavailable."
        with history_lock:
            rows = read_history()
            rows.append({"question": question, "user_answer": answer,
                         "expected_answer": expected, "evaluation": feedback})
            write_history(rows)
        return reply({"evaluation": feedback, "graded": False}, "Answer saved.")

    @app.post("/api/parse-resume")
    def parse_resume():
        if request.mimetype != "multipart/form-data":
            raise ApiError(415, "multipart_required", "Upload a PDF or DOCX using multipart/form-data.")
        if list(request.files) != ["resume"] or len(request.files.getlist("resume")) != 1 or request.form:
            raise ApiError(400, "invalid_upload", "Upload exactly one resume.")
        try:
            text = extract_isolated(request.files["resume"])
        except ResumeParsingError as error:
            raise ApiError(error.status_code, "invalid_resume", str(error)) from None
        result = interviewer.parse_resume(text)
        skills = result.get("skills") if isinstance(result, dict) else None
        if not isinstance(skills, list) or len(skills) > 10 or any(
            not isinstance(skill, str) or not skill.strip() or len(skill) > 80 for skill in skills
        ):
            raise ApiError(502, "bad_skills", "Resume analysis returned invalid skills.")
        if not skills:
            raise ApiError(422, "no_skills", "No technical skills could be identified.")
        return reply({"skills": skills, "experience_level": None}, "Resume analyzed successfully.")

    return app


if __name__ == "__main__":
    # The standalone command is deliberately loopback-only. WSGI uses create_app().
    create_app({"AUTH_MODE": "local"}).run(host="127.0.0.1", port=5000, debug=False)
