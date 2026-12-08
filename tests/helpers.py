"""Shared test data and helpers."""

from __future__ import annotations

import json
from pathlib import Path

from evalgates.cli import main

GATES = """\
title = "test gates"

[[gate]]
name = "acc low"
metric = "m.acc"
op = ">="
threshold = 0.8
use = "low"
note = "judge the low end"

[[gate]]
name = "f1"
metric = "m.f1"
op = ">"
threshold = 0.7

[[gate]]
name = "bias"
metric = "m.bias"
op = "within"
target = 0.0
tolerance = 0.05

[[gate]]
name = "latency"
metric = "m.lat"
op = "<="
threshold = 100

[[gate]]
name = "site"
kind = "evidence"
metric = "ev.site"

[[gate]]
name = "vs base"
kind = "baseline"
metric = "m.f1"
margin = 0.02
"""


def good_results(**overrides) -> dict:
    data = {
        "m": {
            "acc": {"value": 0.9, "low": 0.85, "high": 0.95},
            "f1": 0.8,
            "bias": 0.01,
            "lat": 90,
        },
        "ev": {"site": True},
    }
    for key, value in overrides.items():
        data[key] = value
    return data


BASELINE = {"m": {"f1": 0.81}}


def write_json(path: Path | str, data: object) -> Path:
    path = Path(path)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def run(capsys, *argv: str) -> tuple[int, str]:
    """Runs the command line in-process and returns the exit code and what it printed."""
    capsys.readouterr()
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out + captured.err
