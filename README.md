# eval-gates

[![tests](https://github.com/MUGHEES-V/eval-gates/actions/workflows/test.yml/badge.svg)](https://github.com/MUGHEES-V/eval-gates/actions/workflows/test.yml)

I wrote this to settle one question before a model is trained: what counts as good enough. You write the pass marks into a file, seal the file, run the evaluation, and the tool prints a verdict per mark and fails the build if any mark is missed. It refuses to give a verdict if the file was edited after it was sealed.

![A short teaser in big type over quotes from a real run: the pass marks are written and sealed, the check confirms the seal, every mark gets a PASS and the build passes](media/clip.gif)

Drawn by `tools/clip.py` from a fresh run of two of the commands below (the seal, then the check on the sealed results), with the clock fixed as in the samples. The headlines are the clip's own words. Everything in monospace is quoted from that run, and the script stops if a quote is not there.

It has no dependencies and needs Python 3.11 or later. It checks numbers that you give it. It does not compute metrics.

Every file in `examples/` is made up. The classifier, the numbers and the pass marks belong to no real project.

## A 30-second example

The commands below run in `examples/`. The output is copied in by `tools/make_sample.py`, which runs the commands and writes the result into this file. The script fixes the clock, so the times in the output are 9 am UTC on 8 December 2026 and not the time of the run.

<!-- sample:quick -->
```text
$ evalgates seal gates.toml
sealed gates.toml
sha256 d89874291b9a7586405f253aa6a793bafff9f356c7c6e7f5472536868b1a8285
sealed_at 2026-12-08T09:00:00Z
lock gates.toml.lock
[exit code 0]

$ evalgates check gates.toml results_dev.json --baseline baseline.json
evalgates 0.1.0 (pretend classifier, made-up example)
gates:   gates.toml  sha256 d89874291b9a7586
results: results_dev.json  sha256 04cf7b196b6ce158
seal: sealed 2026-12-08T09:00:00Z, the gates file matches its lock
results: carry no gates hash, so the link to these gates is not checked

Gate                                   Judged  Observed              Required                     Verdict
-------------------------------------  ------  --------------------  ---------------------------  -------
accuracy, lower bound                  low     0.82                  >= 0.85                      FAIL
macro F1                               value   0.79                  >= 0.8                       FAIL
prediction bias                        value   0.012                 within 0.02 of 0             PASS
p95 latency (ms)                       value   98                    <= 120                       PASS
held out by site                       -       false                 true                         FAIL
no worse than the baseline (macro F1)  value   0.79 (baseline 0.81)  at most 0.01 below baseline  FAIL

accuracy, lower bound: 0.82 does not satisfy >= 0.85
  mark chosen because: judge the low end of the interval, so a lucky split cannot carry it
macro F1: 0.79 does not satisfy >= 0.8
  mark chosen because: the classes are uneven, so accuracy alone can hide a weak class
held out by site: evidence is false, not true
  mark chosen because: the test pictures must come from sites the model never saw
no worse than the baseline (macro F1): 0.02 below the baseline, more than 0.01
  mark chosen because: a new model may not give up more than one point against the old one

2 of 6 gates passed. FAIL
[exit code 1]

$ evalgates check gates.toml results_sealed.json --baseline baseline.json
evalgates 0.1.0 (pretend classifier, made-up example)
gates:   gates.toml  sha256 d89874291b9a7586
results: results_sealed.json  sha256 2c3f9ff18e293c40
seal: sealed 2026-12-08T09:00:00Z, the gates file matches its lock
results: carry the hash of these gates, and it matches
sealed split: first look under these gates

Gate                                   Judged  Observed              Required                     Verdict
-------------------------------------  ------  --------------------  ---------------------------  -------
accuracy, lower bound                  low     0.88                  >= 0.85                      PASS
macro F1                               value   0.84                  >= 0.8                       PASS
prediction bias                        value   -0.015                within 0.02 of 0             PASS
p95 latency (ms)                       value   104                   <= 120                       PASS
held out by site                       -       true                  true                         PASS
no worse than the baseline (macro F1)  value   0.84 (baseline 0.81)  at most 0.01 below baseline  PASS

6 of 6 gates passed. PASS
[exit code 0]
```
<!-- /sample:quick -->

The first check used a validation split. Two of six marks held, so the exit code was 1. The second check used the sealed split and all six held. Each line under the table says why a mark was missed and, if the author wrote one, why the mark was chosen.

## Use it in a project

1. Before you train, write `gates.toml`. Choose the marks while you do not know the results.
2. Seal it: `evalgates seal gates.toml`. This writes `gates.toml.lock`. Commit both files.
3. Have the evaluation script put the hash of the gates file into its results file, so the results say which gates they were produced under:

   ```python
   from pathlib import Path
   from evalgates.util import sha256_bytes

   results["gates_sha256"] = sha256_bytes(Path("gates.toml").read_bytes())
   ```

   `evalgates hash gates.toml` prints the same hash on the command line.
4. If a results file is for the final held-out data, add `"split": "sealed"` (or `"final"`). That switches on the run-once ledger, described below.
5. Run `evalgates check gates.toml results.json`. If a gate compares against an older model, add `--baseline old_results.json`.

Install it from a clone with `pip install -e .`, or from GitHub with `pip install git+https://github.com/MUGHEES-V/eval-gates`.

### In CI

A step like this fails the job when any gate fails or when the check is refused, and puts the table on the job summary page. I have not run this step on GitHub. The workflow file in this repo runs the tests and the mutation script only.

```yaml
- run: pip install git+https://github.com/MUGHEES-V/eval-gates
- shell: bash
  run: evalgates check gates.toml results.json --format markdown --git | tee -a "$GITHUB_STEP_SUMMARY"
```

The `--git` option needs the full history, so use `fetch-depth: 0` in `actions/checkout`. Because of `tee`, the step takes the exit code of `tee` unless `pipefail` is on. Naming `shell: bash` turns it on in GitHub's runner.

## The gates file

TOML. An optional `title`, then one `[[gate]]` table per gate. Unknown fields are an error, so a typo cannot silently switch a mark off. Two gates may not share a name.

| Field | Meaning |
|---|---|
| `name` | Required. Text, unique. |
| `metric` | Required. A dotted path into the results, such as `test.accuracy`. Numbers in a path index into a list. |
| `kind` | `threshold` (the default), `evidence` or `baseline`. |
| `note` | Optional. Why the mark was chosen. Printed when the gate fails. |

**Threshold gates** (`kind = "threshold"`):

| Field | Meaning |
|---|---|
| `op` | `>=`, `<=`, `>`, `<`, `==` or `within`. |
| `threshold` | The mark, for the five comparisons. |
| `target`, `tolerance` | For `within`: passes when the value is no further than `tolerance` from `target`. The edge counts as a pass. |
| `use` | Which number is judged: `value` (the default), `low` or `high`. |

**Evidence gates** (`kind = "evidence"`): pass only if the results hold `true` at the metric path. The text `"true"`, the number 1 and a missing key all fail.

**Baseline gates** (`kind = "baseline"`): the value may be worse than the baseline by at most `margin`. Add `better = "lower"` for metrics where smaller is better (the default is `"higher"`). The baseline value is read from the file given with `--baseline`, from the same path unless `baseline_metric` names another. `use` applies to both files.

### Intervals

A metric may be a plain number or an object with `value`, `low` and `high`. A gate says which number it judges with `use`. With `use = "low"` and `op = ">="`, the lower end of the interval has to clear the mark, so a lucky split cannot carry it. Asking for `low` on a plain number fails the gate and says so.

### When a number cannot be judged

A missing metric, NaN, an infinity, text, `null`, a list and a boolean each fail the gate with the reason in the table. None of them crashes the run and none of them passes. A baseline file that lacks the metric fails the baseline gate in the same way.

### Floating point

The five comparisons are exact. The `within` form and the baseline margin involve a subtraction, so they allow a slack of 1e-12. Without it, `0.80 - 0.78` would come out as 0.020000000000000018 and miss a margin of 0.02.

## The results file

JSON, with an object at the top. Besides the metrics, the tool reads two optional keys:

- `gates_sha256`: the hash of the gates file the results were produced under. If it is present and different from the gates file, the check is refused. `--require-results-hash` refuses results that do not carry it.
- `split`: if it is `"sealed"` or `"final"`, the ledger applies.

## Seal and ledger

**The seal.** `evalgates seal gates.toml` writes `gates.toml.lock`: the SHA-256 of the gates file and the UTC time. Line endings are folded to LF before hashing, so a Windows checkout gives the same hash as a Linux one. `check` refuses when the file no longer matches, and when there is no lock, unless you pass `--unsealed`. That flag prints a banner at the top and a line at the bottom of the text output, a quoted warning in markdown, and `"sealed": false` with a warning in JSON. It does not excuse a lock that exists and does not match. Sealing again with different gates is refused unless you pass `--force`.

**The git check.** `--git` also requires the gates file to be committed with no changes, and its last commit to be no later than the results file's last commit. A results file that is not committed yet counts as newer. This is the only place git is used.

**The ledger.** A results file marked as the sealed split is recorded in `gates.toml.ledger.jsonl`: time, gates hash, results hash and verdict. Looking again at identical results is fine. Looking at different results under the same gates is refused unless you give `--again "reason"`. The reason goes in the ledger and appears in every later report for those gates.

<!-- sample:ledger -->
```text
$ evalgates check gates.toml results_sealed_rerun.json --baseline baseline.json
REFUSED: the sealed split was already looked at under these gates (1 different set of results in the ledger). A look at new results needs --again "reason", and the reason is kept in the ledger.
No verdict was given.
[exit code 2]

$ evalgates check gates.toml results_sealed_rerun.json --baseline baseline.json --again 'data loader bug fixed, rerun'
evalgates 0.1.0 (pretend classifier, made-up example)
gates:   gates.toml  sha256 d89874291b9a7586
results: results_sealed_rerun.json  sha256 e5e8c6030e4397c6
seal: sealed 2026-12-08T09:00:00Z, the gates file matches its lock
results: carry the hash of these gates, and it matches
sealed split: look number 2 under these gates, allowed by --again
sealed split: again, 2026-12-08T09:00:00Z: data loader bug fixed, rerun

Gate                                   Judged  Observed              Required                     Verdict
-------------------------------------  ------  --------------------  ---------------------------  -------
accuracy, lower bound                  low     0.86                  >= 0.85                      PASS
macro F1                               value   0.79                  >= 0.8                       FAIL
prediction bias                        value   0.02                  within 0.02 of 0             PASS
p95 latency (ms)                       value   125                   <= 120                       FAIL
held out by site                       -       true                  true                         PASS
no worse than the baseline (macro F1)  value   0.79 (baseline 0.81)  at most 0.01 below baseline  FAIL

macro F1: 0.79 does not satisfy >= 0.8
  mark chosen because: the classes are uneven, so accuracy alone can hide a weak class
p95 latency (ms): 125 does not satisfy <= 120
no worse than the baseline (macro F1): 0.02 below the baseline, more than 0.01
  mark chosen because: a new model may not give up more than one point against the old one

3 of 6 gates passed. FAIL
[exit code 1]

$ evalgates check gates.toml results_sealed.json --baseline baseline.json
evalgates 0.1.0 (pretend classifier, made-up example)
gates:   gates.toml  sha256 d89874291b9a7586
results: results_sealed.json  sha256 2c3f9ff18e293c40
seal: sealed 2026-12-08T09:00:00Z, the gates file matches its lock
results: carry the hash of these gates, and it matches
sealed split: the same results as an earlier look (2 different in the ledger)
sealed split: again, 2026-12-08T09:00:00Z: data loader bug fixed, rerun

Gate                                   Judged  Observed              Required                     Verdict
-------------------------------------  ------  --------------------  ---------------------------  -------
accuracy, lower bound                  low     0.88                  >= 0.85                      PASS
macro F1                               value   0.84                  >= 0.8                       PASS
prediction bias                        value   -0.015                within 0.02 of 0             PASS
p95 latency (ms)                       value   104                   <= 120                       PASS
held out by site                       -       true                  true                         PASS
no worse than the baseline (macro F1)  value   0.84 (baseline 0.81)  at most 0.01 below baseline  PASS

6 of 6 gates passed. PASS
[exit code 0]
```
<!-- /sample:ledger -->

The first command was refused, because the sealed split had been looked at already with other results. The second was allowed by `--again`, and its reason is printed. The third repeats the first look, which is fine, and the reason is still shown.

## Output and exit codes

`--format text` is the default. `--format markdown` gives a table for a README or a pull request. `--format json` gives everything, including the sealed state, the hashes and the ledger.

| Exit code | Meaning |
|---|---|
| 0 | Every gate passed. |
| 1 | At least one gate failed. |
| 2 | Refused: the lock, the results hash, the ledger or the git order says no verdict may be given. |
| 3 | Bad input: a file is missing or not valid, a gate is malformed, or the options are wrong. |

Usage errors from the argument parser also exit with 3, so that 2 always means a refusal.

<!-- sample:markdown -->
```text
$ evalgates check gates.toml results_sealed.json --baseline baseline.json --format markdown
### evalgates: 6 of 6 gates passed (PASS)

| Gate | Judged | Observed | Required | Verdict |
|---|---|---|---|---|
| accuracy, lower bound | low | 0.88 | >= 0.85 | PASS |
| macro F1 | value | 0.84 | >= 0.8 | PASS |
| prediction bias | value | -0.015 | within 0.02 of 0 | PASS |
| p95 latency (ms) | value | 104 | <= 120 | PASS |
| held out by site | - | true | true | PASS |
| no worse than the baseline (macro F1) | value | 0.84 (baseline 0.81) | at most 0.01 below baseline | PASS |

Gates `gates.toml`, sha256 `d89874291b9a7586405f253aa6a793bafff9f356c7c6e7f5472536868b1a8285`.

- seal: sealed 2026-12-08T09:00:00Z, the gates file matches its lock
- results: carry the hash of these gates, and it matches
- sealed split: the same results as an earlier look (2 different in the ledger)
- sealed split: again, 2026-12-08T09:00:00Z: data loader bug fixed, rerun
[exit code 0]
```
<!-- /sample:markdown -->

<!-- sample:json -->
```text
$ evalgates check gates.toml results_dev.json --baseline baseline.json --format json
{
  "evalgates": "0.1.0",
  "status": "fail",
  "exit_code": 1,
  "summary": "2 of 6 gates passed",
  "passed": 2,
  "total": 6,
  "title": "pretend classifier, made-up example",
  "gates_file": "gates.toml",
  "gates_sha256": "d89874291b9a7586405f253aa6a793bafff9f356c7c6e7f5472536868b1a8285",
  "results_file": "results_dev.json",
  "results_sha256": "04cf7b196b6ce1582c210590c371d28df17510a66fa584fa02b725c3c51bb825",
  "sealed": true,
  "sealed_at": "2026-12-08T09:00:00Z",
  "warnings": [],
  "results_gates_hash": "absent",
  "git": null,
  "ledger": null,
  "gates": [
    {
      "name": "accuracy, lower bound",
      "kind": "threshold",
      "metric": "test.accuracy",
      "judged": "low",
      "observed": "0.82",
      "required": ">= 0.85",
  ... (cut here by tools/make_sample.py; the rest is more gates)
```
<!-- /sample:json -->

An edit after the seal:

<!-- sample:tamper -->
```text
# edit gates.toml: 'threshold = 0.85' becomes 'threshold = 0.80'

$ evalgates check gates.toml results_sealed.json --baseline baseline.json
REFUSED: the gates file no longer matches its lock. Sealed hash d89874291b9a7586405f253aa6a793bafff9f356c7c6e7f5472536868b1a8285, hash now b091b005faf0afbc0ea082f316259c608678fefaf3fc4b0d37244c8fec7f07b8. The pass marks were edited after they were sealed.
No verdict was given.
[exit code 2]
```
<!-- /sample:tamper -->

A run with no lock, using `--unsealed`:

<!-- sample:unsealed -->
```text
$ evalgates check gates.toml results_dev.json --baseline baseline.json --unsealed
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
UNSEALED RUN. The gates were not sealed before this run, so nothing shows that the pass marks were chosen before the results were known.
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!

evalgates 0.1.0 (pretend classifier, made-up example)
gates:   gates.toml  sha256 d89874291b9a7586
results: results_dev.json  sha256 04cf7b196b6ce158
seal: NOT SEALED (--unsealed was given)
results: carry no gates hash, so the link to these gates is not checked

Gate                                   Judged  Observed              Required                     Verdict
-------------------------------------  ------  --------------------  ---------------------------  -------
accuracy, lower bound                  low     0.82                  >= 0.85                      FAIL
macro F1                               value   0.79                  >= 0.8                       FAIL
prediction bias                        value   0.012                 within 0.02 of 0             PASS
p95 latency (ms)                       value   98                    <= 120                       PASS
held out by site                       -       false                 true                         FAIL
no worse than the baseline (macro F1)  value   0.79 (baseline 0.81)  at most 0.01 below baseline  FAIL

accuracy, lower bound: 0.82 does not satisfy >= 0.85
  mark chosen because: judge the low end of the interval, so a lucky split cannot carry it
macro F1: 0.79 does not satisfy >= 0.8
  mark chosen because: the classes are uneven, so accuracy alone can hide a weak class
held out by site: evidence is false, not true
  mark chosen because: the test pictures must come from sites the model never saw
no worse than the baseline (macro F1): 0.02 below the baseline, more than 0.01
  mark chosen because: a new model may not give up more than one point against the old one

2 of 6 gates passed. FAIL
This verdict comes from an UNSEALED run.
[exit code 1]
```
<!-- /sample:unsealed -->

The hash of the example gates file, as `evalgates hash` prints it:

<!-- sample:hash -->
```text
$ evalgates hash gates.toml
d89874291b9a7586405f253aa6a793bafff9f356c7c6e7f5472536868b1a8285
[exit code 0]
```
<!-- /sample:hash -->

## Run it yourself

```
pip install -e ".[dev]"
cd examples
evalgates seal gates.toml
evalgates check gates.toml results_dev.json --baseline baseline.json
evalgates check gates.toml results_sealed.json --baseline baseline.json
```

That writes `gates.toml.lock` and a ledger into `examples/`. Both are in `.gitignore`. Delete them to start again.

To redraw the clip at the top, run `python tools/clip.py --out media/clip.gif`. It needs Pillow and ffmpeg.

To rewrite the sample blocks in this file after a change, run `python tools/make_sample.py`. `python tools/make_sample.py --check` fails if the file differs from a fresh run, and the test suite runs that check.

## Tests

```
pytest
python tools/mutants.py
```

The tests run offline. The git tests build a small repository inside pytest's temporary folder and use git nowhere else.

A passing test suite proves little alone, so `tools/mutants.py` breaks a copy of the package in one small way at a time (a comparison flipped, a hash check skipped, NaN let through, the ledger bypassed) and runs the suite on each broken copy. `python tools/mutants.py --list` prints the breaks.

On the first run the tests caught 41 of 42 breaks. The one they missed changed how many digits a number is printed with. I added a test for it, and the tests now catch 42 of 42.

## What was run

December 2026, on Windows 11 with Python 3.12.10 (`python --version`):

- `pytest`: 186 passed. The tests cover each comparison below, on and above its mark, missing metrics, NaN, intervals, `within` at its edges, baseline gates, evidence gates, the seal, the ledger, the git check in a temporary repository, the three output formats and the exit codes.
- `python tools/mutants.py`: 42 of 42 breaks caught, after one test was added (see above).
- `python tools/make_sample.py --check`: the sample blocks in this file match a fresh run of the example commands. The test suite also runs it.
- The example commands through the installed `evalgates` command, from a copy of `examples/`.

- On GitHub Actions, on Linux: the first push ran `pytest` and `python tools/mutants.py` on Python 3.11 and on 3.13, and both jobs passed.

Not run: macOS, and the CI step shown above under "In CI".

## Limits

- **The lock can be deleted and written again.** `evalgates seal --force` does it in one step, and so does removing the file. The seal stops an accident and makes a quiet edit visible. It does not stop a person who means to cheat.
- **The order is only visible in git history.** If the lock, the gates and the results are committed in that order, a reader can see it. The tool cannot prove it. `--git` compares commit times, which the committer can set, and it accepts two commits in the same second.
- **It checks the numbers it is given.** It does not compute a metric, so it cannot tell whether a number is right, whether the test set leaked into training, or whether a split is really held out. The `split` and `gates_sha256` keys are claims made by the results file.
- **The ledger is a file.** It can be deleted, and it only knows about checks made through this tool. New gates, sealed again with `--force`, start a fresh count for that gates hash. The report does say how many looks the ledger holds under other gates, if the ledger is still there.
- **Metric paths split on dots.** A key that contains a dot cannot be addressed.
- **Equality is exact.** `==` on floats is exact. Use `within` for numbers that come out of a calculation.
- **Results are JSON only.**
- **Platforms.** Tested on Windows with Python 3.12 and on Linux in CI with 3.11 and 3.13. Not on macOS.

## Licence

The code is under the [MIT licence](LICENSE).

Made by [Muhammad Mughees Ul Haq](https://mugheesulhaq.online), a machine learning engineer in Lahore.
