"""Replay transactions into per-individual balances and settlement transfers."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from .errors import StorageError

CENT = Decimal("0.01")


def _decimal(value) -> Decimal:
    return Decimal(str(value))


def compute_settlement(config: dict, transactions: list[dict]) -> dict:
    people = {p["id"]: p for p in config.get("people", [])}
    individuals = [p for p in config.get("people", []) if p.get("kind") == "person"]
    balances: dict[str, dict[str, Decimal]] = {p["id"]: {} for p in individuals}

    def add(
        person_id: str,
        currency: str,
        delta: Decimal,
        joint_members: dict | None = None,
    ) -> None:
        person = people.get(person_id)
        if person is None:
            raise StorageError(f"transaction refers to unknown person {person_id}")
        if person.get("kind") == "person":
            currency_balances = balances.setdefault(person_id, {})
            currency_balances[currency] = currency_balances.get(currency, Decimal(0)) + delta
            return

        if not joint_members or person_id not in joint_members:
            raise StorageError(f"expense is missing joint weights for {person_id}")
        members = joint_members[person_id]
        total_weight = sum((_decimal(m["weight"]) for m in members), Decimal(0))
        if total_weight <= 0:
            return
        for member in members:
            fraction = _decimal(member["weight"]) / total_weight
            add(member["person_id"], currency, delta * fraction)

    for tx in transactions:
        tx_type = tx.get("type")
        if tx_type == "expense":
            amount = _decimal(tx["amount"])
            currency = tx["currency"]
            joints = tx["joints"]
            add(tx["paid_by"], currency, amount, joints)

            shares = tx.get("shares", [])
            total_weight = sum((_decimal(s["weight"]) for s in shares), Decimal(0))
            if total_weight <= 0:
                continue
            for share in shares:
                owed = amount * _decimal(share["weight"]) / total_weight
                add(share["person_id"], currency, -owed, joints)

        elif tx_type == "conversion":
            target = tx["to_currency"]
            rates = tx["rates"]
            scope = set(tx["people"]) if tx["people"] else None
            for person_id, currency_balances in balances.items():
                if scope is not None and person_id not in scope:
                    continue
                for currency in list(currency_balances):
                    if currency == target:
                        continue
                    value = currency_balances[currency]
                    if value == 0:
                        del currency_balances[currency]
                        continue
                    rate = rates.get(currency)
                    if rate is None:
                        continue
                    currency_balances[target] = (
                        currency_balances.get(target, Decimal(0)) + value * _decimal(rate)
                    )
                    del currency_balances[currency]

    # Include configured currencies first, then any other currencies still held.
    currency_codes = list(dict.fromkeys(config.get("currencies", [])))
    for currency_balances in balances.values():
        for code in sorted(currency_balances):
            if code not in currency_codes:
                currency_codes.append(code)

    result = []
    for code in currency_codes:
        amounts: dict[str, Decimal] = {}
        for person in individuals:
            value = balances.get(person["id"], {}).get(code, Decimal(0))
            amounts[person["id"]] = value.quantize(CENT, rounding=ROUND_HALF_UP)

        # Rounding each person separately can leave a tiny residual; fold it
        # into the largest balance so the ledger still sums to zero.
        residual = sum(amounts.values(), Decimal(0))
        if residual != 0 and amounts:
            biggest = max(amounts, key=lambda pid: abs(amounts[pid]))
            amounts[biggest] -= residual

        creditors = [
            [pid, int((value * 100).to_integral_value(rounding=ROUND_HALF_UP))]
            for pid, value in amounts.items()
            if value > 0
        ]
        debtors = [
            [pid, int((-value * 100).to_integral_value(rounding=ROUND_HALF_UP))]
            for pid, value in amounts.items()
            if value < 0
        ]
        creditors.sort(key=lambda item: item[1], reverse=True)
        debtors.sort(key=lambda item: item[1], reverse=True)

        transfers = []
        ci = di = 0
        while ci < len(creditors) and di < len(debtors):
            creditor_id, credit = creditors[ci]
            debtor_id, debt = debtors[di]
            amount_cents = min(credit, debt)
            if amount_cents > 0:
                transfers.append(
                    {
                        "from": debtor_id,
                        "from_name": people[debtor_id]["name"],
                        "to": creditor_id,
                        "to_name": people[creditor_id]["name"],
                        "amount": round(amount_cents / 100, 2),
                    }
                )
            creditors[ci][1] -= amount_cents
            debtors[di][1] -= amount_cents
            if creditors[ci][1] == 0:
                ci += 1
            if debtors[di][1] == 0:
                di += 1

        result.append(
            {
                "currency": code,
                "balances": [
                    {
                        "person_id": person["id"],
                        "name": person["name"],
                        "amount": float(amounts[person["id"]]),
                    }
                    for person in individuals
                ],
                "transfers": transfers,
            }
        )

    return {"currencies": result}
