"""Auth, setup, profile, and admin user-management API."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from . import auth
from .errors import Conflict, InvalidInput, Unauthorized

auth_api_bp = Blueprint("auth_api", __name__, url_prefix="/api")


def _store():
    return current_app.extensions["treewise_store"]


def _json_body() -> dict:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise InvalidInput("expected a JSON object")
    return body


@auth_api_bp.get("/setup/status")
def setup_status():
    return jsonify({"setup_required": auth.setup_required(_store())})


@auth_api_bp.post("/setup")
def setup():
    store = _store()
    if not auth.setup_required(store):
        raise Conflict("setup is already complete")
    body = _json_body()
    record = auth.create_user(
        store,
        {"username": body.get("username"), "password": body.get("password"), "role": "admin"},
    )
    auth.login_session(record)
    return jsonify(auth.public_user(record)), 201


@auth_api_bp.post("/auth/login")
def login():
    body = _json_body()
    record = auth.authenticate(_store(), body.get("username"), body.get("password"))
    if record is None:
        raise Unauthorized("invalid username or password")
    auth.login_session(record)
    return jsonify(auth.public_user(record))


@auth_api_bp.post("/auth/logout")
def logout():
    auth.logout_session()
    return jsonify({"ok": True})


@auth_api_bp.get("/auth/me")
def me():
    return jsonify(auth.require_user())


@auth_api_bp.put("/auth/profile")
def update_profile():
    user = auth.require_user()
    record = auth.update_profile(_store(), user["id"], _json_body())
    return jsonify(auth.public_user(record))


@auth_api_bp.get("/users")
def list_users():
    auth.require_admin()
    return jsonify(auth.list_users(_store()))


@auth_api_bp.post("/users")
def create_user():
    auth.require_admin()
    record = auth.create_user(_store(), _json_body())
    return jsonify(auth.public_user(record)), 201


@auth_api_bp.put("/users/<user_id>")
def update_user(user_id: str):
    auth.require_admin()
    record = auth.update_user(_store(), user_id, _json_body())
    return jsonify(auth.public_user(record))


@auth_api_bp.delete("/users/<user_id>")
def delete_user(user_id: str):
    admin = auth.require_admin()
    if admin["id"] == user_id:
        raise InvalidInput("you cannot delete your own account")
    auth.delete_user(_store(), user_id)
    return jsonify({"ok": True})
