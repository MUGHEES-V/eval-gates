import json

import pytest

from evalgates.errors import Refusal
from evalgates.ledger import decide, is_sealed_split, read_ledger

from helpers import GATES, good_results, run, write_json

CHECK = ("check", "gates.toml", "results.json", "--baseline", "baseline.json")


def sealed_results(**changes):
    data = good_results()
    data["split"] = "sealed"
    data["m"]["f1"] = changes.get("f1", 0.8)
    return data


def ledger_lines(work):
    path = work / "gates.toml.ledger.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_which_splits_count_as_sealed():
    assert is_sealed_split({"split": "sealed"})
    assert is_sealed_split({"split": "final"})
    assert not is_sealed_split({"split": "validation"})
    assert not is_sealed_split({"split": ["sealed"]})
    assert not is_sealed_split({})
    assert not is_sealed_split([])


def test_unsealed_split_is_not_recorded(project, capsys):
    code, _ = run(capsys, *CHECK)
    assert code == 0
    assert not (project / "gates.toml.ledger.jsonl").exists()


def test_first_look_is_recorded(project, capsys):
    write_json("results.json", sealed_results())
    code, out = run(capsys, *CHECK)
    assert code == 0 and "first look under these gates" in out
    (entry,) = ledger_lines(project)
    assert entry["kind"] == "first" and entry["verdict"] == "pass"
    assert entry["passed"] == 6 and entry["total"] == 6
    assert entry["results_file"] == "results.json"
    assert len(entry["gates_sha256"]) == 64 and len(entry["results_sha256"]) == 64
    assert entry["time"].endswith("Z")


def test_a_failing_first_look_is_recorded_as_fail(project, capsys):
    data = sealed_results()
    data["m"]["lat"] = 500
    write_json("results.json", data)
    code, _ = run(capsys, *CHECK)
    assert code == 1
    assert ledger_lines(project)[0]["verdict"] == "fail"
    assert ledger_lines(project)[0]["passed"] == 5


def test_final_split_counts_too(project, capsys):
    data = sealed_results()
    data["split"] = "final"
    write_json("results.json", data)
    run(capsys, *CHECK)
    assert len(ledger_lines(project)) == 1


def test_same_results_again_is_fine(project, capsys):
    write_json("results.json", sealed_results())
    run(capsys, *CHECK)
    code, out = run(capsys, *CHECK)
    assert code == 0 and "the same results as an earlier look" in out
    assert [e["kind"] for e in ledger_lines(project)] == ["first", "repeat"]


def test_different_results_are_refused_without_a_reason(project, capsys):
    write_json("results.json", sealed_results())
    run(capsys, *CHECK)
    write_json("results.json", sealed_results(f1=0.81))
    code, out = run(capsys, *CHECK)
    assert code == 2
    assert "--again" in out and "REFUSED" in out
    assert len(ledger_lines(project)) == 1  # nothing was written


def test_again_allows_it_and_records_the_reason(project, capsys):
    write_json("results.json", sealed_results())
    run(capsys, *CHECK)
    write_json("results.json", sealed_results(f1=0.81))
    code, out = run(capsys, *CHECK, "--again", "label noise fixed")
    assert code == 0
    assert "look number 2" in out and "label noise fixed" in out
    second = ledger_lines(project)[1]
    assert second["kind"] == "again" and second["again"] == "label noise fixed"


def test_the_reason_is_shown_in_every_later_report(project, capsys):
    write_json("results.json", sealed_results())
    run(capsys, *CHECK)
    write_json("results.json", sealed_results(f1=0.81))
    run(capsys, *CHECK, "--again", "label noise fixed")
    for fmt in ("text", "markdown", "json"):
        code, out = run(capsys, *CHECK, "--format", fmt)  # identical to the latest look
        assert code == 0
        assert "label noise fixed" in out, fmt
    data = json.loads(out)
    assert data["ledger"]["again_reasons"][0]["reason"] == "label noise fixed"
    assert data["ledger"]["kind"] == "repeat"


def test_an_earlier_set_of_results_is_still_a_repeat(project, capsys):
    write_json("results.json", sealed_results())
    run(capsys, *CHECK)
    write_json("results.json", sealed_results(f1=0.81))
    run(capsys, *CHECK, "--again", "why")
    write_json("results.json", sealed_results())
    code, _ = run(capsys, *CHECK)
    assert code == 0


