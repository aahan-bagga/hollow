#pytest plugin swaps in the hollowed module at import time records why tests failed
#
#Loaded with -p hollow.pytest_module_swap_plugin which runs before collection imports anything so
#the module under test is compiled from rewritten source rather than patched later

import importlib.abc
import importlib.machinery
import json
import os
import sys

from .function_indexer_and_rewriter import hollow_source


class HollowLoader(importlib.machinery.SourceFileLoader):
    def __init__(self, fullname, path, qualname):
        super().__init__(fullname, path)
        self.qualname = qualname

    def get_code(self, fullname):
        # Compile straight from rewritten source Going through the normal path
        # would hand back a cached .pyc built from the original file
        with open(self.path, "r", encoding="utf-8") as handle:
            source = handle.read()
        rewritten = hollow_source(source, self.qualname, self.path)
        return compile(rewritten, self.path, "exec", dont_inherit=True)


class HollowFinder(importlib.abc.MetaPathFinder):
    def __init__(self, module, qualname):
        self.module = module
        self.qualname = qualname

    def find_spec(self, fullname, path=None, target=None):
        if fullname != self.module:
            return None
        for finder in sys.meta_path:
            if finder is self:
                continue
            spec = finder.find_spec(fullname, path, target)
            if spec is None or not spec.origin or not spec.origin.endswith(".py"):
                continue
            spec.loader = HollowLoader(fullname, spec.origin, self.qualname)
            return spec
        return None


_failures = []


def pytest_configure(config):
    module = os.environ.get("HOLLOW_MODULE")
    qualname = os.environ.get("HOLLOW_QUALNAME")
    if not module or not qualname:
        return
    sys.dont_write_bytecode = True
    # Drop any already imported copy so our loader gets a chance
    for name in list(sys.modules):
        if name == module or name.startswith(module + "."):
            del sys.modules[name]
    sys.meta_path.insert(0, HollowFinder(module, qualname))


def pytest_runtest_makereport(item, call):
    #Record the deepest traceback frame of each failure
    #
    #This is what separates a test noticed the function was gone from something
    #unrelated blew up three frames away Only the first kind is evidence
    if call.when != "call" or call.excinfo is None:
        return
    traceback = call.excinfo.traceback
    deepest = traceback[-1]
    _failures.append(
        {
            "test": item.nodeid,
            "file": str(deepest.path),
            "line": deepest.lineno + 1,
            "type": call.excinfo.typename,
            "message": str(call.excinfo.value)[:300],
        }
    )


def pytest_sessionfinish(session, exitstatus):
    report_path = os.environ.get("HOLLOW_REPORT")
    if not report_path:
        return
    with open(report_path, "w", encoding="utf-8") as handle:
        json.dump({"exitstatus": int(exitstatus), "failures": _failures}, handle)
