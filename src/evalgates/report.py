"""Turning a verdict into text, markdown or JSON."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from evalgates import __version__
from evalgates.errors import EXIT_BAD_INPUT, EXIT_FAIL, EXIT_PASS, EXIT_REFUSED
from evalgates.evaluate import GateResult
from evalgates.ledger import LedgerNote

FORMATS = ("text", "markdown", "json")

UNSEALED_WARNING = (
    "UNSEALED RUN. The gates were not sealed before this run, so nothing shows that the "
    "pass marks were chosen before the results were known."
)


@dataclass
class Report:
    title: str
    gates_file: str
    gates_sha256: str
    results_file: str
    results_sha256: str
    sealed: bool
    sealed_at: str | None
    results_gates_hash: str  # "matches" or "absent"
    git: str | None
    ledger: LedgerNote | None
    gates: list[GateResult] = field(default_factory=list)

    @property
    def passed(self) -> int:
        return sum(1 for gate in self.gates if gate.passed)

    @property
    def total(self) -> int:
        return len(self.gates)

    @property
    def ok(self) -> bool:
        return self.passed == self.total

    @property
    def exit_code(self) -> int:
        return EXIT_PASS if self.ok else EXIT_FAIL

    @property
    def verdict(self) -> str:
        return "PASS" if self.ok else "FAIL"

    @property
    def summary(self) -> str:
        return f"{self.passed} of {self.total} gates passed"

    def notices(self) -> list[str]:
        lines = []
        if self.sealed:
            lines.append(f"seal: sealed {self.sealed_at}, the gates file matches its lock")
        else:
            lines.append("seal: NOT SEALED (--unsealed was given)")
        if self.results_gates_hash == "matches":
            lines.append("results: carry the hash of these gates, and it matches")
        else:
            lines.append("results: carry no gates hash, so the link to these gates is not checked")
        if self.git:
            lines.append(f"git: {self.git}")
        if self.ledger is not None:
            note = self.ledger
            if note.kind == "first":
                lines.append("sealed split: first look under these gates")
            elif note.kind == "repeat":
                lines.append(
                    f"sealed split: the same results as an earlier look "
                    f"({note.distinct_looks} different in the ledger)"
                )
            else:
                lines.append(
                    f"sealed split: look number {note.distinct_looks} under these gates, allowed by --again"
                )
            for item in note.reasons:
                lines.append(f"sealed split: again, {item['time']}: {item['reason']}")
            if note.other_gates_looks:
                lines.append(
                    f"sealed split: the ledger also holds {note.other_gates_looks} look(s) under other gates"
                )
        return lines

    def failures(self) -> list[GateResult]:
        return [gate for gate in self.gates if not gate.passed]

    def to_dict(self) -> dict:
        return {
            "evalgates": __version__,
            "status": "pass" if self.ok else "fail",
            "exit_code": self.exit_code,
            "summary": self.summary,
            "passed": self.passed,
            "total": self.total,
            "title": self.title,
            "gates_file": self.gates_file,
            "gates_sha256": self.gates_sha256,
            "results_file": self.results_file,
            "results_sha256": self.results_sha256,
            "sealed": self.sealed,
            "sealed_at": self.sealed_at,
            "warnings": [] if self.sealed else [UNSEALED_WARNING],
            "results_gates_hash": self.results_gates_hash,
            "git": self.git,
            "ledger": self.ledger.to_dict() if self.ledger else None,
            "gates": [gate.to_dict() for gate in self.gates],
        }


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _rows(report: Report) -> list[list[str]]:
    return [
        [gate.name, gate.judged or "-", gate.observed, gate.required, "PASS" if gate.passed else "FAIL"]
        for gate in report.gates
    ]


HEADER = ["Gate", "Judged", "Observed", "Required", "Verdict"]


def render_text(report: Report) -> str:
    out = []
    if not report.sealed:
        out += ["!" * 72, UNSEALED_WARNING, "!" * 72, ""]
    title = f" ({report.title})" if report.title else ""
    out.append(f"evalgates {__version__}{title}")
    out.append(f"gates:   {report.gates_file}  sha256 {report.gates_sha256[:16]}")
    out.append(f"results: {report.results_file}  sha256 {report.results_sha256[:16]}")
    out += report.notices()
    out.append("")
    rows = [HEADER] + _rows(report)
    widths = [max(len(row[i]) for row in rows) for i in range(len(HEADER))]
    for index, row in enumerate(rows):
        out.append("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip())
        if index == 0:
            out.append("  ".join("-" * w for w in widths))
    out.append("")
    for gate in report.failures():
        out.append(f"{gate.name}: {gate.reason}")
        if gate.note:
            out.append(f"  mark chosen because: {gate.note}")
    if report.failures():
        out.append("")
    out.append(f"{report.summary}. {report.verdict}")
    if not report.sealed:
        out.append("This verdict comes from an UNSEALED run.")
    return "\n".join(out) + "\n"


def render_markdown(report: Report) -> str:
    out = []
    if not report.sealed:
        out += [f"> **{UNSEALED_WARNING}**", ""]
    out.append(f"### evalgates: {report.summary} ({report.verdict})")
    out.append("")
    out.append("| " + " | ".join(HEADER) + " |")
    out.append("|---|---|---|---|---|")
    for row in _rows(report):
        out.append("| " + " | ".join(_cell(cell) for cell in row) + " |")
    out.append("")
    for gate in report.failures():
        why = f" Mark chosen because: {gate.note}" if gate.note else ""
        out.append(f"- **{_cell(gate.name)}**: {_cell(gate.reason)}.{why}")
    if report.failures():
        out.append("")
    out.append(f"Gates `{report.gates_file}`, sha256 `{report.gates_sha256}`.")
    out.append("")
    for line in report.notices():
        out.append(f"- {line}")
    return "\n".join(out) + "\n"


def render_json(report: Report) -> str:
    return json.dumps(report.to_dict(), indent=2, allow_nan=False) + "\n"


def render(report: Report, fmt: str) -> str:
    if fmt == "json":
        return render_json(report)
    if fmt == "markdown":
        return render_markdown(report)
    return render_text(report)


def render_stop(status: str, message: str, fmt: str) -> str:
    """A refusal (exit 2) or a bad input (exit 3), where no verdict is given."""
    code = EXIT_REFUSED if status == "refused" else EXIT_BAD_INPUT
    if fmt == "json":
        body = {"evalgates": __version__, "status": status, "exit_code": code, "message": message}
        return json.dumps(body, indent=2) + "\n"
    if fmt == "markdown":
        label = "Refused" if status == "refused" else "Bad input"
        return f"### evalgates: {label}\n\nNo verdict was given. {message}\n"
    label = "REFUSED" if status == "refused" else "ERROR"
    return f"{label}: {message}\nNo verdict was given.\n"
