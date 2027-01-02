"""Common JSON contract and input validation."""
import secrets

from flask import g, jsonify, request
from werkzeug.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status, code, message):
        self.status = status
        self.code = code
        self.message = message


def reply(data=None, message="OK", status=200, code=None):
    g.error_code = code
    return jsonify(success=status < 400, message=message, data=data,
                   code=code, requestId=g.request_id), status


def install_errors(app):
    @app.before_request
    def identify():
        g.request_id = secrets.token_hex(12)

    @app.errorhandler(ApiError)
    def expected(error):
        return reply(None, error.message, error.status, error.code)

    @app.errorhandler(HTTPException)
    def http_error(error):
        if not hasattr(g, "request_id"):
            identify()
        return reply(None, error.name, error.code, f"http_{error.code}")

    @app.errorhandler(Exception)
    def unexpected(error):
        if not hasattr(g, "request_id"):
            identify()
        app.logger.error("request=%s error=%s", g.request_id, type(error).__name__)
        return reply(None, "Service temporarily unavailable.", 500, "internal_error")


def body(*allowed):
    if not request.is_json:
        raise ApiError(415, "json_required", "Content-Type must be application/json.")
    value = request.get_json(silent=True)
    if not isinstance(value, dict) or value.keys() - set(allowed):
        raise ApiError(400, "invalid_body", "Invalid JSON object or unexpected fields.")
    return value


def field(value, name, limit, *, allow_empty=False):
    if (not isinstance(value, str) or len(value) > limit or
            (not allow_empty and not value.strip()) or "\x00" in value or
            any(0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise ApiError(400, "invalid_field", f"Invalid {name}.")
    return value.strip()
