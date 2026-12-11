"""Answer keys, results.json, and the helpers to score one against the other.

Answer key (written by data/generate.py to DATA_DIR/_key/answer_key.json):
    {"statement": 3, "seed": 42,
     "records": {"<record_type>": [{"<id field>": "...", "<expected field>": ...}]}}

results.json (written by the runner with --results-out, from `results:` in
usecase.yaml, which maps each record type to a step output):
    {"statement": 3,
     "records": {"<record_type>": [
         {"<id field>": "...", "<predicted field>": ...,
          "evidence": [{"source": "reviews", "id": "R00042", "quote": "..."}]}]},
     "cost_usd": 0.0, "runtime_s": 1.2, "model_calls": 0,
     "complete": true, "errors": []}

`complete` is false when a step failed: the runner still writes every record type
it could build (the others as empty lists) and lists the errors, so a run that
fails half way is scored on what it produced instead of scoring zero.

Matching rules the judges use too: records are paired on the id fields your
statement names for each record type, and a list field is compared as a set
(order and duplicates don't matter).

Judges score results.json with their own scorer, so results.json is what must be
right. The system never reads _key/: the store refuses it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

KEY_DIR = "_key"
KEY_FILE = "answer_key.json"

Record = dict[str, Any]


class Evidence(BaseModel):
    """Where a result came from: a source, the id of the item, and a quote if any."""

    source: str
    id: str
    quote: str | None = None


class ResultRecord(BaseModel):
    """One result: the id fields and predicted fields (any names), plus evidence."""

    model_config = ConfigDict(extra="allow")

    evidence: list[Evidence]


class Results(BaseModel):
    statement: int
    records: dict[str, list[ResultRecord]]
    cost_usd: float
    runtime_s: float
    model_calls: int
    complete: bool = True
    errors: list[str] = Field(default_factory=list)


class AnswerKey(BaseModel):
    statement: int
    seed: int
    records: dict[str, list[Record]]


def is_key_path(path: Path) -> bool:
    """True if the path is in, or is, an answer key folder."""
    return KEY_DIR in path.parts


def key_path(data_dir: Path) -> Path:
    return data_dir / KEY_DIR / KEY_FILE


def write_key(key: AnswerKey, data_dir: Path) -> Path:
    path = key_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(key.model_dump_json(indent=1), encoding="utf-8")
    return path


def load_key(data_dir: Path) -> AnswerKey:
    """Read DATA_DIR/_key/answer_key.json. Only eval scripts call this."""
    return AnswerKey.model_validate_json(key_path(data_dir).read_text(encoding="utf-8"))


def write_results(results: Results, path: Path) -> Path:
    """Write results.json, with each record's evidence listed last."""
    data = results.model_dump(mode="json")
    for records in data["records"].values():
        for i, record in enumerate(records):
            evidence = record.pop("evidence")
            records[i] = {**record, "evidence": evidence}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return path


def load_results(path: Path) -> Results:
    return Results.model_validate_json(path.read_text(encoding="utf-8"))


def as_dicts(records: Sequence[ResultRecord | Mapping[str, Any]]) -> list[Record]:
    return [r.model_dump() if isinstance(r, BaseModel) else dict(r) for r in records]


def guess_id_fields(key_records: Sequence[Mapping[str, Any]]) -> list[str]:
    """Fields named 'id' or ending in '_id' in the first key record.

    Only a guess, and wrong for several statements (an id your results don't
    carry, or an id field not ending in _id). Use the id fields your statement
    page names; research/eval.py asks for them in ID_FIELDS.
    """
    if not key_records:
        return []
    return [k for k in key_records[0] if k == "id" or k.endswith("_id")]


@dataclass
class Joined:
    """Key records paired with their result (None when missing), plus extras."""

    pairs: list[tuple[Record, Record | None]] = field(default_factory=list)
    extra: list[Record] = field(default_factory=list)

    @property
    def coverage(self) -> float:
        """Share of key records that have a result."""
        if not self.pairs:
            return 0.0
        return sum(r is not None for _, r in self.pairs) / len(self.pairs)

    @property
    def results(self) -> list[Record]:
        return [r for _, r in self.pairs if r is not None]


def join(
    key_records: Sequence[Mapping[str, Any]],
    result_records: Sequence[ResultRecord | Mapping[str, Any]],
    id_fields: Sequence[str],
) -> Joined:
    """Pair every key record with the result that has the same id field values."""
    if not id_fields:
        raise ValueError("join needs at least one id field")

    def ident(record: Mapping[str, Any]) -> tuple[str, ...]:
        return tuple(str(record.get(f)) for f in id_fields)

    by_id = {ident(r): r for r in as_dicts(result_records)}
    joined = Joined()
    seen = set()
    for key_record in key_records:
        ident_ = ident(key_record)
        seen.add(ident_)
        joined.pairs.append((dict(key_record), by_id.get(ident_)))
    joined.extra = [r for i, r in by_id.items() if i not in seen]
    return joined


def _as_set(values: Sequence[Any]) -> frozenset[str]:
    return frozenset(json.dumps(v, sort_keys=True, default=str) for v in values)


def same_value(expected: Any, predicted: Any) -> bool:
    """Equal, except that two lists are compared as sets (order doesn't matter)."""
    if isinstance(expected, list | tuple) and isinstance(predicted, list | tuple):
        return _as_set(expected) == _as_set(predicted)
    return bool(expected == predicted)


def accuracy(joined: Joined, field_name: str) -> float:
    """Share of key records whose result has the expected value. Missing = wrong.

    List fields are compared as sets: ["A2", "A1"] matches ["A1", "A2"].
    """
    if not joined.pairs:
        return 0.0
    hits = sum(
        1
        for k, r in joined.pairs
        if r is not None and same_value(k.get(field_name), r.get(field_name))
    )
    return hits / len(joined.pairs)


@dataclass
class PRF:
    tp: int
    fp: int
    fn: int

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def precision_recall(joined: Joined, field_name: str, positive: Any = True) -> PRF:
    """Precision and recall for `field == positive`. Missing results count as negative;
    extra results that predict positive count as false positives."""
    tp = fp = fn = 0
    for key_record, result in joined.pairs:
        expected = key_record.get(field_name) == positive
        predicted = result is not None and result.get(field_name) == positive
        tp += expected and predicted
        fp += predicted and not expected
        fn += expected and not predicted
    fp += sum(r.get(field_name) == positive for r in joined.extra)
    return PRF(tp=tp, fp=fp, fn=fn)


def evidence_rate(
    records: Sequence[Mapping[str, Any]], *, with_quote: bool = False
) -> float:
    """Share of records with at least one evidence item (with a quote, if asked)."""
    if not records:
        return 0.0

    def ok(record: Mapping[str, Any]) -> bool:
        items = record.get("evidence") or []
        return any(not with_quote or item.get("quote") for item in items)

    return sum(ok(r) for r in records) / len(records)


def load_meta(data_dir: Path) -> dict[str, Any]:
    """DATA_DIR/meta.json: {"statement", "seed", "as_of_date", "params"}."""
    path = data_dir / "meta.json"
    return dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else {}
