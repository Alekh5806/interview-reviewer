"""Same-origin web application and protected interview endpoints."""

import re

from flask import Flask, g, redirect, request, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from .agent import InterviewAgent
from .api import ApiError, install_errors, reply
from .attempts import install_attempts
from .database import install_database
from .legacy import install_legacy
from .bundle import FRONTEND, PAGES, DESIGN, MODULES
from .config import settings
from .identity import install_identity
from .operations import install_operations
from .install_vision import TARGET, ASSETS
from .services.profile import extract_profile, issue_receipt
from .services.questions import ALIASES
from .services.resume_parser import ResumeParsingError
from .services.upload import extract_isolated
from .services.grading import install_grading


def create_app(test_config=None):
    app = Flask(__name__, static_folder=None)
    app.config.update(settings(test_config or {}))
    if app.config["TRUSTED_PROXY_HOPS"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0, x_port=0, x_prefix=0)
    if not app.config["DATABASE_URL"]:
        app.config["STATE_DIR"].mkdir(mode=0o700, parents=True, exist_ok=True)
    interviewer = InterviewAgent(app.config["GEMINI_API_KEY"], app.config["GEMINI_MODEL"])
    app.extensions["interviewer"] = interviewer
    frontend = app.config.get("FRONTEND", FRONTEND)
    manifest = frontend / "release.txt"
    prefix = ""
    if manifest.exists():
        version = manifest.read_text(encoding="ascii")
        if not re.fullmatch("[a-f0-9]{24}", version):
            raise RuntimeError("Invalid frontend release.")
        prefix = "/static/" + version
    install_errors(app)
    install_operations(app)
    install_database(app)
    install_identity(app)
    install_attempts(app)
    install_grading(app)
    install_legacy(app)

    @app.after_request
    def secure(response):
        if app.config["AUTH_MODE"] == "oidc":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        scripts = "'self' 'wasm-unsafe-eval'" if request.path == prefix + "/vision-worker.js" else "'self'"
        cache = "no-store"
        if request.endpoint in {"vision_asset", "design_asset", "module", "stylesheet"} and response.status_code in {200, 304}:
            if prefix:
                cache = "public, max-age=31536000, immutable"
            elif request.endpoint == "vision_asset":
                cache = "private, max-age=86400"
        response.headers.update({
            "X-Request-ID": g.request_id,
            "Cache-Control": cache,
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

    @app.get(prefix + "/camera/<name>")
    def vision_asset(name):
        if name not in ASSETS:
            raise ApiError(404, "not_found", "Asset not found.")
        mime = "text/javascript" if name.endswith((".mjs", ".js")) else (
            "application/wasm" if name.endswith(".wasm") else "application/octet-stream")
        return send_from_directory(TARGET, name, mimetype=mime)

    @app.get(prefix + "/assets/<name>")
    def design_asset(name):
        # Only public design resources, never arbitrary project files.
        if name not in DESIGN:
            raise ApiError(404, "not_found", "Asset not found.")
        return send_from_directory(frontend / "assets", name)

    @app.get(prefix + "/practice.css")
    def stylesheet():
        return send_from_directory(frontend, "practice.css")

    @app.get("/<name>.html")
    def page(name):
        if name not in PAGES:
            raise ApiError(404, "not_found", "Page not found.")
        return send_from_directory(frontend, name + ".html")

    @app.get(prefix + "/<name>.js")
    def module(name):
        if name not in MODULES:
            raise ApiError(404, "not_found", "Module not found.")
        return send_from_directory(frontend, name + ".js")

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
        g.source = result.get("source", "local")
        profile = extract_profile(text, skills)
        return reply({"skills": profile["topics"], "source": result.get("source", "local"),
                      "localPracticeAvailable": any(t.casefold() in ALIASES for t in profile["topics"]),
                      "profile": profile, "resumeToken": issue_receipt(profile)}, "Résumé ready.")

    return app


if __name__ == "__main__":
    # The standalone command is deliberately loopback-only. WSGI uses create_app().
    create_app({"AUTH_MODE": "local"}).run(host="127.0.0.1", port=5000, debug=False)
