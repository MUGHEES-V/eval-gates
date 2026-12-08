"""The optional git check. The only use of git is inside pytest's temporary folders."""

import os
import shutil
import subprocess

import pytest

from evalgates.errors import Refusal
from evalgates.gitcheck import check_order

from helpers import BASELINE, GATES, good_results, run, write_json

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def git(cwd, *args, when=None):
    env = dict(os.environ)
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when} +0000"
    cmd = ["git", "-c", "user.name=tester", "-c", "user.email=tester", "-c", "commit.gpgsign=false", *args]
    subprocess.run(cmd, cwd=cwd, env=env, check=True, capture_output=True)


def commit(repo, name, when):
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", f"add {name}", when=when)


@pytest.fixture
def repo(work):
    git(work, "init", "-q")
    (work / "gates.toml").write_text(GATES, encoding="utf-8")
    write_json("results.json", good_results())
    return work


def test_gates_first_then_results_is_accepted(repo):
    commit(repo, "gates.toml", 1_700_000_000)
    commit(repo, "results.json", 1_700_000_100)
    note = check_order("gates.toml", "results.json")
    assert "not later than the results file's" in note


def test_same_second_is_accepted(repo):
    commit(repo, "gates.toml", 1_700_000_000)
    commit(repo, "results.json", 1_700_000_000)
    check_order("gates.toml", "results.json")


def test_gates_committed_after_results_is_refused(repo):
    commit(repo, "results.json", 1_700_000_000)
    commit(repo, "gates.toml", 1_700_000_100)
    with pytest.raises(Refusal, match="after the results file"):
        check_order("gates.toml", "results.json")


def test_a_later_edit_of_the_gates_is_seen_through_its_last_commit(repo):
    commit(repo, "gates.toml", 1_700_000_000)
    commit(repo, "results.json", 1_700_000_100)
    (repo / "gates.toml").write_text(GATES.replace("0.7", "0.6"), encoding="utf-8")
    commit(repo, "gates.toml", 1_700_000_200)
    with pytest.raises(Refusal, match="after the results file"):
        check_order("gates.toml", "results.json")


def test_uncommitted_edit_of_the_gates_is_refused(repo):
    commit(repo, "gates.toml", 1_700_000_000)
    (repo / "gates.toml").write_text(GATES + "\n# touched\n", encoding="utf-8")
    with pytest.raises(Refusal, match="uncommitted changes"):
        check_order("gates.toml", "results.json")


def test_gates_never_committed_is_refused(repo):
    with pytest.raises(Refusal, match="never been committed"):
        check_order("gates.toml", "results.json")


def test_results_not_committed_yet_is_newer_by_definition(repo):
    commit(repo, "gates.toml", 1_700_000_000)
    note = check_order("gates.toml", "results.json")
    assert "results file not committed yet" in note


def test_results_edited_after_commit_count_as_not_committed(repo):
    commit(repo, "results.json", 1_700_000_000)
    commit(repo, "gates.toml", 1_700_000_100)
    write_json("results.json", good_results(extra=1))
    assert "not committed yet" in check_order("gates.toml", "results.json")


def test_outside_a_repository_is_refused(work):
    (work / "gates.toml").write_text(GATES, encoding="utf-8")
    write_json("results.json", good_results())
    # tmp folders are not inside a repository, so this is a plain folder
    with pytest.raises(Refusal, match="not inside a git repository"):
        check_order("gates.toml", "results.json")


def test_results_outside_the_repository(repo, tmp_path_factory):
    commit(repo, "gates.toml", 1_700_000_000)
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    write_json(elsewhere / "results.json", good_results())
    assert "not committed yet" in check_order("gates.toml", str(elsewhere / "results.json"))


def test_through_the_command_line(repo, capsys):
    write_json("baseline.json", BASELINE)
    run(capsys, "seal", "gates.toml")
    args = ("check", "gates.toml", "results.json", "--baseline", "baseline.json", "--git")
    code, out = run(capsys, *args)
    assert code == 2 and "never been committed" in out
    commit(repo, "results.json", 1_700_000_000)
    commit(repo, "gates.toml", 1_700_000_100)
    code, out = run(capsys, *args)
    assert code == 2 and "after the results file" in out
    code, out = run(capsys, "check", "gates.toml", "results.json", "--baseline", "baseline.json")
    assert code == 0  # without --git the order is not looked at


def test_git_check_passes_through_the_command_line(repo, capsys):
    write_json("baseline.json", BASELINE)
    run(capsys, "seal", "gates.toml")
    commit(repo, "gates.toml", 1_700_000_000)
    commit(repo, "results.json", 1_700_000_100)
    code, out = run(capsys, "check", "gates.toml", "results.json", "--baseline", "baseline.json", "--git", "--format", "json")
    assert code == 0
    import json
    assert "not later than" in json.loads(out)["git"]
