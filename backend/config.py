"""Configuration without import-time network, secret or file dependencies."""
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

MODEL = "gemini-3.1-flash-lite"

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
MAX_RESUME_SIZE_BYTES = 5 * 1024 * 1024
ALLOWED_RESUME_EXTENSIONS = {".pdf", ".docx"}


def settings(overrides):
    if not overrides.get("TESTING"):
        load_dotenv(PROJECT_ROOT / ".env")
    config = {
        "AUTH_MODE": os.getenv("AUTH_MODE", "oidc"),
        "SECRET_KEY": os.getenv("SESSION_SECRET"),
        "GEMINI_API_KEY": None if overrides.get("TESTING") else os.getenv("GEMINI_API_KEY"),
        "GEMINI_MODEL": MODEL if overrides.get("TESTING") else os.getenv("GEMINI_MODEL", MODEL),
        "OIDC_ISSUER": os.getenv("OIDC_ISSUER", ""),
        "OIDC_CLIENT_ID": os.getenv("OIDC_CLIENT_ID"),
        "OIDC_CLIENT_SECRET": os.getenv("OIDC_CLIENT_SECRET"),
        "PUBLIC_ORIGIN": os.getenv("PUBLIC_ORIGIN", ""),
        "DATABASE_URL": None,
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
    if not config.get("TESTING") and "DATABASE_URL" not in overrides:
        name = "LOCAL_DATABASE_URL" if config["AUTH_MODE"] == "local" else "DATABASE_URL"
        config["DATABASE_URL"] = os.getenv(name)
    if config["DATABASE_URL"] and not config["DATABASE_URL"].startswith(("postgresql://", "postgres://")):
        raise RuntimeError("DATABASE_URL must be a PostgreSQL connection URL.")
    if not 1 <= config["RETENTION_DAYS"] <= 3650:
        raise RuntimeError("RETENTION_DAYS must be between 1 and 3650.")
    if config["AUTH_MODE"] == "local":
        config.update(
            SECRET_KEY=secrets.token_hex(32),
            TRUSTED_HOSTS=["127.0.0.1", "localhost"],
            SESSION_COOKIE_NAME="reviewer_local",
            SESSION_COOKIE_SECURE=False,
        )
    elif config["AUTH_MODE"] == "oidc":
        if not config["DATABASE_URL"] and not overrides.get("TESTING"):
            raise RuntimeError("Hosted mode requires a dedicated PostgreSQL DATABASE_URL.")
        if (len(config["SECRET_KEY"] or "") < 32 or
                not config["OIDC_CLIENT_ID"] or not config["OIDC_CLIENT_SECRET"]):
            raise RuntimeError("Set OIDC client credentials and a random SESSION_SECRET (32+ characters).")
        origin = urlsplit(config["PUBLIC_ORIGIN"])
        issuer = urlsplit(config["OIDC_ISSUER"])
        for url in (origin, issuer):
            if url.scheme != "https" or not url.hostname or url.username or url.query or url.fragment:
                raise RuntimeError("Set valid HTTPS PUBLIC_ORIGIN and OIDC_ISSUER.")
        if origin.path:
            raise RuntimeError("PUBLIC_ORIGIN must not include a path or trailing slash.")
        config.update(TRUSTED_HOSTS=[origin.hostname], SESSION_COOKIE_NAME="__Host-reviewer",
                      SESSION_COOKIE_SECURE=True)
    else:
        raise RuntimeError("AUTH_MODE must be local or oidc.")
    return config
