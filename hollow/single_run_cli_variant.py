#cli stuff

import argparse
import json
import os
import sys

from .test_to_function_mapper import build_module_index, collect_coverage, covering_tests, index_functions
from .function_indexer_and_rewriter import describe_dummy
from .rerun_tests_and_classify import INCONCLUSIVE, PROTECTED, UNCOVERED, UNPROTECTED, run_all

BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RESET = "\033[0m"


def paint(text, color): # will only output in color if the program outputs to terminal
    return text if not sys.stdout.isatty() else f"{color}{text}{RESET}"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="hollow", description=__doc__)
    parser.add_argument("source", help="package directory to analyze")
    parser.add_argument("tests", help="test directory")
    parser.add_argument("--root", default=".", help="project root (default: cwd)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--json", dest="json_out", help="write full receipts to this path")
    parser.add_argument("--plan", help="write agent remediation tasks to this path")
    parser.add_argument(
        "--fail-on-uncovered",

        action="store_true",
        help="make exit code 1 when a function has no test at all, or its uncovered",
    )
    args = parser.parse_args(argv)

    root = os.path.abspath(args.root)
    source_dir = os.path.abspath(args.source)
    test_dir = os.path.abspath(args.tests)

    sites = index_functions(source_dir, root)
    print(f"{len(sites)} functions indexed")

    print("running suite once to map tests to functions...")
    data, baseline = collect_coverage(root, source_dir, test_dir)
    if baseline.returncode != 0:
        print(paint("baseline suite is not green — fix that first", RED)) #have to be passing the baseline tests
        print(baseline.stdout[-1500:])
        return 2

    module_index = build_module_index(root)
    jobs = []
    for site in sites:
        tests = covering_tests(data, site, root, module_index)
        jobs.append((site, tests, describe_dummy(site.returns_annotation)))

    reached = sum(1 for job in jobs if job[1])
    print(f"{reached} of {len(sites)} functions are reached by at least one test\n")

    def progress(result):
        marks = {UNPROTECTED: paint("!", RED), PROTECTED: paint(".", GREEN),
                 INCONCLUSIVE: paint("?", YELLOW), UNCOVERED: paint("-", DIM)}
        sys.stdout.write(marks.get(result.status, "."))
        sys.stdout.flush()

    # Every function goes in including ones no test reaches run_one already
    # short circuits those to UNCOVERED without spawning pytest so it costs
    # nothing and it means a function with no test gets reported instead of
    # being dropped before the run ever starts
    results = run_all(jobs, root, source_dir, workers=args.workers, on_done=progress)
    print("\n")

    unprotected = [r for r in results if r.status == UNPROTECTED]
    protected = [r for r in results if r.status == PROTECTED]
    inconclusive = [r for r in results if r.status == INCONCLUSIVE]
    uncovered = [r for r in results if r.status == UNCOVERED]

    if unprotected:
        print(paint(f"{len(unprotected)} functions can be deleted without any test noticing:", BOLD))
        for result in unprotected:
            site = result.site
            location = f"{os.path.relpath(site.path, root)}:{site.body_start}-{site.body_end}"
            print(f"\n  {paint(site.id, RED)}")
            print(f"    {paint(location, DIM)}")
            print(f"    replaced body with: return {result.dummy}")
            print(f"    reran {len(result.tests)} covering test(s), all passed:")
            for test in result.tests[:4]:
                print(f"      {test}")
            if len(result.tests) > 4:
                print(f"      ... and {len(result.tests) - 4} more")
    else:
        print(paint("no unprotected functions found", GREEN))

    if inconclusive:
        note = "(the removal broke something unrelated, which is not proof either way)"
        print(f"\n{paint(str(len(inconclusive)) + ' suppressed as inconclusive', YELLOW)} {paint(note, DIM)}")
        for result in inconclusive[:5]:
            print(f"  {result.site.id} — {result.reason}")

    if uncovered:
        # Reported never silently dropped A function no test reaches is not
        # evidence of anything and pretending it passed is exactly how the old
        # verify path reported success on an empty check
        note = "(coverage gap, not a hollow finding)"
        print(f"\n{paint(str(len(uncovered)) + ' functions have no test at all', YELLOW)} {paint(note, DIM)}")
        for result in uncovered[:5]:
            print(f"  {result.site.id}")
        if len(uncovered) > 5:
            print(f"  ... and {len(uncovered) - 5} more")

    total_checked = len(unprotected) + len(protected)
    if total_checked:
        rate = 100 * len(unprotected) / total_checked
        print(f"\n{paint('summary', BOLD)}: {len(protected)} genuinely tested, "
              f"{len(unprotected)} unprotected ({rate:.0f}% of conclusive results), "
              f"{len(inconclusive)} inconclusive, {len(uncovered)} untested")
    else:
        print(f"\n{paint('summary', BOLD)}: nothing conclusive — "
              f"{len(inconclusive)} inconclusive, {len(uncovered)} untested")

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump([r.receipt() for r in results], handle, indent=2)
        print(f"receipts written to {args.json_out}")

    if args.plan:
        tasks = [
            {
                "task": f"Write a test that fails when {r.site.qualname} returns {r.dummy} instead of its real value.",
                "function": r.site.id,
                "file": os.path.relpath(r.site.path, root),
                "existing_tests": r.tests,
                "acceptance": f"re-running hollow must not report {r.site.id} as unprotected",
            }
            for r in unprotected
        ]
        with open(args.plan, "w", encoding="utf-8") as handle:
            json.dump(tasks, handle, indent=2)
        print(f"{len(tasks)} remediation tasks written to {args.plan}")

    if unprotected:
        return 1
    if uncovered and args.fail_on_uncovered:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
