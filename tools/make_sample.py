"""Runs the example commands and writes their real output into the README.

    python tools/make_sample.py            rewrite the sample blocks in README.md
    python tools/make_sample.py --check    exit 1 if README.md differs from a fresh run

The commands run on a copy of examples/ in a temporary folder, in-process, with the clock
fixed by SOURCE_DATE_EPOCH so that the output is the same every time. Nothing in the README's
sample blocks is typed by hand. The blocks sit between marker lines of the form
<!-- sample:NAME --> and <!-- /sample:NAME -->.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import shlex
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from evalgates.cli import main  # noqa: E402

CLOCK = int(datetime(2026, 12, 8, 9, 0, 0, tzinfo=timezone.utc).timestamp())
JSON_LINES = 26  # how much of the JSON output the README shows

CHECK = ["check", "gates.toml"]
BASE = ["--baseline", "baseline.json"]

# (block name, folder name, steps). A step is ("run", argv), ("edit", file, old, new) or ("cut", n).
SEALED_FLOW = [
    ("hash", [("run", ["hash", "gates.toml"])]),
    (
        "quick",
        [
            ("run", ["seal", "gates.toml"]),
            ("run", CHECK + ["results_dev.json"] + BASE),
            ("run", CHECK + ["results_sealed.json"] + BASE),
        ],
    ),
    (
        "ledger",
        [
            ("run", CHECK + ["results_sealed_rerun.json"] + BASE),
            ("run", CHECK + ["results_sealed_rerun.json"] + BASE + ["--again", "data loader bug fixed, rerun"]),
            ("run", CHECK + ["results_sealed.json"] + BASE),
        ],
    ),
    ("markdown", [("run", CHECK + ["results_sealed.json"] + BASE + ["--format", "markdown"])]),
    ("json", [("run", CHECK + ["results_dev.json"] + BASE + ["--format", "json"]), ("cut", JSON_LINES)]),
    (
        "tamper",
        [
            ("edit", "gates.toml", "threshold = 0.85", "threshold = 0.80"),
            ("run", CHECK + ["results_sealed.json"] + BASE),
        ],
    ),
]
UNSEALED_FLOW = [
    ("unsealed", [("run", CHECK + ["results_dev.json"] + BASE + ["--unsealed"])]),
]


def run_cli(argv: list[str]) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue() + err.getvalue()


def run_flow(flow: list, folder: Path) -> dict[str, str]:
    blocks: dict[str, str] = {}
    old_cwd = os.getcwd()
    os.chdir(folder)
    try:
        for name, steps in flow:
            lines: list[str] = []
            for step in steps:
                if step[0] == "run":
                    code, text = run_cli(step[1])
                    lines.append("$ evalgates " + shlex.join(step[1]))
                    lines.extend(text.rstrip("\n").split("\n"))
                    lines.append(f"[exit code {code}]")
                    lines.append("")
                elif step[0] == "edit":
                    _, file, old, new = step
                    path = Path(file)
                    body = path.read_text(encoding="utf-8")
                    if old not in body:
                        raise SystemExit(f"make_sample: '{old}' not found in {file}")
                    path.write_text(body.replace(old, new), encoding="utf-8", newline="\n")
                    lines.append(f"# edit {file}: '{old}' becomes '{new}'")
                    lines.append("")
                elif step[0] == "cut":
                    keep = step[1]
                    start = max(i for i, line in enumerate(lines) if line.startswith("$ evalgates"))
                    shown = lines[: start + 1 + keep]
                    if len(lines) > len(shown) + 2:
                        shown.append("  ... (cut here by tools/make_sample.py; the rest is more gates)")
                        shown.append("")
                    lines = shown
            blocks[name] = "```text\n" + "\n".join(lines).rstrip("\n") + "\n```"
    finally:
        os.chdir(old_cwd)
    return blocks


def make_blocks() -> dict[str, str]:
    os.environ["SOURCE_DATE_EPOCH"] = str(CLOCK)
    blocks: dict[str, str] = {}
    for flow in (SEALED_FLOW, UNSEALED_FLOW):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "examples"
            shutil.copytree(
                ROOT / "examples", folder,
                ignore=shutil.ignore_patterns("*.lock", "*.ledger.jsonl"),
            )
            blocks.update(run_flow(flow, folder))
    return blocks


def splice(readme: str, blocks: dict[str, str]) -> str:
    for name, block in blocks.items():
        pattern = re.compile(
            rf"(<!-- sample:{re.escape(name)} -->\n).*?(\n<!-- /sample:{re.escape(name)} -->)", re.S
        )
        if not pattern.search(readme):
            raise SystemExit(f"make_sample: README.md has no marker for '{name}'")
        readme = pattern.sub(lambda m: m.group(1) + block + m.group(2), readme)
    return readme


def main_script(argv: list[str]) -> int:
    readme_path = ROOT / "README.md"
    current = readme_path.read_text(encoding="utf-8")
    fresh = splice(current, make_blocks())
    if "--check" in argv:
        if fresh != current:
            print("README.md differs from a fresh run. Run: python tools/make_sample.py")
            return 1
        print("README.md sample blocks match a fresh run")
        return 0
    readme_path.write_text(fresh, encoding="utf-8", newline="\n")
    print("README.md sample blocks written")
    return 0


if __name__ == "__main__":
    sys.exit(main_script(sys.argv[1:]))
