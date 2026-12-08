"""The files in examples/ and the README's sample blocks."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import evalgates
from evalgates.util import sha256_bytes

from helpers import run

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"


@pytest.fixture
def examples(work):
    folder = work / "examples"
    shutil.copytree(EXAMPLES, folder, ignore=shutil.ignore_patterns("*.lock", "*.ledger.jsonl"))
    os.chdir(folder)
    return folder


BASE = ("--baseline", "baseline.json")


def test_every_example_file_says_it_is_made_up():
    for path in EXAMPLES.iterdir():
        text = path.read_text(encoding="utf-8")
        assert "MADE-UP EXAMPLE" in text, path.name


def test_example_results_carry_the_hash_of_the_example_gates():
    gates_hash = sha256_bytes((EXAMPLES / "gates.toml").read_bytes())
    for name in ("results_sealed.json", "results_sealed_rerun.json"):
        data = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
        assert data["gates_sha256"] == gates_hash, name


def test_example_run_that_passes(examples, capsys):
    assert run(capsys, "seal", "gates.toml")[0] == 0
    code, out = run(capsys, "check", "gates.toml", "results_sealed.json", *BASE)
    assert code == 0 and "6 of 6 gates passed. PASS" in out


def test_example_run_that_fails(examples, capsys):
    run(capsys, "seal", "gates.toml")
    code, out = run(capsys, "check", "gates.toml", "results_dev.json", *BASE)
    assert code == 1 and "2 of 6 gates passed. FAIL" in out


def test_example_ledger_story(examples, capsys):
    run(capsys, "seal", "gates.toml")
    assert run(capsys, "check", "gates.toml", "results_sealed.json", *BASE)[0] == 0
    assert run(capsys, "check", "gates.toml", "results_sealed_rerun.json", *BASE)[0] == 2
    code, out = run(capsys, "check", "gates.toml", "results_sealed_rerun.json", *BASE, "--again", "why")
    assert code == 1 and "3 of 6 gates passed" in out


def test_example_gates_edge_values_sit_exactly_on_the_marks(examples, capsys):
    # the rerun file has bias 0.02 against "within 0.02 of 0": on the mark, so it passes
    run(capsys, "seal", "gates.toml")
    run(capsys, "check", "gates.toml", "results_sealed.json", *BASE)
    code, out = run(capsys, "check", "gates.toml", "results_sealed_rerun.json", *BASE, "--again", "x", "--format", "json")
    gates = {g["name"]: g for g in json.loads(out)["gates"]}
    assert gates["prediction bias"]["passed"] is True


def test_readme_sample_blocks_match_a_fresh_run():
    package_parent = str(Path(evalgates.__file__).resolve().parent.parent)
    env = dict(os.environ, PYTHONPATH=package_parent)
    done = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "make_sample.py"), "--check"],
        capture_output=True, text=True, env=env, timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
