"""Data access for blocks: a DuckDB store with three schemas, and an outbox folder.

    raw    the data as it arrived (CSV / parquet files loaded by the runner)
    clean  data a block has cleaned or joined
    kpi    numbers a block has computed

A data dir looks like this; the store loads all of it except _key/:

    DATA_DIR/<table>.csv          -> raw.<table>
    DATA_DIR/<folder>/*.md        -> store.documents("<folder>")
    DATA_DIR/meta.json            -> store.meta
    DATA_DIR/_key/answer_key.json    never read: the store refuses it

`query()` is read-only and cannot read files.

The store is in memory and lives for one run, so `write()` to clean.* and kpi.*
works in a dry run too: those are the run's working tables, and later blocks can
query them. What a dry run refuses is anything that leaves the run: `Outbox.write()`
records the planned file instead of writing it, and approval steps stay pending.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import duckdb
from pydantic import BaseModel

from contract.record import StoreEvent
from contract.scoring import KEY_DIR, is_key_path

SCHEMAS = ("raw", "clean", "kpi")
WRITABLE_SCHEMAS = ("clean", "kpi")
_READ_KEYWORDS = ("select", "with", "describe", "show", "summarize", "from")
_TABLE = re.compile(r"^(raw|clean|kpi)\.[a-z_][a-z0-9_]*$")


class StoreError(RuntimeError):
    """A query or write the store does not allow."""


def _sql_type(value: Any) -> str:
    if isinstance(value, bool):
        return "BOOLEAN"
    if isinstance(value, int):
        return "BIGINT"
    if isinstance(value, float):
        return "DOUBLE"
    if isinstance(value, datetime):
        return "TIMESTAMP"
    if isinstance(value, date):
        return "DATE"
    return "VARCHAR"


def _table_name(stem: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", stem.lower())


class Store:
    """DuckDB store. One per run; the runner creates it and hands it to blocks."""

    def __init__(self, *, dry_run: bool = True, path: str = ":memory:") -> None:
        self.dry_run = dry_run
        self.events: list[StoreEvent] = []
        self.meta: dict[str, Any] = {}
        self._documents: dict[str, Path] = {}
        self._con = duckdb.connect(path)
        for schema in SCHEMAS:
            self._con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")

    # Loading input data (runner and tests). Loading is not a change, so it is
    # allowed in a dry run.

    def load_dir(self, data_dir: Path) -> list[str]:
        """Load a data dir: tables into raw.*, document folders, meta.json.

        Refuses a path inside _key/ and never descends into _key/. After loading,
        SQL can no longer read files, so a query cannot reach the answer key.
        """
        data_dir = data_dir.resolve()
        if is_key_path(data_dir):
            raise StoreError(
                f"refusing to load {data_dir}: {KEY_DIR}/ is for scoring only"
            )
        loaded = []
        for path in sorted(data_dir.iterdir()):
            if path.is_dir():
                if path.name != KEY_DIR and not path.name.startswith((".", "_")):
                    docs = sorted(path.glob("*.md"))
                    if docs:
                        self._documents[path.name] = path
                        self.events.append(
                            StoreEvent(
                                kind="load",
                                target=f"documents:{path.name}",
                                rows=len(docs),
                            )
                        )
                        loaded.append(f"documents:{path.name}")
                continue
            if path.name == "meta.json":
                self.meta = dict(json.loads(path.read_text(encoding="utf-8")))
                continue
            reader = {".csv": "read_csv_auto", ".parquet": "read_parquet"}.get(
                path.suffix.lower()
            )
            if reader is None:
                continue
            table = f"raw.{_table_name(path.stem)}"
            quoted = str(path).replace("'", "''")
            self._con.execute(
                f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM {reader}('{quoted}')"
            )
            rows = self._count(table)
            self.events.append(StoreEvent(kind="load", target=table, rows=rows))
            loaded.append(table)
        self._con.execute("SET enable_external_access = false")
        return loaded

    def documents(self, folder: str) -> list[dict[str, str]]:
        """The .md files in DATA_DIR/<folder>/ as {"id", "path", "text"}, by name."""
        if folder == KEY_DIR or folder not in self._documents:
            raise StoreError(
                f"no document folder {folder!r}; loaded: {sorted(self._documents)}"
            )
        docs = [
            {
                "id": p.stem,
                "path": f"{folder}/{p.name}",
                "text": p.read_text(encoding="utf-8"),
            }
            for p in sorted(self._documents[folder].glob("*.md"))
        ]
        self.events.append(
            StoreEvent(kind="read", target=f"documents:{folder}", rows=len(docs))
        )
        return docs

    def load_rows(
        self, table: str, rows: Sequence[Mapping[str, Any] | BaseModel]
    ) -> None:
        """Load rows into a raw table directly. Handy in tests."""
        if not table.startswith("raw."):
            raise StoreError("load_rows() only loads into raw.*; blocks use write()")
        self._replace(table, rows, mode="replace")
        self.events.append(StoreEvent(kind="load", target=table, rows=len(rows)))

    # What blocks use.

    def query(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> list[dict[str, Any]]:
        """Run a read-only query and return rows as dicts."""
        statement = sql.strip().rstrip(";")
        first_word = statement.split(None, 1)[0].lower() if statement else ""
        if first_word not in _READ_KEYWORDS or ";" in statement:
            raise StoreError(
                "query() is read-only and runs one statement; use write() to change data"
            )
        if KEY_DIR in statement:
            raise StoreError(f"query() never reads {KEY_DIR}/: it is for scoring only")
        cursor = self._con.execute(statement, list(params or []))
        columns = [d[0] for d in cursor.description or []]
        rows = [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
        self.events.append(
            StoreEvent(
                kind="read", target=" ".join(statement.split())[:200], rows=len(rows)
            )
        )
        return rows

    def write(
        self,
        table: str,
        rows: Sequence[Mapping[str, Any] | BaseModel],
        *,
        mode: Literal["replace", "append"] = "replace",
    ) -> int:
        """Write rows to clean.<name> or kpi.<name>. Returns rows written.

        Works in a dry run as well: the store is in memory and discarded after the
        run, so this changes nothing outside it.
        """
        if not _TABLE.match(table) or table.split(".")[0] not in WRITABLE_SCHEMAS:
            raise StoreError(
                f"write() only writes clean.<name> or kpi.<name>, not {table!r}"
            )
        self._replace(table, rows, mode=mode)
        self.events.append(
            StoreEvent(kind="write", target=table, rows=len(rows), detail=mode)
        )
        return len(rows)

    def write_query(self, table: str, sql: str) -> int:
        """Build clean.<name> or kpi.<name> from a read-only query, inside DuckDB.

        Much faster than query() then write() for large tables, because no rows pass
        through Python. Works in a dry run, like write(). Returns the row count.
        """
        if not _TABLE.match(table) or table.split(".")[0] not in WRITABLE_SCHEMAS:
            raise StoreError(
                f"write_query() only writes clean.<name> or kpi.<name>, not {table!r}"
            )
        statement = sql.strip().rstrip(";")
        first_word = statement.split(None, 1)[0].lower() if statement else ""
        if first_word not in _READ_KEYWORDS or ";" in statement:
            raise StoreError("write_query() takes one read-only SELECT statement")
        if KEY_DIR in statement:
            raise StoreError(
                f"write_query() never reads {KEY_DIR}/: it is for scoring only"
            )
        self._con.execute(f"CREATE OR REPLACE TABLE {table} AS {statement}")
        rows = self._count(table)
        self.events.append(
            StoreEvent(kind="write", target=table, rows=rows, detail="query")
        )
        return rows

    def tables(self) -> list[str]:
        """Every table in raw, clean and kpi, as schema.name."""
        rows = self._con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables "
            "WHERE table_schema IN ('raw', 'clean', 'kpi') ORDER BY 1, 2"
        ).fetchall()
        return [f"{schema}.{name}" for schema, name in rows]

    # Internals.

    def _count(self, table: str) -> int:
        result = self._con.execute(f"SELECT count(*) FROM {table}").fetchone()
        return int(result[0]) if result else 0

    def _replace(
        self,
        table: str,
        rows: Sequence[Mapping[str, Any] | BaseModel],
        *,
        mode: Literal["replace", "append"],
    ) -> None:
        if not _TABLE.match(table):
            raise StoreError(f"bad table name {table!r}: use schema.name in lower case")
        dicts = [r.model_dump() if isinstance(r, BaseModel) else dict(r) for r in rows]
        if not dicts:
            return
        columns = list(dicts[0])
        if mode == "replace" or table not in self.tables():
            ddl = ", ".join(f'"{c}" {_sql_type(dicts[0][c])}' for c in columns)
            self._con.execute(f"CREATE OR REPLACE TABLE {table} ({ddl})")
        placeholders = ", ".join("?" for _ in columns)
        self._con.executemany(
            f"INSERT INTO {table} VALUES ({placeholders})",
            [[d.get(c) for c in columns] for d in dicts],
        )


class Outbox:
    """A folder for files a block sends out (reports, emails, exports)."""

    def __init__(self, folder: Path, *, dry_run: bool = True) -> None:
        self.folder = folder
        self.dry_run = dry_run
        self.events: list[StoreEvent] = []

    def write(self, name: str, text: str) -> Path | None:
        """Write text to outbox/<name>. In a dry run, record the plan and return None."""
        if Path(name).name != name or not name:
            raise StoreError(
                f"outbox file name must be a plain file name, not {name!r}"
            )
        path = self.folder / name
        if self.dry_run:
            self.events.append(
                StoreEvent(
                    kind="planned_file_write",
                    target=str(path),
                    detail=f"{len(text)} chars",
                )
            )
            return None
        self.folder.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.events.append(
            StoreEvent(kind="file_write", target=str(path), detail=f"{len(text)} chars")
        )
        return path
