"""Hosted workers and one-off jobs share this entry point."""

import os

from .app import create_app
from .bundle import FRONTEND


def hosted_app():
    if os.getenv("APP_ENV") not in {"staging", "production"} or os.getenv("AUTH_MODE", "oidc") != "oidc":
        raise RuntimeError("Set APP_ENV to staging or production and use OIDC.")
    if not (FRONTEND / "release.txt").is_file():
        raise RuntimeError("Missing release assets.")
    return create_app()


app = hosted_app()
