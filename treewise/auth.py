"""User accounts stored in data/users.json and Flask session helpers."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from flask import current_app, session
from werkzeug.security import check_password_hash, generate_password_hash

from .errors import Conflict, Forbidden, InvalidInput, NotFound, StorageError, Unauthorized
from .storage import Store, utc_now, write_json

USERS_FILENAME = "users.json"


def _users_path(store: Store) -> Path:
    return store.data_dir / USERS_FILENAME


def _load_users(store: Store) -> list[dict]:
    with store.lock:
        path = _users_path(store)
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise StorageError(f"could not read users.json: {exc}") from exc
        users = data.get("users") if isinstance(data, dict) else None
        if not isinstance(users, list):
            raise StorageError("users.json is corrupt")
        return [user for user in users if isinstance(user, dict)]


def _save_users(store: Store, users: list[dict]) -> None:
    write_json(_users_path(store), {"version": 1, "users": users}, mode=0o600)


def public_user(record: dict) -> dict:
    return {
        "id": record["id"],
        "username": record["username"],
        "role": record["role"],
        "created_at": record.get("created_at"),
    }


def _username(raw) -> str:
    if not isinstance(raw, str):
        raise InvalidInput("username is required")
    username = raw.strip()
    if len(username) < 3:
        raise InvalidInput("username must be at least 3 characters")
    if len(username) > 60:
        raise InvalidInput("username must be at most 60 characters")
    return username


def _password(raw, label: str = "password") -> str:
    if not isinstance(raw, str):
        raise InvalidInput(f"{label} must be a string")
    if len(raw) < 6:
        raise InvalidInput(f"{label} must be at least 6 characters")
    return raw


def _role(raw) -> str:
    role = raw.strip().lower() if isinstance(raw, str) else ""
    if role not in ("admin", "member"):
        raise InvalidInput("role must be 'admin' or 'member'")
    return role


def _find(users: list[dict], user_id: str) -> dict | None:
    return next((user for user in users if user.get("id") == user_id), None)


def _username_taken(users: list[dict], username: str, skip_id: str | None = None) -> bool:
    wanted = username.lower()
    return any(
        user.get("id") != skip_id and str(user.get("username", "")).lower() == wanted
        for user in users
    )


def _admin_count(users: list[dict], excluding: str) -> int:
    return sum(
        1
        for user in users
        if user.get("id") != excluding and user.get("role") == "admin"
    )


def setup_required(store: Store) -> bool:
    return not _load_users(store)


def list_users(store: Store) -> list[dict]:
    users = sorted(_load_users(store), key=lambda user: user["username"].lower())
    return [public_user(user) for user in users]


def create_user(store: Store, data: dict) -> dict:
    username = _username(data.get("username"))
    password = _password(data.get("password"))
    role = _role(data.get("role", "member"))

    with store.lock:
        users = _load_users(store)
        if _username_taken(users, username):
            raise Conflict(f"username '{username}' is already taken")
        record = {
            "id": str(uuid.uuid4()),
            "username": username,
            "password_hash": generate_password_hash(password),
            "role": role,
            "created_at": utc_now(),
        }
        users.append(record)
        _save_users(store, users)
        return record


def authenticate(store: Store, username, password) -> dict | None:
    if not isinstance(username, str) or not isinstance(password, str):
        return None
    wanted = username.strip().lower()
    for user in _load_users(store):
        if str(user.get("username", "")).lower() == wanted:
            if check_password_hash(user.get("password_hash", ""), password):
                return user
            return None
    return None


def update_user(store: Store, user_id: str, data: dict) -> dict:
    with store.lock:
        users = _load_users(store)
        user = _find(users, user_id)
        if user is None:
            raise NotFound("user not found")

        username = _username(data["username"]) if data.get("username") is not None else user["username"]
        role = _role(data["role"]) if data.get("role") is not None else user["role"]
        if _username_taken(users, username, skip_id=user_id):
            raise Conflict(f"username '{username}' is already taken")
        if user["role"] == "admin" and role != "admin" and _admin_count(users, user_id) == 0:
            raise Conflict("cannot remove the last admin")

        user["username"] = username
        user["role"] = role
        if data.get("password"):
            user["password_hash"] = generate_password_hash(_password(data["password"]))
        _save_users(store, users)
        return user


def delete_user(store: Store, user_id: str) -> None:
    with store.lock:
        users = _load_users(store)
        user = _find(users, user_id)
        if user is None:
            raise NotFound("user not found")
        if user["role"] == "admin" and _admin_count(users, user_id) == 0:
            raise Conflict("cannot delete the last admin")
        _save_users(store, [item for item in users if item["id"] != user_id])


def update_profile(store: Store, user_id: str, data: dict) -> dict:
    with store.lock:
        users = _load_users(store)
        user = _find(users, user_id)
        if user is None:
            raise NotFound("user not found")

        username = _username(data["username"]) if data.get("username") is not None else user["username"]
        if _username_taken(users, username, skip_id=user_id):
            raise Conflict(f"username '{username}' is already taken")

        new_password = data.get("new_password")
        if new_password:
            _password(new_password, "new password")
            current = data.get("current_password")
            if not isinstance(current, str) or not current:
                raise InvalidInput("current password is required")
            if not check_password_hash(user.get("password_hash", ""), current):
                raise InvalidInput("current password is incorrect")
            user["password_hash"] = generate_password_hash(new_password)

        user["username"] = username
        _save_users(store, users)
        return user


def _store() -> Store:
    return current_app.extensions["treewise_store"]


def login_session(record: dict) -> None:
    session["user_id"] = record["id"]
    session.permanent = True


def logout_session() -> None:
    session.pop("user_id", None)


def current_user() -> dict | None:
    user_id = session.get("user_id")
    if not isinstance(user_id, str) or not user_id:
        return None
    record = _find(_load_users(_store()), user_id)
    return public_user(record) if record else None


def require_user() -> dict:
    user = current_user()
    if user is None:
        raise Unauthorized("login required")
    return user


def require_admin() -> dict:
    user = require_user()
    if user["role"] != "admin":
        raise Forbidden("admin access required")
    return user
