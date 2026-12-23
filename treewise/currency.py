"""Currency catalogue and exchange-rate lookup."""

from __future__ import annotations

import json
import math
import re
import threading
import urllib.error
import urllib.request

from .errors import UpstreamError

_RATES_URL = "https://open.er-api.com/v6/latest/USD"
_TIMEOUT_SECONDS = 8


class CurrencyCatalog:
    """Currency codes supported by the rates provider.

    Loaded once when the app starts and then served from memory. The provider
    returns rate keys rather than display names, so the UI uses codes as names.
    """

    def __init__(self) -> None:
        self._codes: list[str] = []
        self._loaded = False
        self._lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._loaded

    def load(self) -> bool:
        with self._lock:
            try:
                rates = fetch_usd_rates()
            except UpstreamError:
                return False
            codes = sorted(
                {
                    str(code).upper()
                    for code in rates
                    if isinstance(code, str) and re.match(r"^[A-Za-z]{3}$", code)
                }
            )
            self._codes = codes
            self._loaded = True
            return True

    def currencies(self) -> list[dict]:
        return [{"code": code, "name": ""} for code in self._codes]


def fetch_usd_rates() -> dict[str, float]:
    """Fetch a USD-based rate table from the free open.er-api.com service."""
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
        # usd_rates[c] = units of c per 1 USD
        rate = target_rate / values[code]
        result[code] = float(f"{rate:.10g}")
    return result
