"""Random word list used to make friendly 5-word ledger IDs."""

from __future__ import annotations

from pathlib import Path

WORDS_FILE = Path(__file__).resolve().parent.parent / "random-words.txt"


def load_words(path: Path = WORDS_FILE) -> list[str]:
    words = [line.strip().lower() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(words) < 5:
        raise ValueError("random-words.txt needs at least 5 words")
    return words
