import pytest

from evalgates.evaluate import evaluate_gate
from evalgates.gates import Gate, parse_gates


def compare(op, threshold, **kw):
    return Gate(name="g", kind="threshold", metric="x", op=op, threshold=threshold, **kw)


def within(target, tolerance, **kw):
    return Gate(name="g", kind="threshold", metric="x", op="within", target=target, tolerance=tolerance, **kw)


def baseline_gate(margin, better="higher", **kw):
    return Gate(name="g", kind="baseline", metric="x", margin=margin, better=better, **kw)


def evidence():
    return Gate(name="g", kind="evidence", metric="x")


def judge(gate, value, baseline=None):
    return evaluate_gate(gate, {"x": value}, None if baseline is None else {"x": baseline})


# --- the five comparisons, below, on and above the mark ---------------------------------

@pytest.mark.parametrize(
    "op, below, on, above",
    [
        (">=", False, True, True),
        (">", False, False, True),
        ("<=", True, True, False),
        ("<", True, False, False),
        ("==", False, True, False),
    ],
)
def test_comparisons_on_the_mark(op, below, on, above):
    gate = compare(op, 0.5)
    assert judge(gate, 0.25).passed is below
    assert judge(gate, 0.5).passed is on
    assert judge(gate, 0.75).passed is above


def test_integers_and_floats_compare_alike():
    assert judge(compare(">=", 100), 100).passed
    assert judge(compare("==", 1), 1.0).passed


def test_a_hair_below_the_mark_fails():
    # no tolerance is added to plain comparisons
    assert not judge(compare(">=", 0.8), 0.7999999999999).passed
    assert judge(compare(">=", 0.8), 0.8).passed


def test_failure_reason_names_the_mark():
    result = judge(compare(">=", 0.8), 0.75)
    assert result.reason == "0.75 does not satisfy >= 0.8"
    assert result.required == ">= 0.8" and result.observed == "0.75"


# --- missing, NaN, wrong type: a fail with a reason, never a crash ----------------------

def test_missing_metric_fails_with_reason():
    result = evaluate_gate(compare(">=", 0.5), {"y": 1})
    assert not result.passed
    assert result.reason == "missing: nothing at 'x'"
    assert result.observed == "n/a"


def test_missing_nested_metric_names_the_break():
    gate = Gate(name="g", kind="threshold", metric="a.b.c", op=">=", threshold=1.0)
    result = evaluate_gate(gate, {"a": {"b": {}}})
    assert not result.passed and result.reason == "missing: nothing at 'a.b.c'"
    result = evaluate_gate(gate, {"a": 5})
    assert not result.passed and result.reason == "missing: nothing at 'a.b'"


def test_dotted_path_reaches_into_a_list():
    gate = Gate(name="g", kind="threshold", metric="runs.1.score", op=">=", threshold=0.5)
    assert evaluate_gate(gate, {"runs": [{"score": 0.1}, {"score": 0.9}]}).passed
    assert not evaluate_gate(gate, {"runs": [{"score": 0.1}]}).passed
    assert not evaluate_gate(gate, {"runs": [{"score": 0.1}, {"score": 0.9}][:1]}).passed


@pytest.mark.parametrize("op", [">=", "<=", ">", "<", "=="])
def test_nan_never_passes(op):
    result = judge(compare(op, 0.5), float("nan"))
    assert not result.passed and result.reason == "is NaN"


def test_nan_fails_within_and_baseline_too():
    assert judge(within(0.0, 1.0), float("nan")).reason == "is NaN"
    assert judge(baseline_gate(1.0), float("nan"), baseline=0.5).reason == "is NaN"
    assert judge(baseline_gate(1.0), 0.5, baseline=float("nan")).reason == "baseline file: is NaN"


@pytest.mark.parametrize("value", [float("inf"), float("-inf")])
def test_infinity_fails(value):
    result = judge(compare(">=", 0.5), value)
    assert not result.passed and result.reason == "is infinite"
    assert not judge(compare("<=", 0.5), value).passed


