"""Thin HTTP/JSON layer around the domain modules."""

from __future__ import annotations

import hashlib

from flask import Blueprint, current_app, jsonify, request, session
from werkzeug.security import check_password_hash

from . import ledgers, transactions
from .errors import Forbidden, InvalidInput, Unauthorized
from .settlement import compute_settlement

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _store():
    return current_app.extensions["treewise_store"]


def _json_body() -> dict:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise InvalidInput("expected a JSON object")
    return body


def _fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:24]


def _unlocked(config: dict) -> bool:
    password_hash = config.get("password_hash")
    if not password_hash:
        return True
    tokens = session.get("ledgers") or {}
    return tokens.get(config["id"]) == _fingerprint(password_hash)


def _remember_unlocked(config: dict) -> None:
    password_hash = config.get("password_hash")
    tokens = dict(session.get("ledgers") or {})
    if password_hash:
        tokens[config["id"]] = _fingerprint(password_hash)
        session["ledgers"] = tokens
        session.permanent = True
    else:
        tokens.pop(config["id"], None)
        session["ledgers"] = tokens


def _forget_unlocked(ledger_id: str) -> None:
    tokens = dict(session.get("ledgers") or {})
    if tokens.pop(ledger_id, None) is not None:
        session["ledgers"] = tokens


def _require_access(ledger_id: str):
    store = _store()
    with store.lock:
        path, config = store.find_ledger(ledger_id)
    if not _unlocked(config):
        raise Forbidden("this ledger is password protected")
    return store, path, config


def _ledger_response(store, path, config) -> dict:
    transactions_list = store.read_transactions(path)
    data = ledgers.public_config(config, locked=False)
    data["transactions"] = transactions_list
    data["settlement"] = compute_settlement(config, transactions_list)
    return data


@api_bp.get("/health")
def health():
    return jsonify({"status": "ok", "app": "treewise"})


@api_bp.get("/currencies")
def currencies():
    catalog = current_app.extensions["treewise_currencies"]
    return jsonify(catalog.currencies())


# --------------------------------------------------------------------- ledgers


@api_bp.post("/ledgers")
def create_ledger():
    body = _json_body()
    store = _store()
    path, config = ledgers.create_ledger(store, body)
    _remember_unlocked(config)
    return jsonify(ledgers.public_config(config, locked=False)), 201


@api_bp.get("/ledgers/<ledger_id>")
def get_ledger(ledger_id: str):
    store = _store()
    with store.lock:
        path, config = store.find_ledger(ledger_id)
    if not _unlocked(config):
        return jsonify(ledgers.public_config(config, locked=True))
    return jsonify(_ledger_response(store, path, config))


@api_bp.post("/ledgers/<ledger_id>/unlock")
def unlock_ledger(ledger_id: str):
    body = _json_body()
    store = _store()
    with store.lock:
        _, config = store.find_ledger(ledger_id)
    password_hash = config.get("password_hash")
    if not password_hash:
        return jsonify({"ok": True})
    password = body.get("password", "")
    if not isinstance(password, str) or not check_password_hash(password_hash, password):
        raise Unauthorized("incorrect password")
    _remember_unlocked(config)
    return jsonify({"ok": True})


@api_bp.post("/ledgers/<ledger_id>/lock")
def lock_ledger(ledger_id: str):
    store = _store()
    with store.lock:
        _, config = store.find_ledger(ledger_id)
    _forget_unlocked(config["id"])
    return jsonify({"ok": True})


@api_bp.delete("/ledgers/<ledger_id>")
def delete_ledger(ledger_id: str):
    store, _, config = _require_access(ledger_id)
    ledgers.delete_ledger(store, ledger_id)
    _forget_unlocked(config["id"])
    return jsonify({"ok": True})


@api_bp.put("/ledgers/<ledger_id>/config")
def update_ledger_config(ledger_id: str):
    body = _json_body()
    _require_access(ledger_id)
    config = ledgers.update_config(_store(), ledger_id, body)
    _remember_unlocked(config)
    return jsonify(ledgers.public_config(config, locked=False))


# --------------------------------------------------------------------- people


@api_bp.post("/ledgers/<ledger_id>/people")
def add_person(ledger_id: str):
    body = _json_body()
    _require_access(ledger_id)
    person = ledgers.add_person(_store(), ledger_id, body)
    return jsonify(person), 201


@api_bp.delete("/ledgers/<ledger_id>/people/<person_id>")
def delete_person(ledger_id: str, person_id: str):
    _require_access(ledger_id)
    ledgers.delete_person(_store(), ledger_id, person_id)
    return jsonify({"ok": True})


# --------------------------------------------------------------- transactions


@api_bp.post("/ledgers/<ledger_id>/transactions")
def add_expense(ledger_id: str):
    body = _json_body()
    _require_access(ledger_id)
    tx = transactions.add_expense(_store(), ledger_id, body)
    return jsonify(tx), 201


@api_bp.post("/ledgers/<ledger_id>/conversion")
def add_conversion(ledger_id: str):
    body = _json_body()
    _require_access(ledger_id)
    tx = transactions.add_conversion(_store(), ledger_id, body)
    return jsonify(tx), 201
