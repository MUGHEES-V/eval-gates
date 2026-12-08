"""The evalgates command line."""

from __future__ import annotations

import argparse
import json
import sys

from evalgates import __version__
from evalgates.errors import EXIT_BAD_INPUT, EXIT_PASS, EvalGatesError, InputError, Refusal
from evalgates.evaluate import evaluate_all
from evalgates.gates import needs_baseline, parse_gates
from evalgates.gitcheck import check_order
from evalgates.ledger import (
    append,
    decide,
    default_ledger_path,
    is_sealed_split,
    read_ledger,
)
from evalgates.report import FORMATS, Report, render, render_stop
from evalgates.seal import default_lock_path, verify_seal, write_lock
from evalgates.util import read_bytes, sha256_bytes, utc_now

RESULTS_HASH_KEY = "gates_sha256"


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # exit 3 for bad usage, because exit 2 means "refused"
        self.print_usage(sys.stderr)
        self.exit(EXIT_BAD_INPUT, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="evalgates",
        description="Pass marks for an evaluation, written down before the run and checked after it.",
    )
    parser.add_argument("--version", action="version", version=f"evalgates {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    hash_cmd = sub.add_parser("hash", help="print the SHA-256 of a gates file")
    hash_cmd.add_argument("gates")

    seal_cmd = sub.add_parser("seal", help="write the lock file for a gates file")
    seal_cmd.add_argument("gates")
    seal_cmd.add_argument("--lock", help="lock file path (default: <gates>.lock)")
    seal_cmd.add_argument("--force", action="store_true", help="replace a lock that seals different gates")

    check = sub.add_parser("check", help="check a results file against sealed gates")
    check.add_argument("gates")
    check.add_argument("results")
    check.add_argument("--baseline", help="results file of the baseline, for baseline gates")
    check.add_argument("--lock", help="lock file path (default: <gates>.lock)")
    check.add_argument("--unsealed", action="store_true", help="allow a run with no lock file; the output says so loudly")
    check.add_argument("--ledger", help="ledger path (default: <gates>.ledger.jsonl)")
    check.add_argument("--again", metavar="REASON", help="allow another look at the sealed split, and record why")
    check.add_argument("--git", action="store_true", help="also require the gates file to be committed before the results")
    check.add_argument("--require-results-hash", action="store_true", help="refuse results that carry no gates hash")
    check.add_argument("--format", choices=FORMATS, default="text")
    return parser


def _load_json_object(path: str, what: str) -> dict:
    raw = read_bytes(path, what)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise InputError(f"{what} '{path}' is not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise InputError(f"{what} '{path}' must hold a JSON object at the top level")
    return data


def _check_results_hash(results: dict, gates_sha: str, required: bool) -> str:
    claimed = results.get(RESULTS_HASH_KEY)
    if claimed is None:
        if required:
            raise Refusal(f"the results carry no '{RESULTS_HASH_KEY}' and --require-results-hash was given")
        return "absent"
    if not isinstance(claimed, str) or claimed.strip().lower() != gates_sha:
        raise Refusal(
            f"the results were produced under other gates. They carry {RESULTS_HASH_KEY} {claimed}, "
            f"the gates file hashes to {gates_sha}."
        )
    return "matches"


def build_report(args: argparse.Namespace) -> Report:
    gates_bytes = read_bytes(args.gates, "gates file")
    gates_sha = sha256_bytes(gates_bytes)
    try:
        text = gates_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError(f"gates file '{args.gates}' is not UTF-8 text") from None
    title, gates = parse_gates(text)

    results_bytes = read_bytes(args.results, "results file")
    results = _load_json_object(args.results, "results file")
    results_sha = sha256_bytes(results_bytes)

    baseline = None
    if args.baseline:
        baseline = _load_json_object(args.baseline, "baseline file")
    elif needs_baseline(gates):
        raise InputError("the gates include a baseline gate, so --baseline FILE is needed")
    if args.again is not None and not args.again.strip():
        raise InputError("--again needs a reason in words")

    lock_path = args.lock or default_lock_path(args.gates)
    ledger_path = args.ledger or default_ledger_path(args.gates)

    seal = verify_seal(gates_sha, lock_path, unsealed=args.unsealed)
    hash_status = _check_results_hash(results, gates_sha, args.require_results_hash)
    git_note = check_order(args.gates, args.results) if args.git else None

    now = utc_now()
    note = None
    if is_sealed_split(results):
        note = decide(read_ledger(ledger_path), gates_sha, results_sha, args.again, now)

    outcomes = evaluate_all(gates, results, baseline)
    report = Report(
        title=title, gates_file=args.gates, gates_sha256=gates_sha, results_file=args.results,
        results_sha256=results_sha, sealed=seal.sealed, sealed_at=seal.sealed_at,
        results_gates_hash=hash_status, git=git_note, ledger=note, gates=outcomes,
    )

    if note is not None:
        entry = {
            "time": now,
            "gates_sha256": gates_sha,
            "results_sha256": results_sha,
            "results_file": args.results,
            "verdict": report.verdict.lower(),
            "passed": report.passed,
            "total": report.total,
            "kind": note.kind,
        }
        if note.kind == "again":
            entry["again"] = args.again
        append(ledger_path, entry)
    return report


def _run_hash(args: argparse.Namespace) -> int:
    print(sha256_bytes(read_bytes(args.gates, "gates file")))
    return EXIT_PASS


def _run_seal(args: argparse.Namespace) -> int:
    gates_bytes = read_bytes(args.gates, "gates file")
    try:
        parse_gates(gates_bytes.decode("utf-8"))
    except UnicodeDecodeError:
        raise InputError(f"gates file '{args.gates}' is not UTF-8 text") from None
    lock_path = args.lock or default_lock_path(args.gates)
    lock = write_lock(gates_bytes, args.gates, lock_path, force=args.force)
    print(f"sealed {args.gates}")
    print(f"sha256 {lock['sha256']}")
    print(f"sealed_at {lock['sealed_at']}")
    print(f"lock {lock_path}")
    return EXIT_PASS


def _run_check(args: argparse.Namespace) -> int:
    try:
        report = build_report(args)
    except Refusal as exc:
        sys.stdout.write(render_stop("refused", str(exc), args.format))
        return exc.exit_code
    except InputError as exc:
        sys.stdout.write(render_stop("error", str(exc), args.format))
        return exc.exit_code
    sys.stdout.write(render(report, args.format))
    return report.exit_code


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_BAD_INPUT
    try:
        if args.command == "hash":
            return _run_hash(args)
        if args.command == "seal":
            return _run_seal(args)
        return _run_check(args)
    except EvalGatesError as exc:
        label = "refused" if isinstance(exc, Refusal) else "error"
        sys.stderr.write(f"{label}: {exc}\n")
        return exc.exit_code


def console_main() -> None:
    sys.exit(main())
