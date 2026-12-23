"""Admin API: first-run setup, login, and ledger listing."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request, session

from . import admin as admin_service
from .errors import InvalidInput, Unauthorized

admin_api_bp = Blueprint("admin_api", __name__, url_prefix="/api/admin")


def _store():
    return current_app.extensions["treewise_store"]


def _json_body() -> dict:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise InvalidInput("expected a JSON object")
    return body


def _current_admin() -> dict | None:
    username = session.get("admin")
    if not isinstance(username, str) or not username:
        return None
    record = admin_service.load_admin(_store())
    if record is None or record["username"].lower() != username.lower():
        return None
    return admin_service.public_admin(record)


def _require_admin() -> dict:
    record = _current_admin()
    if record is None:
        raise Unauthorized("admin login required")
    return record


@admin_api_bp.get("/status")
def status():
    store = _store()
    exists = admin_service.load_admin(store) is not None
    record = _current_admin()
    return jsonify(
        {
            "setup_required": not exists,
            "authenticated": record is not None,
            "username": record["username"] if record else None,
        }
    )


@admin_api_bp.post("/setup")
def setup():
    body = _json_body()
    created = admin_service.create_admin(_store(), body)
    session["admin"] = created["username"]
    session.permanent = True
    return jsonify(created), 201


@admin_api_bp.post("/login")
def login():
    body = _json_body()
    store = _store()
    if admin_service.load_admin(store) is None:
        raise Unauthorized("admin account has not been created")
    user = admin_service.authenticate(store, body.get("username", ""), body.get("password", ""))
    if user is None:
        raise Unauthorized("invalid username or password")
    session["admin"] = user["username"]
    session.permanent = True
    return jsonify(user)


@admin_api_bp.post("/logout")
def logout():
    session.pop("admin", None)
    return jsonify({"ok": True})


@admin_api_bp.get("/ledgers")
def list_ledgers():
    _require_admin()
    return jsonify(admin_service.list_ledgers(_store()))
