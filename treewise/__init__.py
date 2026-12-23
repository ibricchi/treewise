"""Treewise — a tiny payment splitting app backed by JSON files."""

from __future__ import annotations

import os
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from . import currency
from .admin_routes import admin_api_bp
from .errors import AppError
from .routes import api_bp
from .storage import Store

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BASE_DIR / "web"


def _load_or_create_secret(data_dir: Path) -> str:
    """Keep a stable secret so sessions survive restarts (and stay private)."""
    path = data_dir / ".secret_key"
    try:
        secret = path.read_text(encoding="utf-8").strip()
        if len(secret) >= 32:
            return secret
    except FileNotFoundError:
        pass
    secret = secrets.token_hex(32)
    path.write_text(secret + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return secret


def create_app(
    data_dir: str | os.PathLike | None = None, *, currency_catalog=None
) -> Flask:
    app = Flask(__name__, static_folder=str(WEB_DIR), static_url_path="/static")

    data_path = Path(data_dir or os.environ.get("TREEWISE_DATA_DIR") or BASE_DIR / "data")
    data_path.mkdir(parents=True, exist_ok=True)

    store = Store(data_path)
    app.extensions["treewise_store"] = store

    catalog = currency_catalog or currency.CurrencyCatalog()
    if not catalog.loaded and not catalog.load():
        app.logger.warning(
            "could not fetch supported currencies from exchange rate API at startup"
        )
    app.extensions["treewise_currencies"] = catalog
    app.config.update(
        SECRET_KEY=_load_or_create_secret(data_path),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        MAX_CONTENT_LENGTH=1024 * 1024,
    )
    app.json.sort_keys = False

    app.register_blueprint(api_bp)
    app.register_blueprint(admin_api_bp)

    @app.get("/")
    def index():
        return send_from_directory(WEB_DIR, "index.html")

    @app.get("/admin")
    @app.get("/admin/")
    def admin_page():
        return send_from_directory(WEB_DIR, "admin.html")

    @app.get("/manifest.json")
    def manifest():
        response = send_from_directory(
            WEB_DIR, "manifest.json", mimetype="application/manifest+json"
        )
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/sw.js")
    def service_worker():
        response = send_from_directory(
            WEB_DIR, "sw.js", mimetype="application/javascript"
        )
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Service-Worker-Allowed"] = "/"
        return response

    @app.get("/icons/<path:filename>")
    def icons(filename):
        return send_from_directory(str(WEB_DIR / "icons"), filename, max_age=86400)

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    @app.errorhandler(AppError)
    def handle_app_error(err: AppError):
        return jsonify({"error": err.message}), err.status

    @app.errorhandler(HTTPException)
    def handle_http_error(err: HTTPException):
        if request.path.startswith("/api/"):
            return jsonify({"error": err.description or err.name}), err.code
        return err

    return app