def test_a_third_different_look_needs_its_own_reason(project, capsys):
    write_json("results.json", sealed_results())
    run(capsys, *CHECK)
    write_json("results.json", sealed_results(f1=0.81))
    run(capsys, *CHECK, "--again", "first reason")
    write_json("results.json", sealed_results(f1=0.82))
    code, _ = run(capsys, *CHECK)
    assert code == 2
    code, out = run(capsys, *CHECK, "--again", "second reason")
    assert code == 0 and "look number 3" in out
    assert "first reason" in out and "second reason" in out


def test_again_on_a_first_look_is_not_recorded_as_again(project, capsys):
    write_json("results.json", sealed_results())
    code, out = run(capsys, *CHECK, "--again", "not needed")
    assert code == 0 and "first look" in out
    assert "again" not in ledger_lines(project)[0]


def test_empty_reason_is_bad_input(project, capsys):
    write_json("results.json", sealed_results())
    code, out = run(capsys, *CHECK, "--again", "   ")
    assert code == 3 and "reason" in out
    assert not (project / "gates.toml.ledger.jsonl").exists()


def test_a_refused_check_does_not_write_to_the_ledger(work, capsys):
    (work / "gates.toml").write_text(GATES, encoding="utf-8")
    write_json("results.json", sealed_results())
    write_json("baseline.json", {"m": {"f1": 0.81}})
    code, _ = run(capsys, *CHECK)  # no lock
    assert code == 2
    assert not (work / "gates.toml.ledger.jsonl").exists()


def test_unsealed_check_still_uses_the_ledger(work, capsys):
    (work / "gates.toml").write_text(GATES, encoding="utf-8")
    write_json("results.json", sealed_results())
    write_json("baseline.json", {"m": {"f1": 0.81}})
    run(capsys, *CHECK, "--unsealed")
    write_json("results.json", sealed_results(f1=0.81))
    code, _ = run(capsys, *CHECK, "--unsealed")
    assert code == 2


def test_new_gates_start_a_new_scope_but_the_old_looks_are_reported(project, capsys):
    write_json("results.json", sealed_results())
    run(capsys, *CHECK)
    (project / "gates.toml").write_text(GATES.replace("threshold = 100", "threshold = 101"), encoding="utf-8")
    run(capsys, "seal", "gates.toml", "--force")
    code, out = run(capsys, *CHECK, "--format", "json")
    assert code == 0
    ledger = json.loads(out)["ledger"]
    assert ledger["kind"] == "first"
    assert ledger["looks_under_other_gates"] == 1
    code, out = run(capsys, *CHECK)
    assert "1 look(s) under other gates" in out


def test_ledger_path_option(project, capsys):
    write_json("results.json", sealed_results())
    code, _ = run(capsys, *CHECK, "--ledger", "mine.jsonl")
    assert code == 0 and (project / "mine.jsonl").exists()
    assert not (project / "gates.toml.ledger.jsonl").exists()


@pytest.mark.parametrize("line", ["not json", "[1]", '{"gates_sha256": "a"}'])
def test_damaged_ledger_is_refused(project, capsys, line):
    (project / "gates.toml.ledger.jsonl").write_text(line + "\n", encoding="utf-8")
    write_json("results.json", sealed_results())
    code, out = run(capsys, *CHECK)
    assert code == 2 and "damaged at line 1" in out


def test_blank_lines_in_the_ledger_are_skipped(work):
    path = work / "l.jsonl"
    path.write_text('\n{"gates_sha256": "a", "results_sha256": "b"}\n\n', encoding="utf-8")
    assert len(read_ledger(path)) == 1
    assert read_ledger(work / "missing.jsonl") == []


def test_decide_counts():
    entries = [
        {"gates_sha256": "g", "results_sha256": "r1"},
        {"gates_sha256": "g", "results_sha256": "r2", "again": "why", "time": "t"},
        {"gates_sha256": "other", "results_sha256": "r9"},
        {"gates_sha256": "other", "results_sha256": "r9"},
    ]
    note = decide(entries, "g", "r1", None, "now")
    assert note.kind == "repeat" and note.distinct_looks == 2
    assert note.other_gates_looks == 1
    assert note.reasons == [{"time": "t", "reason": "why"}]
    note = decide(entries, "g", "r3", "more", "now")
    assert note.kind == "again" and note.distinct_looks == 3
    assert note.reasons[-1] == {"time": "now", "reason": "more"}
    with pytest.raises(Refusal):
        decide(entries, "g", "r3", None, "now")
    with pytest.raises(Refusal):
        decide(entries, "g", "r3", "", "now")
