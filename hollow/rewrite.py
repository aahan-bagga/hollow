"""Replace a single function body with a dummy return, preserving everything else.

The whole tool rests on this being correct. If hollowing a function also changes
its decorators, its signature, or whether it is a generator, then every downstream
result is measuring the wrong thing.
"""

import ast

# Functions with these names are skipped. Hollowing a constructor leaves every
# attribute unset, so the failure lands somewhere unrelated and tells us nothing.
SKIPPED_NAMES = {"__init__", "__new__", "__del__", "__repr__", "__str__"}


class FunctionSite:
    """One hollowable function, located in a source file."""

    def __init__(self, module, qualname, path, body_start, body_end, returns_annotation):
        self.module = module
        self.qualname = qualname
        self.path = path
        self.body_start = body_start
        self.body_end = body_end
        self.returns_annotation = returns_annotation

    @property
    def id(self):
        return f"{self.module}:{self.qualname}"

    def covers_line(self, lineno):
        return self.body_start <= lineno <= self.body_end


def _is_trivial(node):
    """A body that is already empty has nothing to hollow."""
    body = [n for n in node.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str))]
    if not body:
        return True
    if len(body) == 1:
        only = body[0]
        if isinstance(only, ast.Pass):
            return True
        if isinstance(only, ast.Expr) and isinstance(only.value, ast.Constant) and only.value.value is Ellipsis:
            return True
        if isinstance(only, ast.Raise):
            return True
    return False


def _contains_yield(node):
    """Generators must stay generators, or callers get None instead of an iterator."""
    for child in ast.walk(node):
        if isinstance(child, (ast.Yield, ast.YieldFrom)):
            # A yield inside a nested function belongs to that function, not this one.
            if _owning_function(node, child) is node:
                return True
    return False


def _owning_function(root, target):
    owner = root
    stack = [(root, root)]
    while stack:
        parent, node = stack.pop()
        for child in ast.iter_child_nodes(node):
            if child is target:
                owner = parent if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else node
                return owner
            next_parent = child if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else parent
            stack.append((next_parent, child))
    return owner


def dummy_value(annotation):
    """Pick a return value from the annotation, falling back to None.

    A type-appropriate value keeps the failure inside the function under test
    instead of triggering a TypeError three call frames away.
    """
    if annotation is None:
        return ast.Constant(value=None)

    name = None
    if isinstance(annotation, ast.Name):
        name = annotation.id
    elif isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        name = annotation.value
    elif isinstance(annotation, ast.Subscript) and isinstance(annotation.value, ast.Name):
        name = annotation.value.id
    elif isinstance(annotation, ast.Attribute):
        name = annotation.attr

    literals = {
        "int": ast.Constant(value=0),
        "float": ast.Constant(value=0.0),
        "complex": ast.Constant(value=0),
        "str": ast.Constant(value=""),
        "bytes": ast.Constant(value=b""),
        "bool": ast.Constant(value=False),
        "list": ast.List(elts=[], ctx=ast.Load()),
        "List": ast.List(elts=[], ctx=ast.Load()),
        "Sequence": ast.List(elts=[], ctx=ast.Load()),
        "Iterable": ast.List(elts=[], ctx=ast.Load()),
        "dict": ast.Dict(keys=[], values=[]),
        "Dict": ast.Dict(keys=[], values=[]),
        "Mapping": ast.Dict(keys=[], values=[]),
        "set": ast.Call(func=ast.Name(id="set", ctx=ast.Load()), args=[], keywords=[]),
        "Set": ast.Call(func=ast.Name(id="set", ctx=ast.Load()), args=[], keywords=[]),
        "tuple": ast.Tuple(elts=[], ctx=ast.Load()),
        "Tuple": ast.Tuple(elts=[], ctx=ast.Load()),
    }
    return literals.get(name, ast.Constant(value=None))


def describe_dummy(annotation):
    """Human-readable form of the substituted value, for the receipt."""
    return ast.unparse(dummy_value(annotation))


class _Hollower(ast.NodeTransformer):
    def __init__(self, qualname):
        self.qualname = qualname
        self.stack = []
        self.hit = False

    def _visit_function(self, node):
        self.stack.append(node.name)
        current = ".".join(self.stack)

        if current == self.qualname:
            self.hit = True
            if _contains_yield(node):
                # `return` followed by an unreachable `yield` keeps this a generator
                # function while making it yield nothing.
                new_body = [ast.Return(value=None), ast.Expr(value=ast.Yield(value=None))]
            else:
                new_body = [ast.Return(value=dummy_value(node.returns))]
            node.body = new_body
            self.stack.pop()
            return node

        self.generic_visit(node)
        self.stack.pop()
        return node

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function

    def visit_ClassDef(self, node):
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()
        return node


def hollow_source(source, qualname, path="<unknown>"):
    """Return `source` with the body of `qualname` replaced. Raises if not found."""
    tree = ast.parse(source, filename=path)
    hollower = _Hollower(qualname)
    tree = hollower.visit(tree)
    if not hollower.hit:
        raise LookupError(f"{qualname} not found in {path}")
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def find_functions(source, module, path):
    """Index every hollowable function in a module."""
    tree = ast.parse(source, filename=path)
    sites = []
    stack = []

    def walk(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                stack.append(child.name)
                walk(child)
                stack.pop()
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                stack.append(child.name)
                qualname = ".".join(stack)
                if child.name not in SKIPPED_NAMES and not _is_trivial(child):
                    body_start = min(n.lineno for n in child.body)
                    body_end = max(n.end_lineno or n.lineno for n in child.body)
                    sites.append(
                        FunctionSite(
                            module=module,
                            qualname=qualname,
                            path=path,
                            body_start=body_start,
                            body_end=body_end,
                            returns_annotation=child.returns,
                        )
                    )
                # Nested functions are skipped in v1 — they are rarely reachable
                # from a test on their own.
                stack.pop()

    walk(tree)
    return sites
