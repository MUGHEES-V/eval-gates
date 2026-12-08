import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import evalgates
from evalgates.util import sha256_bytes

from helpers import BASELINE, GATES, good_results, run, write_json

CHECK = ("check", "gates.toml", "results.json", "--baseline", "baseline.json")


# --- exit codes -------------------------------------------------------------------------

def test_all_gates_pass_exit_0(project, capsys):
    code, out = run(capsys, *CHECK)
    assert code == 0
    assert "6 of 6 gates passed. PASS" in out


def test_some_gate_fails_exit_1(project, capsys):
    write_json("results.json", good_results(m={"acc": {"value": 0.9, "low": 0.5}, "f1": 0.8, "bias": 0.01, "lat": 90}))
    code, out = run(capsys, *CHECK)
    assert code == 1
    assert "5 of 6 gates passed. FAIL" in out
    assert "acc low: 0.5 does not satisfy >= 0.8" in out
    assert "mark chosen because: judge the low end" in out


def test_every_gate_failing_says_zero_of_six(project, capsys):
    write_json("results.json", {})
    code, out = run(capsys, *CHECK)
    assert code == 1
    assert "0 of 6 gates passed. FAIL" in out
    assert out.count("missing: nothing at") == 6


def test_single_failure_does_not_hide_behind_the_rest(project, capsys):
    data = good_results()
    data["ev"]["site"] = False
    write_json("results.json", data)
    code, out = run(capsys, *CHECK)
    assert code == 1 and "5 of 6" in out


def test_changed_gates_exit_2(project, capsys):
    (project / "gates.toml").write_text(GATES.replace("threshold = 0.8", "threshold = 0.5"), encoding="utf-8")
    code, out = run(capsys, *CHECK)
    assert code == 2
    assert "REFUSED" in out and "no longer matches its lock" in out
    assert "No verdict was given." in out


def test_a_single_added_space_is_a_change(project, capsys):
    (project / "gates.toml").write_text(GATES + " ", encoding="utf-8")
    code, _ = run(capsys, *CHECK)
    assert code == 2


def test_crlf_checkout_of_the_same_gates_is_not_a_change(project, capsys):
    (project / "gates.toml").write_bytes(GATES.replace("\n", "\r\n").encode())
    code, _ = run(capsys, *CHECK)
    assert code == 0


def test_missing_lock_exit_2(project, capsys):
    (project / "gates.toml.lock").unlink()
    code, out = run(capsys, *CHECK)
    assert code == 2 and "no lock file" in out and "--unsealed" in out


def test_lock_option(project, capsys):
    (project / "gates.toml.lock").rename(project / "elsewhere.lock")
    assert run(capsys, *CHECK)[0] == 2
    assert run(capsys, *CHECK, "--lock", "elsewhere.lock")[0] == 0


def test_bad_input_exit_3(project, capsys):
    assert run(capsys, "check", "gates.toml", "missing.json", "--baseline", "baseline.json")[0] == 3
    assert run(capsys, "check", "missing.toml", "results.json")[0] == 3
    assert run(capsys, "check", "gates.toml", "results.json", "--baseline", "missing.json")[0] == 3


def test_results_not_json_exit_3(project, capsys):
    (project / "results.json").write_text("{oops", encoding="utf-8")
    code, out = run(capsys, *CHECK)
    assert code == 3 and "not valid JSON" in out


def test_results_not_an_object_exit_3(project, capsys):
    (project / "results.json").write_text("[1, 2]", encoding="utf-8")
    code, out = run(capsys, *CHECK)
    assert code == 3 and "JSON object" in out


def test_baseline_not_an_object_exit_3(project, capsys):
    (project / "baseline.json").write_text("3", encoding="utf-8")
    assert run(capsys, *CHECK)[0] == 3


def test_baseline_gate_without_baseline_file_exit_3(project, capsys):
    code, out = run(capsys, "check", "gates.toml", "results.json")
    assert code == 3 and "--baseline" in out


def test_gates_without_baseline_gate_need_no_baseline(work, capsys):
    text = '[[gate]]\nname = "a"\nmetric = "x"\nop = ">="\nthreshold = 1\n'
    (work / "gates.toml").write_text(text, encoding="utf-8")
    write_json("results.json", {"x": 1})
    run(capsys, "seal", "gates.toml")
    code, out = run(capsys, "check", "gates.toml", "results.json")
    assert code == 0 and "1 of 1 gates passed" in out


def test_invalid_gates_file_exit_3(work, capsys):
    (work / "gates.toml").write_text("this is not toml = = =", encoding="utf-8")
    write_json("results.json", {})
    code, out = run(capsys, "check", "gates.toml", "results.json")
    assert code == 3 and "not valid TOML" in out


