"""Appending expenses and currency-conversion events to the JSONL log."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal, InvalidOperation

from . import currency
from .errors import Conflict, InvalidInput, NotFound
from .storage import Store, utc_now

def _validate_allowed_currency(code: str, allowed: list[str]) -> None:
    """An empty allowed list means the ledger accepts every currency."""
    if allowed:
        if code not in allowed:
            raise InvalidInput(f"currency {code or '(missing)'} is not allowed by this ledger")
    elif not currency.CURRENCY_RE.match(code):
        raise InvalidInput("currency must be a 3-letter code")


def _positive_amount(value, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise InvalidInput(f"{field} must be a positive number")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise InvalidInput(f"{field} must be a positive number")
    if not amount.is_finite() or amount <= 0:
        raise InvalidInput(f"{field} must be a positive number")
    if amount > Decimal("1e15"):
        raise InvalidInput(f"{field} is too large")
    return amount


def _json_number(number: Decimal):
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def _optional_date(raw) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise InvalidInput("date must be YYYY-MM-DD")
    value = raw.strip()
    if not value:
        return None
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise InvalidInput("date must be YYYY-MM-DD") from exc
    return value


def _optional_notes(raw) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise InvalidInput("notes must be a string")
    notes = raw.strip()
    if len(notes) > 1000:
        raise InvalidInput("notes must be at most 1000 characters")
    return notes or None


def _expense_fields(config: dict, data: dict, existing: dict | None = None) -> dict:
    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        raise InvalidInput("description is required")
    if len(description.strip()) > 200:
        raise InvalidInput("description must be at most 200 characters")
    description = description.strip()

    amount = _positive_amount(data.get("amount"), "amount")
    code = str(data.get("currency", "")).strip().upper()
    if not (existing and code == existing.get("currency")):
        _validate_allowed_currency(code, config.get("currencies", []))
    elif not currency.CURRENCY_RE.match(code):
        raise InvalidInput("currency must be a 3-letter code")

    people_by_id = {p["id"]: p for p in config.get("people", [])}
    paid_by = data.get("paid_by")
    if not isinstance(paid_by, str) or paid_by not in people_by_id:
        raise InvalidInput("choose who paid")
    if people_by_id[paid_by].get("kind") == "joint":
        if not people_by_id[paid_by].get("members"):
            raise Conflict("joint user has no members")

    raw_shares = data.get("shares")
    if not isinstance(raw_shares, list) or not raw_shares:
        raise InvalidInput("choose at least one person to split between")

    shares: list[dict] = []
    seen: set[str] = set()
    for item in raw_shares:
        if not isinstance(item, dict):
            raise InvalidInput("invalid share entry")
        person_id = item.get("person_id")
        if not isinstance(person_id, str) or person_id not in people_by_id:
            raise InvalidInput("share refers to a person not in this ledger")
        if person_id in seen:
            raise InvalidInput("each person can only appear once in the split")
        weight = _positive_amount(item.get("weight", 1), "share weight")
        shares.append({"person_id": person_id, "weight": _json_number(weight)})
        seen.add(person_id)

    return {
        "description": description,
        "amount": _json_number(amount),
        "currency": code,
        "paid_by": paid_by,
        "shares": shares,
        "date": _optional_date(data.get("date")),
        "notes": _optional_notes(data.get("notes")),
    }


def _joint_snapshots(config: dict, person_ids: set[str]) -> dict:
    return {
        person["id"]: [
            {"person_id": member["person_id"], "weight": member["weight"]}
            for member in person.get("members", [])
        ]
        for person in config.get("people", [])
        if person.get("kind") == "joint" and person["id"] in person_ids
    }


def add_expense(store: Store, ledger_id: str, data: dict) -> dict:
    with store.lock:
        path, config = store.find_ledger(ledger_id)
        fields = _expense_fields(config, data)
        referenced = {fields["paid_by"], *(share["person_id"] for share in fields["shares"])}
        tx = {
            "id": str(uuid.uuid4()),
            "type": "expense",
            "created_at": utc_now(),
            **fields,
            "joints": _joint_snapshots(config, referenced),
        }
        store.append_transaction(path, tx)
        return tx


def update_expense(store: Store, ledger_id: str, tx_id: str, data: dict) -> dict:
    with store.lock:
        path, config = store.find_ledger(ledger_id)
        transactions = store.read_transactions(path)
        index = next(
            (
                i
                for i, tx in enumerate(transactions)
                if tx.get("id") == tx_id and tx.get("type") == "expense"
            ),
            None,
        )
        if index is None:
            raise NotFound("expense not found")
        existing = transactions[index]
        fields = _expense_fields(config, data, existing=existing)
        updated = {**existing, **fields}
        referenced = {fields["paid_by"], *(share["person_id"] for share in fields["shares"])}
        joints = dict(existing["joints"])
        for joint_id, members in _joint_snapshots(config, referenced).items():
            if joint_id not in joints:
                joints[joint_id] = members
        updated["joints"] = joints
        transactions[index] = updated
        store.replace_transactions(path, transactions)
        return updated


def delete_expense(store: Store, ledger_id: str, tx_id: str) -> None:
    with store.lock:
        path, _ = store.find_ledger(ledger_id)
        transactions = store.read_transactions(path)
        index = next(
            (
                i
                for i, tx in enumerate(transactions)
                if tx.get("id") == tx_id and tx.get("type") == "expense"
            ),
            None,
        )
        if index is None:
            raise NotFound("expense not found")
        del transactions[index]
        store.replace_transactions(path, transactions)


def _seen_currencies(transactions_list: list[dict]) -> list[str]:
    codes = set()
    for tx in transactions_list:
        if tx.get("type") == "expense":
            code = str(tx.get("currency", "")).upper()
        elif tx.get("type") == "conversion":
            code = str(tx.get("to_currency", "")).upper()
        else:
            continue
        if currency.CURRENCY_RE.match(code):
            codes.add(code)
    return sorted(codes)


def _conversion_people(config: dict, raw) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise InvalidInput("people must be a list")
    valid = {
        person["id"]
        for person in config.get("people", [])
        if person.get("kind") == "person"
    }
    people: list[str] = []
    for person_id in raw:
        if not isinstance(person_id, str) or person_id not in valid:
            raise InvalidInput("choose valid people")
        if person_id not in people:
            people.append(person_id)
    return people


def _conversion_currencies(data: dict, seen: list[str], target: str) -> list[str]:
    raw = data.get("from_currencies")
    if raw is None:
        return seen
    if not isinstance(raw, list):
        raise InvalidInput("source currencies must be a list")
    requested: list[str] = []
    for value in raw:
        if not isinstance(value, str):
            raise InvalidInput("currency codes must be strings")
        code = value.strip().upper()
        if code and code != target and code not in requested:
            requested.append(code)
    if not requested:
        return seen
    unknown = [code for code in requested if code not in seen]
    if unknown:
        raise InvalidInput("source currency is not present before this conversion")
    return [code for code in seen if code in requested]


def add_conversion(store: Store, ledger_id: str, data: dict) -> dict:
    to_currency = str(data.get("to_currency", "")).strip().upper()

    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        description = f"Convert balances to {to_currency}"
    else:
        description = description.strip()
        if len(description) > 200:
            raise InvalidInput("description must be at most 200 characters")

    with store.lock:
        path, config = store.find_ledger(ledger_id)
        allowed = list(config.get("currencies", []))
        existing_transactions = store.read_transactions(path)
        people = _conversion_people(config, data.get("people"))

    _validate_allowed_currency(to_currency, allowed)
    seen = [
        code for code in _seen_currencies(existing_transactions) if code != to_currency
    ]
    rate_currencies = _conversion_currencies(data, seen, to_currency)
    rates = currency.conversion_rates(rate_currencies, to_currency)

    with store.lock:
        path, config = store.find_ledger(ledger_id)
        _validate_allowed_currency(to_currency, config.get("currencies", []))
        tx = {
            "id": str(uuid.uuid4()),
            "type": "conversion",
            "created_at": utc_now(),
            "description": description,
            "to_currency": to_currency,
            "rates": rates,
            "people": people,
            "date": _optional_date(data.get("date")),
            "notes": _optional_notes(data.get("notes")),
        }
        store.append_transaction(path, tx)
        return tx
