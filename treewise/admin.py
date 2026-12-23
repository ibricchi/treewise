"""Single admin account stored in data/admin.json, plus ledger listings."""

from __future__ import annotations

import json
import os
import uuid

from werkzeug.security import check_password_hash, generate_password_hash

from .errors import Conflict, InvalidInput, StorageError
from .storage import Store, utc_now

ADMIN_FILENAME = "admin.json"


def _admin_path(store: Store):
    return store.data_dir / ADMIN_FILENAME


def load_admin(store: Store) -> dict | None:
    with store.lock:
        path = _admin_path(store)
        if not path.is_file():
            return None
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise StorageError(f"could not read admin.json: {exc}") from exc
        if not isinstance(record, dict) or not record.get("username") or not record.get("password_hash"):
            raise StorageError("admin.json is corrupt")
        return record


def public_admin(record: dict) -> dict:
    return {
        "username": record["username"],
        "created_at": record.get("created_at"),
    }


def setup_required(store: Store) -> bool:
    return load_admin(store) is None


def create_admin(store: Store, data: dict) -> dict:
    username = data.get("username")
    password = data.get("password")
    if not isinstance(username, str) or not username.strip():
        raise InvalidInput("username is required")
    username = username.strip()
    if len(username) < 3:
        raise InvalidInput("username must be at least 3 characters")
    if len(username) > 60:
        raise InvalidInput("username must be at most 60 characters")
    if not isinstance(password, str) or len(password) < 6:
        raise InvalidInput("password must be at least 6 characters")

    with store.lock:
        if _admin_path(store).exists():
            raise Conflict("admin account already exists")
        record = {
            "version": 1,
            "username": username,
            "password_hash": generate_password_hash(password),
            "created_at": utc_now(),
        }
        path = _admin_path(store)
        tmp = path.parent / f"{ADMIN_FILENAME}.{uuid.uuid4().hex}.tmp"
        try:
            tmp.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(tmp, path)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        except OSError as exc:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise StorageError(f"could not write admin.json: {exc}") from exc
        return public_admin(record)


def authenticate(store: Store, username: str, password: str) -> dict | None:
    record = load_admin(store)
    if record is None:
        return None
    if not isinstance(username, str) or not isinstance(password, str):
        return None
    if record["username"].lower() != username.strip().lower():
        return None
    if not check_password_hash(record["password_hash"], password):
        return None
    return public_admin(record)


def list_ledgers(store: Store) -> list[dict]:
    """Read-only summary of every ledger, including the names of its people."""
    with store.lock:
        items: list[dict] = []
        if not store.ledgers_dir.is_dir():
            return items
        for folder in store.ledgers_dir.iterdir():
            if not folder.is_dir():
                continue
            config_path = folder / "config.json"
            if not config_path.is_file():
                continue
            try:
                config = json.loads(config_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(config, dict) or not config.get("id"):
                continue
            people = [
                person.get("name", "")
                for person in config.get("people", [])
                if isinstance(person, dict) and person.get("name")
            ]
            items.append(
                {
                    "id": config["id"],
                    "uuid": folder.name,
                    "name": config.get("name", ""),
                    "created_at": config.get("created_at"),
                    "locked": bool(config.get("password_hash")),
                    "currencies": config.get("currencies", []),
                    "people": people,
                }
            )
        items.sort(key=lambda item: (item.get("created_at") or "", item.get("name") or ""), reverse=True)
        return items
