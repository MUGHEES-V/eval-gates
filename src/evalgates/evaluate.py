"""Judging one gate against the results. A gate that cannot be judged fails, with the reason."""

from __future__ import annotations

import math
import operator
from dataclasses import asdict, dataclass

from evalgates.gates import Gate

# Slack for floating-point noise in differences such as 0.80 - 0.78, used only by the
# "within" and "baseline" forms, where a subtraction is involved.
EPS = 1e-12

OPS = {
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
    "==": operator.eq,
}


class _Unusable(Exception):
    """The number a gate needs is missing or is not a usable number."""


@dataclass(frozen=True)
class GateResult:
    name: str
    kind: str
    metric: str
    judged: str
    observed: str
    required: str
    passed: bool
    reason: str
    note: str

    def to_dict(self) -> dict:
        return asdict(self)


def fmt(value: float) -> str:
    return format(value, ".10g")


def lookup(data: object, path: str) -> object:
    """Follow a dotted path into nested objects (and lists, by position)."""
    current = data
    walked: list[str] = []
    for part in path.split("."):
        walked.append(part)
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            raise _Unusable(f"missing: nothing at '{'.'.join(walked)}'")
    return current


_TYPE_NAMES = {str: "text", type(None): "null", list: "a list", dict: "an object"}


def _as_float(raw: object) -> float:
    if isinstance(raw, bool):
        raise _Unusable(f"is {str(raw).lower()}, not a number")
    if not isinstance(raw, (int, float)):
        raise _Unusable(f"is {_TYPE_NAMES.get(type(raw), type(raw).__name__)}, not a number")
    try:
        value = float(raw)
    except OverflowError:
        raise _Unusable("is too large to be a number here") from None
    if math.isnan(value):
        raise _Unusable("is NaN")
    if math.isinf(value):
        raise _Unusable("is infinite")
    return value


def pick_number(raw: object, use: str) -> float:
    """The number to judge: the value, or one end of an interval."""
    if isinstance(raw, dict):
        if use not in raw:
            raise _Unusable(f"interval has no '{use}'")
        raw = raw[use]
    elif use != "value":
        raise _Unusable(f"is a plain number, so there is no '{use}' to judge")
    return _as_float(raw)


def _threshold(gate: Gate, results: object) -> GateResult:
    value = pick_number(lookup(results, gate.metric), gate.use)
    required = _required_text(gate)
    if gate.op == "within":
        passed = abs(value - gate.target) <= gate.tolerance + EPS
        reason = "" if passed else f"{fmt(value)} is {fmt(abs(value - gate.target))} from {fmt(gate.target)}"
    else:
        passed = OPS[gate.op](value, gate.threshold)
        reason = "" if passed else f"{fmt(value)} does not satisfy {required}"
    return _result(gate, gate.use, fmt(value), required, passed, reason)


def _evidence(gate: Gate, results: object) -> GateResult:
    value = lookup(results, gate.metric)
    passed = value is True
    reason = "" if passed else f"evidence is {_describe(value)}, not true"
    return _result(gate, "", "true" if passed else _describe(value), "true", passed, reason)


def _describe(value: object) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    return repr(value)


def _baseline(gate: Gate, results: object, baseline: object) -> GateResult:
    value = pick_number(lookup(results, gate.metric), gate.use)
    base_path = gate.baseline_metric or gate.metric
    try:
        base = pick_number(lookup(baseline, base_path), gate.use)
    except _Unusable as exc:
        raise _Unusable(f"baseline file: {exc}") from None
    worse_by = base - value if gate.better == "higher" else value - base
    direction = "below" if gate.better == "higher" else "above"
    required = _required_text(gate)
    passed = worse_by <= gate.margin + EPS
    observed = f"{fmt(value)} (baseline {fmt(base)})"
    reason = "" if passed else f"{fmt(worse_by)} {direction} the baseline, more than {fmt(gate.margin)}"
    return _result(gate, gate.use, observed, required, passed, reason)


def _result(gate: Gate, judged: str, observed: str, required: str, passed: bool, reason: str) -> GateResult:
    return GateResult(
        name=gate.name, kind=gate.kind, metric=gate.metric, judged=judged, observed=observed,
        required=required, passed=passed, reason=reason, note=gate.note,
    )


def evaluate_gate(gate: Gate, results: object, baseline: object | None = None) -> GateResult:
    try:
        if gate.kind == "evidence":
            return _evidence(gate, results)
        if gate.kind == "baseline":
            return _baseline(gate, results, baseline)
        return _threshold(gate, results)
    except _Unusable as exc:
        return _result(gate, gate.use if gate.kind != "evidence" else "", "n/a", _required_text(gate), False, str(exc))


def _required_text(gate: Gate) -> str:
    if gate.kind == "evidence":
        return "true"
    if gate.kind == "baseline":
        direction = "below" if gate.better == "higher" else "above"
        return f"at most {fmt(gate.margin)} {direction} baseline"
    if gate.op == "within":
        return f"within {fmt(gate.tolerance)} of {fmt(gate.target)}"
    return f"{gate.op} {fmt(gate.threshold)}"


def evaluate_all(gates: list[Gate], results: object, baseline: object | None = None) -> list[GateResult]:
    return [evaluate_gate(gate, results, baseline) for gate in gates]
