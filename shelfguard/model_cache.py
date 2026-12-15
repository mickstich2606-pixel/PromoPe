"""A cache of model answers, so the same request is never paid for twice.

A request is the model, the system prompt, the messages and the token limit. When
all of those are the same as a request already answered, the wrapped model takes
the stored answer: no request is sent, no tokens are used, and the call costs $0.

So a rerun on the same data, rules and code replays every answer for free, and an
agent replays its whole investigation. Anything that changes what the model would
see (new data, an edited prompt, a different deployment) changes the key, and only
those requests go to the provider.

Turn it off with MODEL_CACHE=off; move it with MODEL_CACHE_PATH. Delete the file to
start over.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CACHE_PATH = Path(__file__).resolve().parents[1] / "runs" / "model_cache.sqlite"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS answers (
  key TEXT PRIMARY KEY,
  model TEXT NOT NULL,
  text TEXT NOT NULL,
  input_tokens INTEGER NOT NULL,
  output_tokens INTEGER NOT NULL,
  at REAL NOT NULL,
  hits INTEGER NOT NULL DEFAULT 0
);
"""


@dataclass
class CachedAnswer:
    text: str
    input_tokens: int
    output_tokens: int


class ModelCache:
    """Model answers in one sqlite file, keyed by everything the model is sent."""

    def __init__(self, path: Path = DEFAULT_CACHE_PATH) -> None:
        self.path = Path(path)
        self._ready = False

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        # One short connection per use (the desk calls from several threads), closed
        # after each use so the file is never left locked.
        if not self._ready:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        try:
            if not self._ready:
                db.executescript(_SCHEMA)
                self._ready = True
            yield db
            db.commit()
        finally:
            db.close()

    @staticmethod
    def key(
        label: str,
        system: str,
        messages: Sequence[tuple[str, str]],
        max_tokens: int,
    ) -> str:
        payload = json.dumps(
            {
                "model": label,
                "system": system,
                "messages": list(messages),
                "max_tokens": max_tokens,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def get(self, key: str) -> CachedAnswer | None:
        with self._db() as db:
            row = db.execute(
                "SELECT text, input_tokens, output_tokens FROM answers WHERE key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            db.execute("UPDATE answers SET hits = hits + 1 WHERE key = ?", (key,))
        return CachedAnswer(text=row[0], input_tokens=row[1], output_tokens=row[2])

    def put(self, key: str, label: str, answer: CachedAnswer) -> None:
        with self._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO answers "
                "(key, model, text, input_tokens, output_tokens, at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    key,
                    label,
                    answer.text,
                    answer.input_tokens,
                    answer.output_tokens,
                    time.time(),
                ),
            )

    def stats(self) -> dict[str, int]:
        """Answers stored and times one was reused instead of paid for."""
        if not self.path.exists():
            return {"answers": 0, "reused": 0}
        with self._db() as db:
            answers, reused = db.execute(
                "SELECT COUNT(*), COALESCE(SUM(hits), 0) FROM answers"
            ).fetchone()
        return {"answers": int(answers), "reused": int(reused)}
