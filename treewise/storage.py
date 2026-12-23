"""Flat-file persistence for ledgers and users."""

from __future__ import annotations

import json
import os
import secrets
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .errors import NotFound, StorageError

FORMAT_VERSION = 1


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def write_json(path: Path, data, *, mode: int | None = None) -> None:
    tmp = path.parent / f"{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        tmp.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        os.replace(tmp, path)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise StorageError(f"could not write {path.name}: {exc}") from exc


class Store:
    def __init__(self, data_dir: Path, words: list[str]):
        self.data_dir = Path(data_dir)
        self.ledgers_dir = self.data_dir / "ledgers"
        self.ledgers_dir.mkdir(parents=True, exist_ok=True)
        self.words = words
        self.lock = threading.RLock()

    def ledger_configs(self) -> list[tuple[Path, dict]]:
        with self.lock:
            configs: list[tuple[Path, dict]] = []
            for path in sorted(self.ledgers_dir.iterdir()):
                config_path = path / "config.json"
                if not config_path.is_file():
                    continue
                try:
                    config = json.loads(config_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(config, dict) and config.get("id"):
                    configs.append((path, config))
            return configs

    def _new_slug(self) -> str:
        existing = {str(config["id"]) for _, config in self.ledger_configs()}
        rng = secrets.SystemRandom()
        for _ in range(100):
            slug = "-".join(rng.sample(self.words, 5))
            if slug not in existing:
                return slug
        raise StorageError("could not generate a unique ledger id")

    def create_ledger(
        self,
        name: str,
        currencies: list[str],
        password_hash: str | None,
        owner_id: str | None = None,
    ) -> tuple[Path, dict]:
        with self.lock:
            folder_id = str(uuid.uuid4())
            path = self.ledgers_dir / folder_id
            path.mkdir(parents=True, exist_ok=False)
            config = {
                "version": FORMAT_VERSION,
                "id": self._new_slug(),
                "uuid": folder_id,
                "name": name,
                "created_at": utc_now(),
                "currencies": currencies,
                "password_hash": password_hash,
                "owner_id": owner_id,
                "people": [],
            }
            self.save_config(path, config)
            (path / "transactions.jsonl").touch()
            return path, config

    def find_ledger(self, ledger_id: str) -> tuple[Path, dict]:
        wanted = (ledger_id or "").strip().lower()
        if wanted:
            for path, config in self.ledger_configs():
                if str(config.get("id", "")).lower() == wanted:
                    return path, config
        raise NotFound("ledger not found")

    def save_config(self, path: Path, config: dict) -> None:
        with self.lock:
            write_json(path / "config.json", config)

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

    def replace_transactions(self, path: Path, transactions: list[dict]) -> None:
        with self.lock:
            tx_path = path / "transactions.jsonl"
            tmp = path / f"transactions.jsonl.{uuid.uuid4().hex}.tmp"
            try:
                with tmp.open("w", encoding="utf-8") as handle:
                    for tx in transactions:
                        handle.write(json.dumps(tx, ensure_ascii=False) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp, tx_path)
            except OSError as exc:
                tmp.unlink(missing_ok=True)
                raise StorageError(f"could not write transactions: {exc}") from exc
