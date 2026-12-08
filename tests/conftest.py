from __future__ import annotations

import pytest

from helpers import BASELINE, GATES, good_results, run, write_json


@pytest.fixture
def work(tmp_path, monkeypatch):
    """A folder to work in, so every path in the output is relative and short."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    return tmp_path


@pytest.fixture
def project(work, capsys):
    """Sealed test gates, a passing results file and a baseline file."""
    (work / "gates.toml").write_text(GATES, encoding="utf-8")
    write_json("results.json", good_results())
    write_json("baseline.json", BASELINE)
    code, _ = run(capsys, "seal", "gates.toml")
    assert code == 0
    return work
