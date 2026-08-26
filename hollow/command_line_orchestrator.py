#finds the functions your test suite covers but doesnt test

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


def paint(text, color): #returns true if the program output stdout goes to your terminal window bc the above are some characters that only the terminal can interpret
    #common destinations include
    # hollow src tests > reports.txt which is a file returns false
    # hollow src tests | tail -5 which is another program a pipe returns false
    # github actions / ci which is captured into a log returns false
                                
    return text if not sys.stdout.isatty() else f"{color}{text}{RESET}"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="hollow", description=__doc__)
    parser.add_argument("source", help="package directory to analyze") #has to come first
    parser.add_argument("tests", help="test directory") #has to come second
    #positionals above and are required every flag call so becomes redundant
    parser.add_argument("--root", default=".", help="project root (default: cwd)") #all flags begining with -- are optional
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--json", dest="json_out", help="write full receipts to this path")
    parser.add_argument("--plan", help="write agent remediation tasks to this path") #write a json file
    parser.add_argument("--verify", help="recheck only the functions named in a plan file, and fail if any is still unprotected")
    args = parser.parse_args(argv)

    root = os.path.abspath(args.root)
    source_dir = os.path.abspath(args.source) #combines relatie file /directory to an absolute path by combining it with the current working directory
    test_dir = os.path.abspath(args.tests)

    sites = index_functions(source_dir, root) # finds the hollowable functions under source_dir

    wanted = None #a function is in wanted if it is mentioned in the plan file
    if args.verify:
        with open(args.verify, "r", encoding="utf-8") as handle:
            wanted = {entry["function"] for entry in json.load(handle)}
        sites = [site for site in sites if site.id in wanted]
        print(f"verifying {len(sites)} of {len(wanted)} functions named in {args.verify}")
    else:
        print(f"{len(sites)} functions indexed")


        #index_functions() in test_to_function_mapper.py       →  10 functions found in the package
        #    ↓ hollow each one classify
        #    5 protected 4 unprotected 1 inconclusive
        #        ↓ --plan writes ONLY the unprotected ones
        #    p.json                   →  4 entries 4 functions
        #        ↓ --verify reads them
        #    wanted                   →  4 function IDs
        #        ↓ filter
        #    sites                    →  4 functions to recheck

    print("running suite once to map tests to functions...")
    data, baseline = collect_coverage(root, source_dir, test_dir)
    if baseline.returncode != 0:
        print(paint("baseline suite is not green — fix that first", RED))
        print(baseline.stdout[-1500:])
        return 2

    module_index = build_module_index(root)
    jobs = []
    for site in sites:
        tests = covering_tests(data, site, root, module_index)
        jobs.append((site, tests, describe_dummy(site.returns_annotation)))

    covered = [job for job in jobs if job[1]]
    print(f"{len(covered)} of {len(sites)} functions are reached by at least one test\n")

    def progress(result):
        marks = {UNPROTECTED: paint("!", RED), PROTECTED: paint(".", GREEN),
                 INCONCLUSIVE: paint("?", YELLOW), UNCOVERED: paint("-", DIM)}
        sys.stdout.write(marks.get(result.status, "."))
        sys.stdout.flush()

    results = run_all(covered, root, source_dir, workers=args.workers, on_done=progress)
    print("\n")

    unprotected = [r for r in results if r.status == UNPROTECTED]
    protected = [r for r in results if r.status == PROTECTED]
    inconclusive = [r for r in results if r.status == INCONCLUSIVE]

    if args.verify:
        # The remediation loop only closes if the new test actually fails when the
        # body is removed A test that was added but still does not check anything
        # comes back unprotected here
        for result in results:
            mark = paint("still unprotected", RED) if result.status == UNPROTECTED else paint(result.status, GREEN)
            print(f"  {result.site.id}: {mark}")
        if unprotected:
            print(f"\n{paint('verification failed', RED)}: {len(unprotected)} function(s) still unprotected")
            return 1
        print(f"\n{paint('verified', GREEN)}: every function is now caught by a test")
        return 0

    if unprotected:
        print(paint(f"{len(unprotected)} functions can be deleted without any test noticing:", BOLD))
        for result in unprotected:
            site = result.site
            print(f"\n  {paint(site.id, RED)}")
            print(f"    {DIM}{os.path.relpath(site.path, root)}:{site.body_start}-{site.body_end}{RESET}")
            print(f"    replaced body with: return {result.dummy}")
            print(f"    reran {len(result.tests)} covering test(s), all passed:")
            for test in result.tests[:4]:
                print(f"      {test}")
            if len(result.tests) > 4:
                print(f"      ... and {len(result.tests) - 4} more")
    else:
        print(paint("no unprotected functions found", GREEN))

    if inconclusive:
        print(f"\n{paint(str(len(inconclusive)) + ' suppressed as inconclusive', YELLOW)} "
              f"{DIM}(the removal broke something unrelated, which is not proof either way){RESET}")
        for result in inconclusive[:5]:
            print(f"  {result.site.id} — {result.reason}")

    total_checked = len(unprotected) + len(protected)
    if total_checked:
        rate = 100 * len(unprotected) / total_checked
        print(f"\n{paint('summary', BOLD)}: {len(protected)} genuinely tested, "
              f"{len(unprotected)} unprotected ({rate:.0f}% of conclusive results), "
              f"{len(inconclusive)} inconclusive")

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
                "acceptance": f"hollow --verify must report {r.site.id} as protected",
            }
            for r in unprotected
        ]
        with open(args.plan, "w", encoding="utf-8") as handle:
            json.dump(tasks, handle, indent=2)
        print(f"{len(tasks)} remediation tasks written to {args.plan}")

    return 1 if unprotected else 0


if __name__ == "__main__":
    sys.exit(main())
