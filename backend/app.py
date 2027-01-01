"""Same-origin web application and protected interview endpoints."""

from flask import Flask, g, redirect, request, send_from_directory

from .agent import InterviewAgent
from .api import ApiError, install_errors, reply
from .attempts import install_attempts
from .database import install_database
from .legacy import install_legacy
from .config import PROJECT_ROOT, settings
from .identity import install_identity
from .services.resume_parser import ResumeParsingError
from .services.upload import extract_isolated
from .services.grading import install_grading

FRONTEND = PROJECT_ROOT / "frontend"
PAGES = {"login", "selection", "instruction", "interview", "result", "history"}


def create_app(test_config=None):
    app = Flask(__name__, static_folder=None)
    app.config.update(settings(test_config or {}))
    state = app.config["STATE_DIR"]
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    interviewer = InterviewAgent(app.config["GEMINI_API_KEY"], app.config["GEMINI_MODEL"])
    app.extensions["interviewer"] = interviewer
    install_errors(app)
    install_database(app)
    install_identity(app)
    install_attempts(app)
    install_grading(app)
    install_legacy(app)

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

    @app.post("/api/parse-resume")
    def parse_resume():
        if request.mimetype != "multipart/form-data":
            raise ApiError(415, "multipart_required", "Upload a PDF or DOCX using multipart/form-data.")
        if list(request.files) != ["resume"] or len(request.files.getlist("resume")) != 1 or request.form.keys() - {"useAI"}:
            raise ApiError(400, "invalid_upload", "Upload exactly one resume.")
        if request.form.getlist("useAI") not in ([], ["true"], ["false"]):
            raise ApiError(400, "invalid_consent", "Select whether to use AI.")
        try:
            text = extract_isolated(request.files["resume"])
        except ResumeParsingError as error:
            raise ApiError(error.status_code, "invalid_resume", str(error)) from None
        result = interviewer.parse_resume(text, use_ai=request.form.get("useAI") == "true")
        skills = result.get("skills") if isinstance(result, dict) else None
        if not isinstance(skills, list) or len(skills) > 10 or any(
            not isinstance(skill, str) or not skill.strip() or len(skill) > 80 for skill in skills
        ):
            raise ApiError(502, "bad_skills", "Resume analysis returned invalid skills.")
        if not skills:
            raise ApiError(422, "no_skills", "No technical skills could be identified.")
        return reply({"skills": skills, "source": result.get("source", "local")}, "Resume analyzed successfully.")

    return app


if __name__ == "__main__":
    # The standalone command is deliberately loopback-only. WSGI uses create_app().
    create_app({"AUTH_MODE": "local"}).run(host="127.0.0.1", port=5000, debug=False)
