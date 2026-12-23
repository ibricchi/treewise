"""Ledger configuration: creation, people, joint users, and passwords."""

from __future__ import annotations

import shutil
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

from werkzeug.security import generate_password_hash

from .currency import CURRENCY_RE
from .errors import Conflict, InvalidInput, NotFound, StorageError
from .storage import Store, utc_now

def _positive_number(value, field: str):
    if isinstance(value, bool):
        raise InvalidInput(f"{field} must be a positive number")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise InvalidInput(f"{field} must be a positive number")
    if not number.is_finite() or number <= 0:
        raise InvalidInput(f"{field} must be a positive number")
    if number > Decimal("1e12"):
        raise InvalidInput(f"{field} is too large")
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def normalize_currencies(raw) -> list[str]:
    """Normalize an allowed-currency list. Empty means every currency is allowed."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise InvalidInput("currencies must be a list")
    result: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            raise InvalidInput("currency codes must be strings")
        code = item.strip().upper()
        if not CURRENCY_RE.match(code):
            raise InvalidInput(f"invalid currency code: {item!r}")
        if code not in result:
            result.append(code)
    return result


def _normalize_name(raw, field: str = "name") -> str:
    if not isinstance(raw, str):
        raise InvalidInput(f"{field} is required")
    name = raw.strip()
    if not name:
        raise InvalidInput(f"{field} is required")
    if len(name) > 80:
        raise InvalidInput(f"{field} must be at most 80 characters")
    return name


def _hash_password(password) -> str:
    if not isinstance(password, str):
        raise InvalidInput("password must be a string")
    if len(password) < 4:
        raise InvalidInput("password must be at least 4 characters")
    return generate_password_hash(password)


def create_ledger(store: Store, data: dict, owner_id: str | None = None) -> tuple[Path, dict]:
    name = _normalize_name(data.get("name"), "ledger name")
    currencies = normalize_currencies(data.get("currencies", []))
    password = data.get("password")
    if password is None or password == "":
        password_hash = None
    else:
        password_hash = _hash_password(password)
    return store.create_ledger(name, currencies, password_hash, owner_id=owner_id)


def list_ledgers(store: Store, owner_id: str | None = None) -> list[dict]:
    items = []
    for folder, config in store.ledger_configs():
        if owner_id is not None and config.get("owner_id") != owner_id:
            continue
        people = [
            person.get("name", "")
            for person in config.get("people", [])
            if isinstance(person, dict)
            and person.get("kind") == "person"
            and person.get("name")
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
                "owner_id": config.get("owner_id"),
            }
        )
    items.sort(key=lambda item: (item.get("created_at") or "", item.get("name") or ""), reverse=True)
    return items


def add_person(store: Store, ledger_id: str, data: dict) -> dict:
    name = _normalize_name(data.get("name"), "person name")
    kind = str(data.get("kind", "person")).strip().lower()
    if kind not in ("person", "joint"):
        raise InvalidInput("type must be 'person' or 'joint'")

    with store.lock:
        path, config = store.find_ledger(ledger_id)
        people = config.setdefault("people", [])
        if any(p.get("name", "").strip().lower() == name.lower() for p in people):
            raise Conflict(f"a person named '{name}' already exists")

        if kind == "person":
            person = {
                "id": str(uuid.uuid4()),
                "name": name,
                "kind": "person",
                "created_at": utc_now(),
            }
        else:
            members = _joint_members(people, data.get("members"))
            person = {
                "id": str(uuid.uuid4()),
                "name": name,
                "kind": "joint",
                "members": members,
                "created_at": utc_now(),
            }

        people.append(person)
        store.save_config(path, config)
        return person


def update_person(store: Store, ledger_id: str, person_id: str, data: dict) -> dict:
    with store.lock:
        path, config = store.find_ledger(ledger_id)
        people = config.setdefault("people", [])
        person = next((p for p in people if p["id"] == person_id), None)
        if person is None:
            raise NotFound("person not found")

        if data.get("name") is not None:
            name = _normalize_name(data.get("name"), "person name")
            if any(
                other["id"] != person_id
                and other.get("name", "").strip().lower() == name.lower()
                for other in people
            ):
                raise Conflict(f"a person named '{name}' already exists")
            person["name"] = name

        if data.get("members") is not None:
            if person.get("kind") != "joint":
                raise InvalidInput("only joint users have member weights")
            person["members"] = _joint_members(people, data.get("members"))

        store.save_config(path, config)
        return person


def _joint_members(people: list[dict], raw_members) -> list[dict]:
    if not isinstance(raw_members, list) or len(raw_members) < 2:
        raise InvalidInput("a joint user needs at least two members")

    people_by_id = {p["id"]: p for p in people}
    members: list[dict] = []
    seen: set[str] = set()
    for item in raw_members:
        if not isinstance(item, dict):
            raise InvalidInput("invalid joint member")
        person_id = item.get("person_id")
        if not isinstance(person_id, str) or person_id in seen:
            raise InvalidInput("joint members must be distinct")
        target = people_by_id.get(person_id)
        if target is None:
            raise InvalidInput("joint member is not a person in this ledger")
        if target.get("kind") != "person":
            raise InvalidInput("joint users can only contain individual people")
        weight = _positive_number(item.get("weight", 1), "joint member weight")
        members.append({"person_id": person_id, "weight": weight})
        seen.add(person_id)
    return members


def delete_person(store: Store, ledger_id: str, person_id: str) -> None:
    with store.lock:
        path, config = store.find_ledger(ledger_id)
        people = config.setdefault("people", [])
        person = next((p for p in people if p["id"] == person_id), None)
        if person is None:
            raise NotFound("person not found")

        for other in people:
            if other.get("kind") == "joint" and any(
                m["person_id"] == person_id for m in other.get("members", [])
            ):
                raise Conflict(f"person is part of joint user '{other['name']}'")

        for tx in store.read_transactions(path):
            if tx.get("type") != "expense":
                continue
            if tx.get("paid_by") == person_id:
                raise Conflict("person is referenced by existing transactions")
            if any(s.get("person_id") == person_id for s in tx.get("shares", [])):
                raise Conflict("person is referenced by existing transactions")
            if any(
                any(m.get("person_id") == person_id for m in members)
                for members in tx["joints"].values()
            ):
                raise Conflict("person is referenced by existing transactions")

        config["people"] = [p for p in people if p["id"] != person_id]
        store.save_config(path, config)


def delete_ledger(store: Store, ledger_id: str) -> None:
    with store.lock:
        path, _ = store.find_ledger(ledger_id)
        try:
            shutil.rmtree(path)
        except OSError as exc:
            raise StorageError(f"could not delete ledger: {exc}") from exc


def update_config(store: Store, ledger_id: str, data: dict) -> dict:
    with store.lock:
        path, config = store.find_ledger(ledger_id)

        if "name" in data:
            config["name"] = _normalize_name(data.get("name"), "ledger name")
        if "currencies" in data:
            config["currencies"] = normalize_currencies(data.get("currencies"))

        password_change = data.get("password") not in (None, "")
        if data.get("remove_password") and password_change:
            raise InvalidInput("choose either a new password or remove password protection")
        if data.get("remove_password"):
            config["password_hash"] = None
        elif password_change:
            config["password_hash"] = _hash_password(data.get("password"))

        store.save_config(path, config)
        return config


def public_config(config: dict, locked: bool = False) -> dict:
    """Config safe to send to the browser (never includes the password hash)."""
    if locked:
        return {
            "id": config["id"],
            "name": config.get("name", ""),
            "locked": True,
        }
    return {
        "id": config["id"],
        "name": config.get("name", ""),
        "created_at": config.get("created_at"),
        "currencies": config.get("currencies", []),
        "people": config.get("people", []),
        "has_password": bool(config.get("password_hash")),
        "locked": False,
    }
