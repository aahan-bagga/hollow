# hollow

Your coverage says 87%. `hollow` deletes a function's body, reruns the tests that
touch it, and tells you which functions nobody would have noticed were gone.

Coverage only proves a line *ran*. It does not prove anything *checked the result*.
A test can call a function and never look at what came back — and it will still
count as covered.

```python
def calculate_discount(price, percent):
    return price * (1 - percent / 100)

def test_discount():
    calculate_discount(100, 20)      # passes. checks nothing. 100% covered.
```

## What it does

For every function reached by a test, `hollow` replaces the body with a
type-appropriate dummy return, reruns **only the tests that touch that function**,
and classifies the result:

| Verdict | Meaning |
| --- | --- |
| `unprotected` | Every covering test passed with the body deleted. Nothing checks this function. |
| `protected` | An assertion caught the removal. This function is genuinely tested. |
| `inconclusive` | The removal broke something unrelated. Suppressed — that is not evidence either way. |
| `uncovered` | No test reaches it at all. That is a coverage report's job, not this one's. |

## Usage

```bash
pip install -e .

hollow src/mypackage tests/                 # find them
hollow src/mypackage tests/ --json out.json # full receipts
hollow src/mypackage tests/ --plan plan.json    # remediation tasks for a coding agent
hollow src/mypackage tests/ --verify plan.json  # confirm the new tests actually work
```

Your suite must be green before you start. `hollow` compares against a passing
baseline; it cannot say anything useful about a red suite.

## Example

The `examples/` package ships a deliberately mixed suite — some tests check the
answer, some only prove nothing crashed. All 13 tests pass.

```
$ hollow examples/shopping examples/tests
10 functions indexed
running suite once to map tests to functions...
10 of 10 functions are reached by at least one test

...?..!!!!

4 functions can be deleted without any test noticing:

  examples.shopping.pricing:tax_for
    examples/shopping/pricing.py:15-17
    replaced body with: return 0.0
    reran 2 covering test(s), all passed:
      examples/tests/test_cart.py::test_render_summary_includes_total
      examples/tests/test_pricing.py::test_tax_for_runs
  ...

1 suppressed as inconclusive
  examples.shopping.cart:build_summary — killed by KeyError in cart.py, not by an assertion

summary: 5 genuinely tested, 4 unprotected (44% of conclusive results), 1 inconclusive
```

## Every finding ships a receipt

The tool is only worth anything if you can check it by hand. Each finding records
what was substituted, which tests were rerun, and that they passed:

```json
{
  "function": "examples.shopping.pricing:tax_for",
  "file": "examples/shopping/pricing.py",
  "lines": "15-17",
  "status": "unprotected",
  "substituted_return": "0.0",
  "tests_rerun": [
    "examples/tests/test_cart.py::test_render_summary_includes_total",
    "examples/tests/test_pricing.py::test_tax_for_runs"
  ],
  "reason": "all covering tests passed with the body removed"
}
```

## Closing the loop

Historically this technique produced a list of problems and no fixes, so nobody
acted on it. `--plan` emits one task per finding for a coding agent, and `--verify`
re-hollows each function to confirm the new test actually fails when the body goes.

A test that was added but still checks nothing comes back `still unprotected`, and
the command exits non-zero:

```
  examples.shopping.pricing:tax_for: protected
  examples.shopping.pricing:qualifies_for_free_shipping: protected
  examples.shopping.pricing:shipping_cost: protected
  examples.shopping.pricing:format_price: still unprotected

verification failed: 1 function(s) still unprotected
```

## How it decides

**A genuine kill is an `AssertionError`.** Where it was raised does not matter —
pytest's bare `assert` reports the test file, `unittest`'s `assertEqual` reports
`unittest/case.py`, and both are real checks. The one exception is an
`AssertionError` raised inside the package being analyzed, which is library code
tripping over the dummy value rather than a test making a judgement.

**Anything that is not an assertion is suppressed.** If deleting a function causes
a `KeyError` three frames away, that is collateral damage, not proof the function
was checked. Those are reported as `inconclusive` and never counted as findings.
False positives are what kill a tool like this: the day you check one entry and it
is wrong, you stop believing the whole list.

## Limits, honestly

- Python and pytest only.
- Skips `__init__` and other dunder methods — hollowing a constructor leaves every
  attribute unset and the failure lands somewhere meaningless.
- Skips nested functions and bodies that are already `pass`, `...`, or a bare
  `raise`.
- A function whose return value nobody consumes (a logger, say) will be reported as
  unprotected and arguably should not be. This is the main known false-positive
  class and is not yet handled.
- Indirect protection counts. If `shipping_cost` has a real test and it calls
  `qualifies_for_free_shipping`, the latter is reported as protected even with no
  test of its own. That is intentional — the behaviour is pinned either way.
