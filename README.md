## Hollow

What?
This is Hollow, a tool that allows you to test which functions of your program are actively being tested by your test suite. Which of them are operating without oversight?

Why?
Coverage only proves a line actually ran. It does not prove anything chekced the result. A test can call a function and never look at what came back  - and it will still count as covered.

How does it work?
For every function reached by a test, Hollow replaces the body with a type-appropriate dummy return, reruns only the tests that touch that function and then classifies the result. Classification:

'unprotected' --> Every covering test passed with the body deleted. Nothing checks this function.

'protected' --> An assertion caught the revmoal. This function is geuninely tested.

'inconclusive' --> The removal broke something unrelated with further implications.  

'uncovered' --> No test reaches it at all.


e.g:

```python
def calculate_discount(price, percent):
    return price * (1 - percent / 100)

def test_discount():
    calculate_discount(100, 20)      # passes. checks nothing. this is the problem
```
Faulty behavior ^^

## Usage

```bash
pip install -e .

hollow src/mypackage tests/                 # find them
hollow src/mypackage tests/ --json out.json # full receipts
hollow src/mypackage tests/ --plan plan.json    # remediation tasks for a coding agent
hollow src/mypackage tests/ --verify plan.json  # confirm the new tests actually work
```

## Make sure that:

Your suite must be green before you start. `hollow` compares against a passing
baseline; it cannot say anything useful about a red suite.

## Example:

The `examples/` package is a mixed test suite. Some tests check the answer, some only prove nothing crashed. All 13 tests pass.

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