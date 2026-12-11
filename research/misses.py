"""Write the lines each match method gets wrong.

Each miss keeps the deduction id, the csv line number, the note, and the
agreement ids the method returned against the answer key. A model is not
called. The model file lists the lines exact or fuzzy missed and the
normalized match still got, which is the set a model would be asked to recover.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from shelfguard.agreements import load_agreements
from shelfguard.csvdata import load_deductions, read_rows
from shelfguard.matching import match_one


def capture(data_dir: Path, out_dir: Path | None = None) -> dict:
    key_path = data_dir / "_key" / "answer_key.json"
    if not key_path.exists():
        raise FileNotFoundError(key_path)
    key = json.loads(key_path.read_text(encoding="utf-8"))
    expected = {
        row["deduction_id"]: list(row.get("agreement_ids") or [])
        for row in key["records"]["deductions"]
    }
    stores = read_rows(data_dir / "stores.csv")
    agreements = load_agreements(data_dir / "agreements", stores)
    deductions = load_deductions(data_dir / "deductions.csv")
    line_of = _line_numbers(data_dir / "deductions.csv")
    folder = out_dir or Path(__file__).resolve().parent / "misses"
    folder.mkdir(parents=True, exist_ok=True)

    by_method: dict[str, list[dict]] = {}
    for method in ("literal", "fuzzy", "normalized"):
        misses = []
        for deduction in deductions:
            got = match_one(deduction, agreements, method=method, guard=True)
            want = expected.get(deduction.deduction_id, [])
            if got == want:
                continue
            misses.append(
                {
                    "deduction_id": deduction.deduction_id,
                    "line": line_of.get(deduction.deduction_id),
                    "reference_text": deduction.reference_text,
                    "expected_agreements": want,
                    "got_agreements": got,
                    "agreement_files": [f"{item}.md" for item in want],
                }
            )
        by_method[method] = misses
        _write(folder / f"{method}.jsonl", misses)

    missed_by_normalized = {row["deduction_id"] for row in by_method["normalized"]}
    seen: set[str] = set()
    caught = []
    for row in by_method["literal"] + by_method["fuzzy"]:
        if row["deduction_id"] in missed_by_normalized or row["deduction_id"] in seen:
            continue
        seen.add(row["deduction_id"])
        caught.append(
            {
                **row,
                "judge": "not called",
                "note": "Exact or fuzzy missed this line. Normalized match got it, so a model is not called.",
            }
        )
    still_wrong = [
        {
            **row,
            "judge": "not called",
            "note": "Normalized match missed this line. No second model is called, because no model is configured.",
        }
        for row in by_method["normalized"]
    ]
    _write(folder / "caught_without_model.jsonl", caught)
    _write(folder / "model.jsonl", still_wrong)
    summary = {
        "literal_misses": len(by_method["literal"]),
        "fuzzy_misses": len(by_method["fuzzy"]),
        "normalized_misses": len(by_method["normalized"]),
        "caught_without_a_model": len(caught),
        "model_calls": 0,
        "lines_a_model_could_still_be_asked": len(still_wrong),
        "folder": str(folder),
    }
    (folder / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


def _line_numbers(path: Path) -> dict[str, int]:
    found: dict[str, int] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for index, row in enumerate(csv.DictReader(handle), start=2):
            found[row["deduction_id"]] = index
    return found


def _write(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