@pytest.mark.parametrize(
    "value, words",
    [
        ("0.9", "is text, not a number"),
        (None, "is null, not a number"),
        ([0.9], "is a list, not a number"),
        (True, "is true, not a number"),
        (False, "is false, not a number"),
    ],
)
def test_non_numbers_fail(value, words):
    result = judge(compare(">=", 0.5), value)
    assert not result.passed and result.reason == words


def test_enormous_integer_fails_instead_of_crashing():
    result = judge(compare(">=", 0.5), 10**400)
    assert not result.passed and "too large" in result.reason


def test_true_is_not_the_number_one():
    assert not judge(compare("==", 1), True).passed


# --- intervals: which number is judged ---------------------------------------------------

INTERVAL = {"value": 0.9, "low": 0.7, "high": 0.95}


def test_interval_judges_the_value_by_default():
    assert judge(compare(">=", 0.8), INTERVAL).passed
    assert judge(compare(">=", 0.8), INTERVAL).judged == "value"


def test_interval_low_bound_can_fail_where_the_value_passes():
    result = judge(compare(">=", 0.8, use="low"), INTERVAL)
    assert not result.passed and result.judged == "low"
    assert result.observed == "0.7"


def test_interval_high_bound_for_an_upper_limit():
    assert judge(compare("<=", 0.96, use="high"), INTERVAL).passed
    assert not judge(compare("<=", 0.94, use="high"), INTERVAL).passed


def test_interval_low_exactly_on_the_mark():
    assert judge(compare(">=", 0.7, use="low"), INTERVAL).passed
    assert not judge(compare(">", 0.7, use="low"), INTERVAL).passed


def test_interval_with_a_missing_end_fails():
    result = judge(compare(">=", 0.8, use="low"), {"value": 0.9})
    assert not result.passed and result.reason == "interval has no 'low'"


def test_interval_with_nan_end_fails():
    result = judge(compare(">=", 0.8, use="low"), {"value": 0.9, "low": float("nan")})
    assert not result.passed and result.reason == "is NaN"


def test_plain_number_has_no_low_bound():
    result = judge(compare(">=", 0.5, use="low"), 0.9)
    assert not result.passed
    assert result.reason == "is a plain number, so there is no 'low' to judge"


def test_interval_works_with_within_and_baseline():
    assert judge(within(0.0, 0.1, use="high"), {"value": 0, "high": 0.1}).passed
    assert not judge(within(0.0, 0.1, use="high"), {"value": 0, "high": 0.2}).passed
    gate = baseline_gate(0.05, use="low")
    assert judge(gate, {"value": 1, "low": 0.8}, baseline={"value": 1, "low": 0.84}).passed
    assert not judge(gate, {"value": 1, "low": 0.8}, baseline={"value": 1, "low": 0.9}).passed


# --- within a tolerance of a target -----------------------------------------------------

def test_within_edges_exactly_on_the_mark():
    gate = within(0.5, 0.25)
    assert judge(gate, 0.75).passed
    assert judge(gate, 0.25).passed
    assert not judge(gate, 0.7501).passed
    assert not judge(gate, 0.2499).passed


def test_within_target_itself_and_zero_tolerance():
    assert judge(within(0.3, 0.0), 0.3).passed
    assert not judge(within(0.3, 0.0), 0.3000001).passed


def test_within_ignores_floating_point_noise():
    # 0.7 - 0.8 is -0.10000000000000009 in floating point, and that must still pass
    assert judge(within(0.8, 0.1), 0.7).passed
    assert judge(within(0.8, 0.1), 0.9).passed
    assert not judge(within(0.8, 0.1), 0.69).passed


def test_within_failure_reason():
    result = judge(within(0.0, 0.02), 0.05)
    assert result.reason == "0.05 is 0.05 from 0"
    assert result.required == "within 0.02 of 0"


