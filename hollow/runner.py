"""Hollow each function, rerun only its covering tests, classify what happened."""

import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

UNPROTECTED = "unprotected"
PROTECTED = "protected"
INCONCLUSIVE = "inconclusive"
UNCOVERED = "uncovered"


class Result:
    def __init__(self, site, status, tests, reason="", dummy="", evidence=None):
        self.site = site
        self.status = status
        self.tests = tests
        self.reason = reason
        self.dummy = dummy
        self.evidence = evidence or []

    def receipt(self):
        """Everything needed to check this finding by hand."""
        return {
            "function": self.site.id,
            "file": os.path.relpath(self.site.path),
            "lines": f"{self.site.body_start}-{self.site.body_end}",
            "status": self.status,
            "substituted_return": self.dummy,
            "tests_rerun": self.tests,
            "reason": self.reason,
            "evidence": self.evidence,
        }


def _inside(path, directory):
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.abspath(directory)]) == os.path.abspath(directory)
    except ValueError:
        return False


def _is_genuine_kill(failure, source_dir):
    """Did something actually *check* the result, or did the removal just break things?

    An AssertionError means a check ran and disagreed — that is evidence. Where it
    was raised does not matter: pytest's bare `assert` reports the test file, while
    unittest's assertEqual reports unittest/case.py, and both are real checks.

    The one exception is an AssertionError raised inside the package under analysis,
    which is a defensive assert in library code tripping over the dummy value, not a
    test making a judgement.
    """
    return failure["type"] == "AssertionError" and not _inside(failure["file"], source_dir)


def run_one(site, tests, root, dummy, source_dir):
    if not tests:
        return Result(site, UNCOVERED, [], "no test executes this function", dummy)

    report_path = os.path.join(tempfile.mkdtemp(prefix="hollow-run-"), "report.json")
    env = dict(os.environ)
    env["HOLLOW_MODULE"] = site.module
    env["HOLLOW_QUALNAME"] = site.qualname
    env["HOLLOW_REPORT"] = report_path
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = os.pathsep.join(
        [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), root, env.get("PYTHONPATH", "")]
    )

    proc = subprocess.run(
        # No -x: every covering test must run. Stopping at the first failure would
        # make the verdict depend on test ordering, since a later test might be the
        # one holding a real assertion.
        [sys.executable, "-m", "pytest", "-p", "hollow.plugin", "-q", "--no-header", *tests],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )

    failures = []
    if os.path.exists(report_path):
        with open(report_path, "r", encoding="utf-8") as handle:
            failures = json.load(handle).get("failures", [])

    if proc.returncode == 0:
        # Every test that touches this function passed with the body deleted.
        return Result(site, UNPROTECTED, tests, "all covering tests passed with the body removed", dummy)

    if not failures:
        # Non-zero exit with no recorded test failure means collection or import
        # broke. Not evidence about the function either way.
        return Result(
            site, INCONCLUSIVE, tests, "test run errored before reporting a failure", dummy,
            [proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "no output"],
        )

    for failure in failures:
        if _is_genuine_kill(failure, source_dir):
            return Result(
                site, PROTECTED, tests,
                f"assertion in {os.path.basename(failure['file'])}:{failure['line']} caught the removal", dummy,
                [f"{failure['test']} -> {failure['type']}"],
            )

    # Something broke, but nothing asserted. The failure landed somewhere
    # unrelated, so it is not proof the function was checked.
    first = failures[0]
    return Result(
        site, INCONCLUSIVE, tests,
        f"killed by {first['type']} in {os.path.basename(first['file'])}, not by an assertion", dummy,
        [f"{f['test']} -> {f['type']}: {f['message'][:120]}" for f in failures[:3]],
    )


def run_all(jobs, root, source_dir, workers=4, on_done=None):
    results = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run_one, site, tests, root, dummy, source_dir) for site, tests, dummy in jobs]
        for future in futures:
            result = future.result()
            results.append(result)
            if on_done:
                on_done(result)
    return results
