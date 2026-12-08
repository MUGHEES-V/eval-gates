"""Exit codes and the two kinds of stop."""

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_REFUSED = 2
EXIT_BAD_INPUT = 3


class EvalGatesError(Exception):
    exit_code = EXIT_BAD_INPUT


class Refusal(EvalGatesError):
    """The seal, the ledger or the git order says no verdict may be given."""

    exit_code = EXIT_REFUSED


class InputError(EvalGatesError):
    """A file or an option could not be used."""

    exit_code = EXIT_BAD_INPUT
