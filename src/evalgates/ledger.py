"""The ledger of looks at the sealed split: one look per set of gates, unless a reason is given."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from evalgates.errors import InputError, Refusal

SEALED_SPLITS = ("sealed", "final")


@dataclass
class LedgerNote:
    kind: str  # "first", "repeat" or "again"
    distinct_looks: int
    reasons: list[dict] = field(default_factory=list)
    other_gates_looks: int = 0

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "distinct_looks_under_these_gates": self.distinct_looks,
            "again_reasons": self.reasons,
            "looks_under_other_gates": self.other_gates_looks,
        }


def default_ledger_path(gates_path: str | Path) -> Path:
    return Path(str(gates_path) + ".ledger.jsonl")


def is_sealed_split(results: object) -> bool:
    return isinstance(results, dict) and results.get("split") in SEALED_SPLITS


def read_ledger(path: str | Path) -> list[dict]:
    ledger = Path(path)
    if not ledger.exists():
        return []
    entries = []
    try:
        lines = ledger.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise Refusal(f"the ledger '{path}' cannot be read: {exc}") from None
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            raise Refusal(f"the ledger '{path}' is damaged at line {number}") from None
        if not isinstance(entry, dict) or "gates_sha256" not in entry or "results_sha256" not in entry:
            raise Refusal(f"the ledger '{path}' is damaged at line {number}")
        entries.append(entry)
    return entries


def decide(entries: list[dict], gates_sha: str, results_sha: str, again: str | None, now: str) -> LedgerNote:
    """Refuses a second, different look at the sealed split unless a reason is given."""
    prior = [e for e in entries if e["gates_sha256"] == gates_sha]
    seen = {e["results_sha256"] for e in prior}
    reasons = [
        {"time": e.get("time", ""), "reason": e["again"]}
        for e in prior
        if e.get("again")
    ]
    other = len({e["results_sha256"] for e in entries if e["gates_sha256"] != gates_sha})
    if not prior:
        return LedgerNote("first", 1, reasons, other)
    if results_sha in seen:
        return LedgerNote("repeat", len(seen), reasons, other)
    if not again:
        raise Refusal(
            f"the sealed split was already looked at under these gates ({len(seen)} different "
            "set of results in the ledger). A look at new results needs --again \"reason\", "
            "and the reason is kept in the ledger."
        )
    reasons.append({"time": now, "reason": again})
    return LedgerNote("again", len(seen) + 1, reasons, other)


def append(path: str | Path, entry: dict) -> None:
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
    except OSError as exc:
        raise InputError(f"cannot write the ledger '{path}': {exc.strerror or exc}") from None