# --- evidence ---------------------------------------------------------------------------

def test_evidence_passes_only_on_true():
    assert judge(evidence(), True).passed
    for value in (False, "true", 1, None, "yes", [], {}):
        result = judge(evidence(), value)
        assert not result.passed, value
        assert "not true" in result.reason


def test_missing_evidence_fails():
    result = evaluate_gate(evidence(), {"other": True})
    assert not result.passed and result.reason == "missing: nothing at 'x'"
    assert result.judged == ""


# --- baseline ---------------------------------------------------------------------------

def test_baseline_higher_is_better():
    gate = baseline_gate(0.02)
    assert judge(gate, 0.85, baseline=0.8).passed          # better than baseline
    assert judge(gate, 0.8, baseline=0.8).passed           # equal
    assert judge(gate, 0.79, baseline=0.8).passed          # worse, inside the margin
    assert not judge(gate, 0.77, baseline=0.8).passed      # worse by more than the margin


def test_baseline_margin_edge_with_floating_point_noise():
    # 0.80 - 0.78 is 0.020000000000000018, which is still "no more than 0.02"
    gate = baseline_gate(0.02)
    assert judge(gate, 0.78, baseline=0.80).passed
    assert not judge(gate, 0.7799, baseline=0.80).passed


def test_baseline_zero_margin_means_not_worse_at_all():
    gate = baseline_gate(0.0)
    assert judge(gate, 0.8, baseline=0.8).passed
    assert not judge(gate, 0.7999, baseline=0.8).passed


def test_baseline_lower_is_better():
    gate = baseline_gate(5.0, better="lower")
    assert judge(gate, 90, baseline=100).passed
    assert judge(gate, 105, baseline=100).passed
    assert not judge(gate, 106, baseline=100).passed
    result = judge(gate, 106, baseline=100)
    assert "above" in result.required and "above the baseline" in result.reason


def test_baseline_reason_and_observed_text():
    result = judge(baseline_gate(0.01), 0.79, baseline=0.81)
    assert result.observed == "0.79 (baseline 0.81)"
    assert result.reason == "0.02 below the baseline, more than 0.01"
    assert result.required == "at most 0.01 below baseline"


def test_baseline_metric_may_have_another_name():
    gate = baseline_gate(0.1, baseline_metric="old.score")
    result = evaluate_gate(gate, {"x": 0.8}, {"old": {"score": 0.85}})
    assert result.passed


def test_baseline_missing_in_the_baseline_file():
    result = evaluate_gate(baseline_gate(0.1), {"x": 0.8}, {"y": 1})
    assert not result.passed
    assert result.reason == "baseline file: missing: nothing at 'x'"


def test_baseline_missing_in_the_results():
    result = evaluate_gate(baseline_gate(0.1), {"y": 0.8}, {"x": 1})
    assert not result.passed and result.reason == "missing: nothing at 'x'"


def test_baseline_non_number_in_the_baseline_file():
    result = judge(baseline_gate(0.1), 0.8, baseline="n/a")
    assert not result.passed and result.reason == "baseline file: is text, not a number"


def test_parsed_gates_evaluate_end_to_end():
    _, gates = parse_gates('[[gate]]\nname = "g"\nmetric = "x"\nop = "<"\nthreshold = 3\n')
    assert evaluate_gate(gates[0], {"x": 2}).passed
    assert not evaluate_gate(gates[0], {"x": 3}).passed


def test_result_carries_the_note():
    gate = compare(">=", 1.0, note="because")
    assert judge(gate, 0).note == "because"
    assert evaluate_gate(gate, {}).note == "because"


def test_numbers_are_shown_with_enough_digits_to_see_a_near_miss():
    result = judge(compare(">=", 0.8), 0.7999999)
    assert not result.passed
    assert result.observed == "0.7999999"
    assert result.reason == "0.7999999 does not satisfy >= 0.8"
    assert judge(compare(">=", 0.5), 0.123456789).observed == "0.123456789"