def test_gates_file_not_utf8_exit_3(work, capsys):
    (work / "gates.toml").write_bytes(b"\xff\xfe\x00bad")
    write_json("results.json", {})
    assert run(capsys, "check", "gates.toml", "results.json")[0] == 3


def test_usage_errors_exit_3_not_2(work, capsys):
    assert run(capsys)[0] == 3
    assert run(capsys, "check")[0] == 3
    assert run(capsys, "check", "a", "b", "--format", "xml")[0] == 3
    assert run(capsys, "nonsense")[0] == 3


def test_version_and_help_exit_0(capsys):
    code, out = run(capsys, "--version")
    assert code == 0 and evalgates.__version__ in out
    assert run(capsys, "--help")[0] == 0


# --- the link between results and gates -------------------------------------------------

def test_results_hash_that_matches(project, capsys):
    data = good_results()
    data["gates_sha256"] = sha256_bytes((project / "gates.toml").read_bytes())
    write_json("results.json", data)
    code, out = run(capsys, *CHECK)
    assert code == 0 and "carry the hash of these gates, and it matches" in out


def test_results_hash_in_capitals_and_with_spaces_still_matches(project, capsys):
    data = good_results()
    data["gates_sha256"] = " " + sha256_bytes((project / "gates.toml").read_bytes()).upper() + " "
    write_json("results.json", data)
    assert run(capsys, *CHECK)[0] == 0


def test_results_hash_that_differs_exit_2(project, capsys):
    data = good_results()
    data["gates_sha256"] = "0" * 64
    write_json("results.json", data)
    code, out = run(capsys, *CHECK)
    assert code == 2 and "produced under other gates" in out


def test_results_hash_that_is_not_text_exit_2(project, capsys):
    data = good_results()
    data["gates_sha256"] = 12345
    write_json("results.json", data)
    assert run(capsys, *CHECK)[0] == 2


def test_results_without_hash_are_accepted_with_a_notice(project, capsys):
    code, out = run(capsys, *CHECK)
    assert code == 0 and "carry no gates hash" in out


def test_require_results_hash(project, capsys):
    code, out = run(capsys, *CHECK, "--require-results-hash")
    assert code == 2 and "--require-results-hash" in out
    data = good_results()
    data["gates_sha256"] = sha256_bytes((project / "gates.toml").read_bytes())
    write_json("results.json", data)
    assert run(capsys, *CHECK, "--require-results-hash")[0] == 0


# --- unsealed ---------------------------------------------------------------------------

def test_unsealed_is_loud_in_text(project, capsys):
    (project / "gates.toml.lock").unlink()
    code, out = run(capsys, *CHECK, "--unsealed")
    assert code == 0
    assert out.startswith("!" * 72)
    assert "UNSEALED RUN" in out and "NOT SEALED" in out
    assert out.strip().endswith("This verdict comes from an UNSEALED run.")


def test_unsealed_is_loud_in_markdown_and_json(project, capsys):
    (project / "gates.toml.lock").unlink()
    code, out = run(capsys, *CHECK, "--unsealed", "--format", "markdown")
    assert out.startswith("> **UNSEALED RUN")
    code, out = run(capsys, *CHECK, "--unsealed", "--format", "json")
    data = json.loads(out)
    assert data["sealed"] is False and data["sealed_at"] is None
    assert "UNSEALED RUN" in data["warnings"][0]


def test_sealed_run_has_no_warning(project, capsys):
    code, out = run(capsys, *CHECK)
    assert "UNSEALED" not in out and "NOT SEALED" not in out
    assert json.loads(run(capsys, *CHECK, "--format", "json")[1])["warnings"] == []


def test_unsealed_does_not_excuse_changed_gates(project, capsys):
    (project / "gates.toml").write_text(GATES + "\n", encoding="utf-8")
    code, _ = run(capsys, *CHECK, "--unsealed")
    assert code == 2


# --- output formats ---------------------------------------------------------------------

def test_text_table(project, capsys):
    code, out = run(capsys, *CHECK)
    lines = out.splitlines()
    header = next(line for line in lines if line.startswith("Gate"))
    assert header.split() == ["Gate", "Judged", "Observed", "Required", "Verdict"]
    row = next(line for line in lines if line.startswith("acc low"))
    assert "low" in row and "0.85" in row and ">= 0.8" in row and row.endswith("PASS")
    assert "test gates" in lines[0]


