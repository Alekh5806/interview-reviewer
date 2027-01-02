"""Configuration without import-time network, secret or file dependencies."""
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
import psycopg
from psycopg.conninfo import conninfo_to_dict

MODEL = "gemini-3.1-flash-lite"

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
MAX_RESUME_SIZE_BYTES = 5 * 1024 * 1024
ALLOWED_RESUME_EXTENSIONS = {".pdf", ".docx"}


def settings(overrides):
    testing = overrides.get("TESTING", False)
    if not testing and os.getenv("APP_ENV", "development") == "development":
        load_dotenv(PROJECT_ROOT / ".env")
    config = {
        "APP_ENV": "development" if testing else os.getenv("APP_ENV", "development"),
        "TRUSTED_PROXY_HOPS": 0 if testing else int(os.getenv("TRUSTED_PROXY_HOPS", "0")),
        "AUTH_MODE": os.getenv("AUTH_MODE", "oidc"),
        "SECRET_KEY": os.getenv("SESSION_SECRET"),
        "GEMINI_API_KEY": None if overrides.get("TESTING") else os.getenv("GEMINI_API_KEY"),
        "GEMINI_DAILY_CALL_LIMIT": 0 if testing else int(os.getenv("GEMINI_DAILY_CALL_LIMIT", "0")),
        "GEMINI_MODEL": MODEL if overrides.get("TESTING") else os.getenv("GEMINI_MODEL", MODEL),
        "OIDC_ISSUER": os.getenv("OIDC_ISSUER", ""),
        "OIDC_CLIENT_ID": os.getenv("OIDC_CLIENT_ID"),
        "OIDC_CLIENT_SECRET": os.getenv("OIDC_CLIENT_SECRET"),
        "PUBLIC_ORIGIN": os.getenv("PUBLIC_ORIGIN", ""),
        "DATABASE_URL": None,
        "DB_POOL_SIZE": 0 if testing else int(os.getenv("DB_POOL_SIZE", "0")),
        "OPS_LOG": False,
        "RETENTION_DAYS": 90 if overrides.get("TESTING") else int(os.getenv("RETENTION_DAYS", "90")),
        "STATE_DIR": PROJECT_ROOT / "instance",
        "ROSTER": BACKEND_DIR / "Users.xlsx",
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "PERMANENT_SESSION_LIFETIME": 3600,
        "MAX_CONTENT_LENGTH": MAX_RESUME_SIZE_BYTES + 65536,
        "MAX_FORM_PARTS": 3,
        "MAX_FORM_MEMORY_SIZE": 128 * 1024,
    }
    config.update(overrides)
    if config["APP_ENV"] not in {"development", "staging", "production"}:
        raise RuntimeError("APP_ENV must be development, staging or production.")
    if not 0 <= config["DB_POOL_SIZE"] <= 32 or config["TRUSTED_PROXY_HOPS"] not in (0, 1):
        raise RuntimeError("DB_POOL_SIZE must be 0–32 and TRUSTED_PROXY_HOPS must be 0 or 1.")
    if config["APP_ENV"] != "development":
        if config["AUTH_MODE"] != "oidc" or config.get("DEBUG") or os.getenv("FLASK_DEBUG", "0") != "0":
            raise RuntimeError("Staging and production require OIDC with debug disabled.")
        if config["GEMINI_API_KEY"] and config["GEMINI_DAILY_CALL_LIMIT"] <= 0:
            raise RuntimeError("Set an approved GEMINI_DAILY_CALL_LIMIT before enabling hosted Gemini.")
        config.update(OPS_LOG=True, DEBUG=False)
    if not config.get("TESTING") and "DATABASE_URL" not in overrides:
        name = "LOCAL_DATABASE_URL" if config["AUTH_MODE"] == "local" else "DATABASE_URL"
        config["DATABASE_URL"] = os.getenv(name)
    if config["DATABASE_URL"] and not config["DATABASE_URL"].startswith(("postgresql://", "postgres://")):
        raise RuntimeError("DATABASE_URL must be a PostgreSQL connection URL.")
    if not 1 <= config["RETENTION_DAYS"] <= 3650:
        raise RuntimeError("RETENTION_DAYS must be between 1 and 3650.")
    if config["AUTH_MODE"] == "local":
        if config["TRUSTED_PROXY_HOPS"]:
            raise RuntimeError("Local sign-in must never trust a proxy.")
        config.update(
            SECRET_KEY=secrets.token_hex(32),
            TRUSTED_HOSTS=["127.0.0.1", "localhost"],
            SESSION_COOKIE_NAME="reviewer_local",
            SESSION_COOKIE_SECURE=False,
        )
    elif config["AUTH_MODE"] == "oidc":
        if not testing and config["APP_ENV"] == "development":
            raise RuntimeError("Set APP_ENV to staging or production for hosted mode.")
        if not config["DATABASE_URL"] and not overrides.get("TESTING"):
            raise RuntimeError("Hosted mode requires a dedicated PostgreSQL DATABASE_URL.")
        if config["APP_ENV"] != "development":
            try:
                options = conninfo_to_dict(config["DATABASE_URL"] or "")
            except psycopg.Error:
                raise RuntimeError("Invalid hosted PostgreSQL configuration.") from None
            if (options.get("sslmode") != "verify-full" or not options.get("dbname")
                    or not options.get("host") or options["host"].startswith("/")):
                raise RuntimeError("Hosted PostgreSQL needs a database, host and sslmode=verify-full.")
        if (len(config["SECRET_KEY"] or "") < 32 or
                not config["OIDC_CLIENT_ID"] or not config["OIDC_CLIENT_SECRET"]):
            raise RuntimeError("Set OIDC client credentials and a random SESSION_SECRET (32+ characters).")
        origin = urlsplit(config["PUBLIC_ORIGIN"])
        issuer = urlsplit(config["OIDC_ISSUER"])
        for url in (origin, issuer):
            if (url.scheme != "https" or not url.hostname or url.username is not None or url.query or url.fragment
                    or any(c.isspace() for c in url.netloc) or url.port == 0):
                raise RuntimeError("Set valid HTTPS PUBLIC_ORIGIN and OIDC_ISSUER.")
        if origin.path:
            raise RuntimeError("PUBLIC_ORIGIN must not include a path or trailing slash.")
        config.update(TRUSTED_HOSTS=[origin.hostname], SESSION_COOKIE_NAME="__Host-reviewer",
                      SESSION_COOKIE_SECURE=True)
    else:
        raise RuntimeError("AUTH_MODE must be local or oidc.")
    return config
