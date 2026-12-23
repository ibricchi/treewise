"""Currency catalogue and exchange-rate lookup."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
import urllib.error
import urllib.request

from .errors import UpstreamError

_RATES_URL = "https://open.er-api.com/v6/latest/USD"
_TIMEOUT_SECONDS = 8
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


CURRENCIES_FILE = Path(__file__).resolve().parent.parent / "currencies.txt"


def load_currencies(path: Path = CURRENCIES_FILE) -> list[str]:
    codes = []
    for line in path.read_text(encoding="utf-8").splitlines():
        code = line.strip().upper()
        if not code:
            continue
        if not CURRENCY_RE.match(code):
            raise ValueError(f"invalid currency code in {path.name}: {line!r}")
        if code not in codes:
            codes.append(code)
    return codes


def fetch_usd_rates() -> dict[str, float]:
    req = urllib.request.Request(
        _RATES_URL,
        headers={"Accept": "application/json", "User-Agent": "treewise/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT_SECONDS) as res:
            payload = json.loads(res.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise UpstreamError(f"could not reach exchange rate service: {exc}") from exc

    if not isinstance(payload, dict) or payload.get("result") != "success":
        raise UpstreamError("exchange rate service returned an error")
    rates = payload.get("rates")
    if not isinstance(rates, dict) or not rates:
        raise UpstreamError("exchange rate service returned no rates")
    return rates


def _positive_rate(value, code: str) -> float:
    try:
        rate = float(value)
    except (TypeError, ValueError) as exc:
        raise UpstreamError(f"invalid exchange rate for {code}") from exc
    if not math.isfinite(rate) or rate <= 0:
        raise UpstreamError(f"invalid exchange rate for {code}")
    return rate


def conversion_rates(currencies: list[str], to_currency: str) -> dict[str, float]:
    """Return how many units of ``to_currency`` one unit of each currency buys."""
    usd_rates = fetch_usd_rates()
    needed = set(currencies) | {to_currency}
    missing = [code for code in sorted(needed) if code not in usd_rates]
    if missing:
        raise UpstreamError(
            "exchange rate service does not support: " + ", ".join(missing)
        )

    values = {code: _positive_rate(usd_rates[code], code) for code in needed}
    target_rate = values[to_currency]

    result: dict[str, float] = {}
    for code in currencies:
        rate = target_rate / values[code]
        result[code] = float(f"{rate:.10g}")
    return result
