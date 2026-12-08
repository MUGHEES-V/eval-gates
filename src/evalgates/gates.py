"""Reading and checking the gates file."""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass

from evalgates.errors import InputError

COMPARISONS = (">=", "<=", ">", "<", "==")
USES = ("value", "low", "high")
KINDS = ("threshold", "evidence", "baseline")
BETTER = ("higher", "lower")

_COMMON = {"name", "kind", "metric", "note"}
_ALLOWED = {
    "threshold": _COMMON | {"op", "threshold", "target", "tolerance", "use"},
    "evidence": set(_COMMON),
    "baseline": _COMMON | {"better", "margin", "baseline_metric", "use"},
}


@dataclass(frozen=True)
class Gate:
    name: str
    kind: str
    metric: str
    op: str | None = None
    threshold: float | None = None
    target: float | None = None
    tolerance: float | None = None
    margin: float | None = None
    better: str = "higher"
    baseline_metric: str | None = None
    use: str = "value"
    note: str = ""


def _number(label: str, field: str, value: object, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label}: '{field}' must be a number")
    value = float(value)
    if not math.isfinite(value):
        raise InputError(f"{label}: '{field}' must be a finite number")
    if minimum is not None and value < minimum:
        raise InputError(f"{label}: '{field}' must be at least {minimum:g}")
    return value


def _text(label: str, field: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{label}: '{field}' must be non-empty text")
    return value


def _parse_gate(index: int, raw: object) -> Gate:
    if not isinstance(raw, dict):
        raise InputError(f"gate {index}: must be a table")
    name = raw.get("name")
    label = f"gate {index}" if not isinstance(name, str) or not name.strip() else f"gate '{name}'"
    kind = raw.get("kind", "threshold")
    if kind not in KINDS:
        raise InputError(f"{label}: 'kind' must be one of {', '.join(KINDS)}")
    for key in raw:
        if key not in _ALLOWED[kind]:
            raise InputError(f"{label}: unknown field '{key}' for a {kind} gate")
    name = _text(label, "name", name)
    metric = _text(label, "metric", raw.get("metric"))
    note = raw.get("note", "")
    if not isinstance(note, str):
        raise InputError(f"{label}: 'note' must be text")
    use = raw.get("use", "value")
    if use not in USES:
        raise InputError(f"{label}: 'use' must be one of {', '.join(USES)}")

    if kind == "evidence":
        return Gate(name=name, kind=kind, metric=metric, note=note)

    if kind == "baseline":
        better = raw.get("better", "higher")
        if better not in BETTER:
            raise InputError(f"{label}: 'better' must be 'higher' or 'lower'")
        if "margin" not in raw:
            raise InputError(f"{label}: a baseline gate needs 'margin'")
        margin = _number(label, "margin", raw["margin"], minimum=0.0)
        base_metric = raw.get("baseline_metric")
        if base_metric is not None:
            base_metric = _text(label, "baseline_metric", base_metric)
        return Gate(
            name=name, kind=kind, metric=metric, margin=margin, better=better,
            baseline_metric=base_metric, use=use, note=note,
        )

    op = raw.get("op")
    if op == "within":
        if "threshold" in raw:
            raise InputError(f"{label}: a 'within' gate takes 'target' and 'tolerance', not 'threshold'")
        for field in ("target", "tolerance"):
            if field not in raw:
                raise InputError(f"{label}: a 'within' gate needs '{field}'")
        return Gate(
            name=name, kind=kind, metric=metric, op=op,
            target=_number(label, "target", raw["target"]),
            tolerance=_number(label, "tolerance", raw["tolerance"], minimum=0.0),
            use=use, note=note,
        )
    if op not in COMPARISONS:
        raise InputError(f"{label}: 'op' must be one of {', '.join(COMPARISONS)} or within")
    for field in ("target", "tolerance"):
        if field in raw:
            raise InputError(f"{label}: '{field}' belongs to a 'within' gate")
    if "threshold" not in raw:
        raise InputError(f"{label}: a comparison gate needs 'threshold'")
    return Gate(
        name=name, kind=kind, metric=metric, op=op,
        threshold=_number(label, "threshold", raw["threshold"]), use=use, note=note,
    )


def parse_gates(text: str) -> tuple[str, list[Gate]]:
    """Returns the title (may be empty) and the gates, or raises InputError."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise InputError(f"gates file is not valid TOML: {exc}") from None
    for key in data:
        if key not in ("title", "gate"):
            raise InputError(f"gates file: unknown top-level key '{key}'")
    title = data.get("title", "")
    if not isinstance(title, str):
        raise InputError("gates file: 'title' must be text")
    raw_gates = data.get("gate")
    if not isinstance(raw_gates, list) or not raw_gates:
        raise InputError("gates file: no [[gate]] entries")
    gates = [_parse_gate(i + 1, raw) for i, raw in enumerate(raw_gates)]
    seen: set[str] = set()
    for gate in gates:
        if gate.name in seen:
            raise InputError(f"gates file: two gates are named '{gate.name}'")
        seen.add(gate.name)
    return title, gates


def needs_baseline(gates: list[Gate]) -> bool:
    return any(gate.kind == "baseline" for gate in gates)
