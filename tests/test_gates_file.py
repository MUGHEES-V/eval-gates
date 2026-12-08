import pytest

from evalgates.errors import InputError
from evalgates.gates import parse_gates

from helpers import GATES


def gate(body: str) -> str:
    return "[[gate]]\nname = \"g\"\nmetric = \"a.b\"\n" + body


def test_the_test_gates_parse():
    title, gates = parse_gates(GATES)
    assert title == "test gates"
    assert [g.name for g in gates] == ["acc low", "f1", "bias", "latency", "site", "vs base"]
    assert gates[0].use == "low"
    assert gates[2].op == "within" and gates[2].tolerance == 0.05
    assert gates[4].kind == "evidence"
    assert gates[5].kind == "baseline" and gates[5].margin == 0.02 and gates[5].better == "higher"


def test_note_is_kept():
    _, gates = parse_gates(GATES)
    assert gates[0].note == "judge the low end"


@pytest.mark.parametrize("op", [">=", "<=", ">", "<", "=="])
def test_every_comparison_is_accepted(op):
    _, gates = parse_gates(gate(f'op = "{op}"\nthreshold = 1\n'))
    assert gates[0].op == op and gates[0].threshold == 1.0


@pytest.mark.parametrize(
    "body, fragment",
    [
        ('op = "!="\nthreshold = 1\n', "'op' must be one of"),
        ("threshold = 1\n", "'op' must be one of"),
        ('op = ">="\n', "needs 'threshold'"),
        ('op = ">="\nthreshold = "high"\n', "'threshold' must be a number"),
        ('op = ">="\nthreshold = true\n', "'threshold' must be a number"),
        ('op = ">="\nthreshold = nan\n', "finite"),
        ('op = ">="\nthreshold = inf\n', "finite"),
        ('op = ">="\nthreshold = 1\nthreshhold = 2\n', "unknown field 'threshhold'"),
        ('op = ">="\nthreshold = 1\ntolerance = 1\n', "belongs to a 'within' gate"),
        ('op = ">="\nthreshold = 1\nuse = "middle"\n', "'use' must be one of"),
        ('op = "within"\ntarget = 1\n', "needs 'tolerance'"),
        ('op = "within"\ntolerance = 1\n', "needs 'target'"),
        ('op = "within"\ntarget = 1\ntolerance = -0.1\n', "at least 0"),
        ('op = "within"\ntarget = 1\ntolerance = 1\nthreshold = 3\n', "not 'threshold'"),
        ('kind = "evidence"\nuse = "low"\n', "unknown field 'use'"),
        ('kind = "evidence"\nop = ">="\n', "unknown field 'op'"),
        ('kind = "baseline"\n', "needs 'margin'"),
        ('kind = "baseline"\nmargin = -1\n', "at least 0"),
        ('kind = "baseline"\nmargin = 1\nbetter = "sideways"\n', "'better' must be"),
        ('kind = "baseline"\nmargin = 1\nop = ">="\n', "unknown field 'op'"),
        ('kind = "mystery"\n', "'kind' must be one of"),
        ('op = ">="\nthreshold = 1\nnote = 5\n', "'note' must be text"),
    ],
)
def test_bad_gates_are_input_errors(body, fragment):
    with pytest.raises(InputError) as caught:
        parse_gates(gate(body))
    assert fragment in str(caught.value)


def test_missing_name_or_metric():
    with pytest.raises(InputError, match="'name' must be non-empty text"):
        parse_gates('[[gate]]\nmetric = "a"\nop = ">="\nthreshold = 1\n')
    with pytest.raises(InputError, match="'metric' must be non-empty text"):
        parse_gates('[[gate]]\nname = "x"\nop = ">="\nthreshold = 1\n')


def test_duplicate_names():
    text = gate('op = ">="\nthreshold = 1\n') * 2
    with pytest.raises(InputError, match="two gates are named 'g'"):
        parse_gates(text)


def test_no_gates():
    with pytest.raises(InputError, match="no \\[\\[gate\\]\\] entries"):
        parse_gates('title = "empty"\n')


def test_invalid_toml():
    with pytest.raises(InputError, match="not valid TOML"):
        parse_gates("[[gate]\nname =")


def test_unknown_top_level_key():
    with pytest.raises(InputError, match="unknown top-level key 'gates'"):
        parse_gates(gate('op = ">="\nthreshold = 1\n') + "\n[gates]\nx = 1\n")


def test_title_must_be_text():
    with pytest.raises(InputError, match="'title' must be text"):
        parse_gates('title = 3\n' + gate('op = ">="\nthreshold = 1\n'))
