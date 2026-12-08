"""Optional check of the order of commits: gates first, results after."""

from __future__ import annotations

import subprocess
from pathlib import Path

from evalgates.errors import Refusal


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, timeout=60, check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise Refusal(f"the git check was asked for but git could not be run: {exc}") from None


def _in_repo(directory: Path) -> bool:
    done = _git(["rev-parse", "--is-inside-work-tree"], directory)
    return done.returncode == 0 and done.stdout.strip() == "true"


def _commit_time(path: Path) -> int | None:
    """Unix time of the last commit that touched the file, or None if it has no clean commit."""
    status = _git(["status", "--porcelain", "--", path.name], path.parent)
    if status.returncode != 0 or status.stdout.strip():
        return None
    log = _git(["log", "-1", "--format=%ct", "--", path.name], path.parent)
    text = log.stdout.strip()
    return int(text) if log.returncode == 0 and text.isdigit() else None


def check_order(gates_path: str | Path, results_path: str | Path) -> str:
    """Returns a one-line description of what was found, or raises Refusal.

    The gates file must be committed with no changes. If the results file is committed too,
    the gates commit must not be later than the results commit. A results file that is not
    committed yet is newer than any commit by definition.
    """
    gates = Path(gates_path).resolve()
    results = Path(results_path).resolve()
    if not _in_repo(gates.parent):
        raise Refusal(f"the git check was asked for but '{gates_path}' is not inside a git repository")
    gates_time = _commit_time(gates)
    if gates_time is None:
        raise Refusal(
            f"the gates file '{gates_path}' has uncommitted changes or has never been committed. "
            "Commit it before the run, so the order can be seen."
        )
    results_time = _commit_time(results) if _in_repo(results.parent) else None
    if results_time is None:
        return "gates file committed and unchanged; results file not committed yet"
    if gates_time > results_time:
        raise Refusal(
            f"the gates file was committed (time {gates_time}) after the results file "
            f"(time {results_time}). The pass marks came after the numbers."
        )
    return "gates file committed and unchanged, last commit not later than the results file's"
