"""Build the map of which tests touch which functions.

This index is what makes the tool fast: rerunning three tests per function beats
rerunning the whole suite thousands of times.
"""

import os
import subprocess
import sys
import tempfile

import coverage

from .rewrite import find_functions


def module_name_for(path, root):
    relative = os.path.relpath(path, root)
    parts = relative[: -len(".py")].split(os.sep)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def index_functions(source_dir, root):
    """Every hollowable function under `source_dir`."""
    sites = []
    for dirpath, dirnames, filenames in os.walk(source_dir):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".git", ".venv"}]
        for filename in filenames:
            if not filename.endswith(".py"):
                continue
            path = os.path.join(dirpath, filename)
            with open(path, "r", encoding="utf-8") as handle:
                source = handle.read()
            sites.extend(find_functions(source, module_name_for(path, root), path))
    return sites


def collect_coverage(root, source_dir, test_dir):
    """Run the suite once under coverage, recording a context per test function."""
    data_file = os.path.join(tempfile.mkdtemp(prefix="hollow-"), ".coverage")
    config = os.path.join(os.path.dirname(data_file), "coveragerc")
    with open(config, "w", encoding="utf-8") as handle:
        handle.write(
            "[run]\n"
            f"source = {source_dir}\n"
            "dynamic_context = test_function\n"
            f"data_file = {data_file}\n"
        )

    result = subprocess.run(
        [sys.executable, "-m", "coverage", "run", f"--rcfile={config}", "-m", "pytest", test_dir, "-q"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if not os.path.exists(data_file):
        raise RuntimeError(
            "baseline coverage run produced no data\n" + result.stdout[-2000:] + result.stderr[-2000:]
        )

    data = coverage.CoverageData(basename=data_file)
    data.read()
    return data, result


def build_module_index(root):
    """Map every dotted suffix of every module path back to its file.

    Coverage labels a context with the test's *import* name — often just
    `test_cart.test_subtotal`, with no package prefix — so the dotted string
    cannot be resolved by joining it onto the root. Indexing every suffix
    (`examples.tests.test_cart`, `tests.test_cart`, `test_cart`) resolves it
    regardless of how the suite is laid out.
    """
    index = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".git", ".venv", "node_modules"}]
        for filename in filenames:
            if not filename.endswith(".py"):
                continue
            path = os.path.join(dirpath, filename)
            parts = os.path.relpath(path, root)[: -len(".py")].split(os.sep)
            for start in range(len(parts)):
                index.setdefault(".".join(parts[start:]), path)
    return index


def context_to_nodeid(context, root, module_index):
    """Turn coverage's dotted context into a pytest node id."""
    context = context.split("|")[0]
    if not context:
        return None
    parts = context.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        path = module_index.get(".".join(parts[:cut]))
        if path:
            return "::".join([os.path.relpath(path, root)] + parts[cut:])
    return None


def covering_tests(data, site, root, module_index):
    """Which tests executed any line inside this function's body."""
    contexts_by_line = data.contexts_by_lineno(site.path)
    found = set()
    for lineno, contexts in contexts_by_line.items():
        if not site.covers_line(lineno):
            continue
        for context in contexts:
            nodeid = context_to_nodeid(context, root, module_index)
            if nodeid:
                found.add(nodeid)
    return sorted(found)
