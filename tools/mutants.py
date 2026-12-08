"""Breaks a copy of the package in one small way at a time and runs the test suite on it.

    python tools/mutants.py          run every break, print which ones the tests caught
    python tools/mutants.py --list   print the breaks without running anything

Each break replaces one line of the package (a comparison flipped, a check skipped, NaN let
through) in a temporary copy of the whole project. The real files are never touched. A break
is "caught" when the test suite fails on the copy. The exit code is 0 only if every break was
caught.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (name, file under src/evalgates, the exact text to replace, the text to put there)
MUTANTS = [
    ("ge becomes gt", "evaluate.py", '">=": operator.ge,', '">=": operator.gt,'),
    ("le becomes lt", "evaluate.py", '"<=": operator.le,', '"<=": operator.lt,'),
    ("lt becomes le", "evaluate.py", '"<": operator.lt,', '"<": operator.le,'),
    ("gt becomes ge", "evaluate.py", '">": operator.gt,', '">": operator.ge,'),
    ("eq becomes ne", "evaluate.py", '"==": operator.eq,', '"==": operator.ne,'),
    ("within loses its slack for float noise", "evaluate.py",
     "<= gate.tolerance + EPS", "<= gate.tolerance"),
    ("within slack grows to 0.001", "evaluate.py", "EPS = 1e-12", "EPS = 1e-3"),
    ("baseline margin loses its slack", "evaluate.py",
     "passed = worse_by <= gate.margin + EPS", "passed = worse_by <= gate.margin"),
    ("baseline direction ignored for lower-is-better", "evaluate.py",
     'worse_by = base - value if gate.better == "higher" else value - base',
     "worse_by = base - value"),
    ("evidence passes on any truthy value", "evaluate.py",
     "passed = value is True", "passed = bool(value)"),
    ("NaN is not reported", "evaluate.py", "if math.isnan(value):", "if False:"),
    ("infinity is not reported", "evaluate.py", "if math.isinf(value):", "if False:"),
    ("booleans count as numbers", "evaluate.py", "if isinstance(raw, bool):", "if False:"),
    ("interval end not required to exist", "evaluate.py", "if use not in raw:", "if False:"),
    ("plain number accepted for a low bound", "evaluate.py", 'elif use != "value":', "elif False:"),
    ("list index one past the end", "evaluate.py",
     "int(part) < len(current)", "int(part) <= len(current)"),
    ("numbers shown with 3 digits", "evaluate.py", 'format(value, ".10g")', 'format(value, ".3g")'),
    ("boolean allowed as a threshold", "gates.py",
     "if isinstance(value, bool) or not isinstance(value, (int, float)):",
     "if not isinstance(value, (int, float)):"),
    ("unknown gate fields ignored", "gates.py", "if key not in _ALLOWED[kind]:", "if False:"),
    ("duplicate gate names allowed", "gates.py", "if gate.name in seen:", "if False:"),
    ("seal hash comparison skipped", "seal.py", 'if lock["sha256"] != gates_sha:', "if False:"),
    ("missing lock always accepted", "seal.py", "if unsealed:", "if True:"),
    ("--unsealed also excuses a changed file", "seal.py",
     'if lock["sha256"] != gates_sha:', 'if lock["sha256"] != gates_sha and not unsealed:'),
    ("re-sealing different gates allowed without --force", "seal.py",
     'existing["sha256"] != digest and not force:', 'existing["sha256"] != digest and False:'),
    ("line endings not folded before hashing", "util.py",
     'return data.replace(b"\\r\\n", b"\\n")', "return data"),
    ("results hash compared the wrong way", "cli.py",
     "claimed.strip().lower() != gates_sha:", "claimed.strip().lower() == gates_sha:"),
    ("results hash never compared", "cli.py", "or claimed.strip().lower() != gates_sha:", "or False:"),
    ("a second different look is allowed", "ledger.py", "    if not again:", "    if False:"),
    ("a repeat counts as a new look", "ledger.py", "if results_sha in seen:", "if False:"),
    ("final split is not sealed", "ledger.py",
     'SEALED_SPLITS = ("sealed", "final")', 'SEALED_SPLITS = ("sealed",)'),
    ("again reason not written to the ledger", "cli.py", 'if note.kind == "again":', "if False:"),
    ("empty --again reason accepted", "cli.py",
     "if args.again is not None and not args.again.strip():", "if False:"),
    ("git check allows gates committed later", "gitcheck.py",
     "if gates_time > results_time:", "if False:"),
    ("git check rejects the same second", "gitcheck.py",
     "if gates_time > results_time:", "if gates_time >= results_time:"),
    ("git check ignores uncommitted gates", "gitcheck.py", "if gates_time is None:", "if False:"),
    ("baseline file not required", "cli.py", "elif needs_baseline(gates):", "elif False:"),
    ("failing run exits 0", "report.py",
     "return EXIT_PASS if self.ok else EXIT_FAIL", "return EXIT_PASS"),
    ("passed count counts the failures", "report.py",
     "sum(1 for gate in self.gates if gate.passed)", "sum(1 for gate in self.gates if not gate.passed)"),
    ("unsealed banner dropped from text", "report.py",
     'out += ["!" * 72, UNSEALED_WARNING, "!" * 72, ""]', "pass"),
    ("unsealed banner dropped from markdown", "report.py",
     'out += [f"> **{UNSEALED_WARNING}**", ""]', "pass"),
    ("markdown pipes not escaped", "report.py",
     'text.replace("|", "\\\\|")', 'text.replace("|", "|")'),
    ("usage errors exit 2", "cli.py", "self.exit(EXIT_BAD_INPUT,", "self.exit(2,"),
]

IGNORE = shutil.ignore_patterns(
    ".git", "__pycache__", "*.egg-info", ".pytest_cache", ".venv", "venv", "build", "dist",
    "*.lock", "*.ledger.jsonl",
)


def pytest_run(copy: Path, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider"],
        cwd=copy, env=env, capture_output=True, text=True, timeout=600,
    )


def main(argv: list[str]) -> int:
    if "--list" in argv:
        for number, (name, file, _, _) in enumerate(MUTANTS, start=1):
            print(f"{number:2d}  {file:12s} {name}")
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "project"
        shutil.copytree(ROOT, copy, ignore=IGNORE)
        env = dict(os.environ, PYTHONPATH=str(copy / "src"), PYTHONDONTWRITEBYTECODE="1")
        env.pop("SOURCE_DATE_EPOCH", None)

        where = subprocess.run(
            [sys.executable, "-c", "import evalgates; print(evalgates.__file__)"],
            cwd=copy, env=env, capture_output=True, text=True,
        ).stdout.strip()
        if not Path(where).resolve().is_relative_to(copy.resolve()):
            print(f"the copy is not the package under test: {where}")
            return 2

        start = time.time()
        clean = pytest_run(copy, env)
        if clean.returncode != 0:
            print("the tests fail on the unbroken copy, so the result would mean nothing:")
            print(clean.stdout[-2000:])
            return 2
        print(f"unbroken copy: tests pass ({time.time() - start:.1f} s)")

        caught = 0
        missed: list[str] = []
        for number, (name, file, old, new) in enumerate(MUTANTS, start=1):
            target = copy / "src" / "evalgates" / file
            original = target.read_text(encoding="utf-8")
            if original.count(old) != 1:
                print(f"{number:2d}  STALE   {name}: the text to replace occurs {original.count(old)} times in {file}")
                missed.append(name)
                continue
            target.write_text(original.replace(old, new), encoding="utf-8", newline="\n")
            try:
                done = pytest_run(copy, env)
            finally:
                target.write_text(original, encoding="utf-8", newline="\n")
            if done.returncode == 1:
                caught += 1
                print(f"{number:2d}  caught   {name}")
            else:
                label = "SURVIVED" if done.returncode == 0 else f"ERROR {done.returncode}"
                print(f"{number:2d}  {label}  {name}")
                missed.append(name)

    total = len(MUTANTS)
    print(f"\n{caught} of {total} breaks caught by the tests")
    if missed:
        print("not caught: " + "; ".join(missed))
    return 0 if caught == total else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