def test_markdown_table(project, capsys):
    write_json("results.json", good_results(ev={"site": False}))
    code, out = run(capsys, *CHECK, "--format", "markdown")
    assert code == 1
    lines = out.splitlines()
    assert lines[0] == "### evalgates: 5 of 6 gates passed (FAIL)"
    assert "| Gate | Judged | Observed | Required | Verdict |" in lines
    assert "|---|---|---|---|---|" in lines
    assert "| acc low | low | 0.85 | >= 0.8 | PASS |" in lines
    assert "| site | - | false | true | FAIL |" in lines
    assert any(line.startswith("- **site**: evidence is false, not true.") for line in lines)


def test_markdown_escapes_pipes_in_names(work, capsys):
    text = '[[gate]]\nname = "a | b"\nmetric = "x"\nop = ">="\nthreshold = 1\n'
    (work / "gates.toml").write_text(text, encoding="utf-8")
    write_json("results.json", {"x": 2})
    run(capsys, "seal", "gates.toml")
    code, out = run(capsys, "check", "gates.toml", "results.json", "--format", "markdown")
    assert "| a \\| b | value | 2 | >= 1 | PASS |" in out


def test_json_output(project, capsys):
    write_json("results.json", good_results(ev={"site": False}))
    code, out = run(capsys, *CHECK, "--format", "json")
    data = json.loads(out)
    assert code == 1 and data["exit_code"] == 1 and data["status"] == "fail"
    assert data["passed"] == 5 and data["total"] == 6 and data["summary"] == "5 of 6 gates passed"
    assert data["sealed"] is True and data["results_gates_hash"] == "absent"
    assert data["gates_sha256"] == sha256_bytes((project / "gates.toml").read_bytes())
    assert data["title"] == "test gates" and data["ledger"] is None and data["git"] is None
    names = [g["name"] for g in data["gates"]]
    assert names == ["acc low", "f1", "bias", "latency", "site", "vs base"]
    site = data["gates"][4]
    assert site["passed"] is False and site["reason"] == "evidence is false, not true"
    assert set(site) == {"name", "kind", "metric", "judged", "observed", "required", "passed", "reason", "note"}


def test_json_passing_run(project, capsys):
    code, out = run(capsys, *CHECK, "--format", "json")
    data = json.loads(out)
    assert code == 0 and data["status"] == "pass" and data["passed"] == 6


def test_json_for_refusal_and_bad_input(project, capsys):
    (project / "gates.toml.lock").unlink()
    code, out = run(capsys, *CHECK, "--format", "json")
    data = json.loads(out)
    assert code == 2 and data["status"] == "refused" and data["exit_code"] == 2
    code, out = run(capsys, "check", "gates.toml", "nope.json", "--format", "json")
    data = json.loads(out)
    assert code == 3 and data["status"] == "error" and data["exit_code"] == 3


def test_markdown_for_refusal_and_bad_input(project, capsys):
    (project / "gates.toml.lock").unlink()
    code, out = run(capsys, *CHECK, "--format", "markdown")
    assert code == 2 and out.startswith("### evalgates: Refused")
    code, out = run(capsys, "check", "gates.toml", "nope.json", "--format", "markdown")
    assert code == 3 and out.startswith("### evalgates: Bad input")


def test_nan_in_the_results_file_is_a_failed_gate_not_a_crash(project, capsys):
    text = json.dumps(good_results()).replace("0.8,", "NaN,")
    assert "NaN" in text
    (project / "results.json").write_text(text, encoding="utf-8")
    code, out = run(capsys, *CHECK)
    assert code == 1
    assert "f1: is NaN" in out
    assert "vs base: is NaN" in out
    assert "4 of 6 gates passed" in out


# --- the real command line --------------------------------------------------------------

def test_module_entry_point_in_a_subprocess(project):
    package_parent = str(Path(evalgates.__file__).resolve().parent.parent)
    env = dict(os.environ, PYTHONPATH=package_parent)
    env.pop("SOURCE_DATE_EPOCH", None)

    def go(*args):
        return subprocess.run(
            [sys.executable, "-m", "evalgates", *args], cwd=project, env=env,
            capture_output=True, text=True, timeout=60,
        )

    done = go("check", "gates.toml", "results.json", "--baseline", "baseline.json")
    assert done.returncode == 0 and "6 of 6 gates passed" in done.stdout
    write_json(project / "results.json", {})
    assert go("check", "gates.toml", "results.json", "--baseline", "baseline.json").returncode == 1
    (project / "gates.toml.lock").unlink()
    assert go("check", "gates.toml", "results.json", "--baseline", "baseline.json").returncode == 2
    assert go("check", "gates.toml", "nope.json", "--baseline", "baseline.json").returncode == 3
    assert go("bogus").returncode == 3
    done = go("hash", "gates.toml")
    assert done.returncode == 0 and done.stdout.strip() == sha256_bytes((project / "gates.toml").read_bytes())
