"""Same-origin web application and protected interview endpoints."""

from flask import Flask, g, redirect, request, send_from_directory

from .agent import InterviewAgent
from .api import ApiError, install_errors, reply
from .attempts import install_attempts
from .database import install_database
from .legacy import install_legacy
from .config import PROJECT_ROOT, settings
from .identity import install_identity
from .install_vision import TARGET, ASSETS
from .services.profile import extract_profile, issue_receipt
from .services.questions import ALIASES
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
        scripts = "'self' 'wasm-unsafe-eval'" if request.path == "/vision-worker.js" else "'self'"
        response.headers.update({
            "X-Request-ID": g.request_id,
            "Cache-Control": "private, max-age=86400" if request.endpoint == "vision_asset" and response.status_code == 200 else "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(self), microphone=(self), geolocation=()",
            "Content-Security-Policy": (
                f"default-src 'none'; script-src {scripts}; connect-src 'self'; worker-src 'self'; "
                "style-src 'self'; "
                "font-src 'self'; img-src 'self'; media-src 'self' blob:; "
                "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
            ),
        })
        return response

    @app.get("/")
    def home():
        return redirect("/login.html")

    @app.get("/camera/<name>")
    def vision_asset(name):
        if name not in ASSETS:
            raise ApiError(404, "not_found", "Asset not found.")
        mime = "text/javascript" if name.endswith((".mjs", ".js")) else (
            "application/wasm" if name.endswith(".wasm") else "application/octet-stream")
        return send_from_directory(TARGET, name, mimetype=mime)

    @app.get("/assets/<name>")
    def design_asset(name):
        # Only public design resources, never arbitrary project files.
        if name not in {"start.css", "studio.css", "reports.css", "theme.js", "logo.svg", "icons.svg",
                        "wave.svg", "inter.woff2", "plus-jakarta-sans.woff2", "jetbrains-mono.woff2"}:
            raise ApiError(404, "not_found", "Asset not found.")
        return send_from_directory(FRONTEND / "assets", name)

    @app.get("/practice.css")
    def stylesheet():
        return send_from_directory(FRONTEND, "practice.css")

    @app.get("/<name>.html")
    @app.get("/<name>.js")
    def page(name):
        suffix = request.path.rsplit(".", 1)[1]
        if name not in PAGES and not (name in {"api", "media", "presence", "vision-worker", "ui"} and suffix == "js"):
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
        profile = extract_profile(text, skills)
        return reply({"skills": profile["topics"], "source": result.get("source", "local"),
                      "localPracticeAvailable": any(t.casefold() in ALIASES for t in profile["topics"]),
                      "profile": profile, "resumeToken": issue_receipt(profile)}, "Résumé ready.")

    return app


if __name__ == "__main__":
    # The standalone command is deliberately loopback-only. WSGI uses create_app().
    create_app({"AUTH_MODE": "local"}).run(host="127.0.0.1", port=5000, debug=False)
