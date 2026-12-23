"""Flat-file persistence for ledgers.

The source of truth is:

    data/
      ledgers/
        <uuid>/
          config.json
          transactions.jsonl

Each ledger has a random UUID folder, and a friendly 5-word dash-separated ID
stored in its config. A ledger is looked up by scanning the small set of ledger
folders for that ID.
"""

from __future__ import annotations

import json
import os
import secrets
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .errors import NotFound, StorageError
from .words import WORDS

FORMAT_VERSION = 1


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class Store:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.ledgers_dir = self.data_dir / "ledgers"
        self.ledgers_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    # ------------------------------------------------------------------ ledgers

    def _existing_slugs(self) -> set[str]:
        slugs: set[str] = set()
        for path in self.ledgers_dir.iterdir():
            config_path = path / "config.json"
            if not config_path.is_file():
                continue
            try:
                slugs.add(str(json.loads(config_path.read_text(encoding="utf-8"))["id"]))
            except Exception:
                continue
        return slugs

    def _new_slug(self) -> str:
        existing = self._existing_slugs()
        for _ in range(100):
            words = secrets.SystemRandom().sample(WORDS, 5)
            slug = "-".join(words)
            if slug not in existing:
                return slug
        raise StorageError("could not generate a unique ledger id")

    def create_ledger(self, name: str, currencies: list[str], password_hash: str | None) -> tuple[Path, dict]:
        with self.lock:
            folder_id = str(uuid.uuid4())
            ledger_id = self._new_slug()
            path = self.ledgers_dir / folder_id
            path.mkdir(parents=True, exist_ok=False)
            config = {
                "version": FORMAT_VERSION,
                "id": ledger_id,
                "uuid": folder_id,
                "name": name,
                "created_at": utc_now(),
                "currencies": currencies,
                "password_hash": password_hash,
                "people": [],
            }
            self.save_config(path, config)
            (path / "transactions.jsonl").touch()
            return path, config

    def find_ledger(self, ledger_id: str) -> tuple[Path, dict]:
        """Find a ledger folder and config by its friendly ID."""
        wanted = (ledger_id or "").strip().lower()
        if not wanted:
            raise NotFound("ledger not found")
        with self.lock:
            if not self.ledgers_dir.is_dir():
                raise NotFound("ledger not found")
            for path in sorted(self.ledgers_dir.iterdir()):
                config_path = path / "config.json"
                if not config_path.is_file():
                    continue
                try:
                    config = json.loads(config_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    # Ignore corrupt folders so one bad ledger can't block others.
                    continue
                if not isinstance(config, dict):
                    continue
                if str(config.get("id", "")).lower() == wanted:
                    return path, config
        raise NotFound("ledger not found")

    def save_config(self, path: Path, config: dict) -> None:
        """Write config.json atomically so a crash never leaves half a file."""
        with self.lock:
            target = path / "config.json"
            tmp = path / f"config.json.{uuid.uuid4().hex}.tmp"
            try:
                tmp.write_text(
                    json.dumps(config, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                os.replace(tmp, target)
            except OSError as exc:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                raise StorageError(f"could not write ledger config: {exc}") from exc

    # ------------------------------------------------------------ transactions

    def read_transactions(self, path: Path) -> list[dict]:
        with self.lock:
            tx_path = path / "transactions.jsonl"
            if not tx_path.is_file():
                return []
            transactions: list[dict] = []
            try:
                with tx_path.open("r", encoding="utf-8") as handle:
                    for line_no, line in enumerate(handle, start=1):
                        raw = line.strip()
                        if not raw:
                            continue
                        try:
                            tx = json.loads(raw)
                        except ValueError as exc:
                            raise StorageError(
                                f"corrupt transactions.jsonl line {line_no}: {exc}"
                            ) from exc
                        if not isinstance(tx, dict):
                            raise StorageError(
                                f"corrupt transactions.jsonl line {line_no}: expected object"
                            )
                        transactions.append(tx)
            except OSError as exc:
                raise StorageError(f"could not read transactions: {exc}") from exc
            return transactions

    def append_transaction(self, path: Path, tx: dict) -> None:
        with self.lock:
            tx_path = path / "transactions.jsonl"
            try:
                with tx_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(tx, ensure_ascii=False) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
            except OSError as exc:
                raise StorageError(f"could not write transaction: {exc}") from exc
