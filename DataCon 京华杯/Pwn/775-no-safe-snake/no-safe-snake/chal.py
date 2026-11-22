#!/usr/bin/env python3
"""no-safe-snake — the service.

Reads a length-prefixed Python submission, rejects a set of disallowed
interpreter names, then executes it with a trimmed ``__builtins__`` while
the audit hook from ``watchdog`` is installed.

The answer is a file under ``/answers`` at run time.
"""

import ast
import builtins
import sys

MAX_SRC = 64 * 1024

# Non-dunder names a submission may not use. Any ``__x__`` spelling is checked
# against ALLOWED_DUNDERS instead.
BANNED_NAMES = frozenset({
    "getattr", "setattr", "delattr", "globals", "locals", "vars", "dir",
    "eval", "exec", "compile", "input", "breakpoint", "help", "license",
    "credits", "copyright", "memoryview",
    "object", "type", "super", "classmethod", "staticmethod", "property",
    "sys", "os", "gc", "inspect", "subprocess", "socket", "shutil",
    "pathlib", "operator", "builtins", "io", "posix", "nt", "ctypes",
    "cffi", "pickle", "marshal", "importlib", "linecache",
    "format", "format_map", "attrgetter", "itemgetter",
    "f_builtins", "f_globals", "f_locals", "f_back", "tb_frame", "tb_next",
    "gi_frame", "cr_frame", "ag_frame", "gi_code", "cr_code", "ag_code",
    "co_consts", "co_names", "co_code", "func_globals",
})

# The only ``__dunder__`` names a submission may spell.
ALLOWED_DUNDERS = frozenset({
    "__eq__", "__ne__", "__lt__", "__le__", "__gt__", "__ge__",
    "__init__", "__new__", "__index__", "__int__", "__float__", "__bool__",
    "__add__", "__radd__", "__sub__", "__rsub__", "__mul__", "__rmul__",
    "__truediv__", "__rtruediv__", "__floordiv__", "__rfloordiv__",
    "__mod__", "__rmod__", "__divmod__", "__rdivmod__", "__pow__", "__rpow__",
    "__lshift__", "__rlshift__", "__rshift__", "__rrshift__",
    "__and__", "__rand__", "__xor__", "__rxor__", "__or__", "__ror__",
    "__neg__", "__pos__", "__invert__", "__abs__",
    "__str__", "__repr__", "__bytes__", "__hash__",
    "__len__", "__getitem__", "__setitem__", "__delitem__", "__contains__",
    "__iter__", "__next__", "__call__", "__enter__", "__exit__",
    "__getstate__", "__setstate__", "__class_getitem__",
    "__slots__", "__classdict__", "__main__",
})

# Builtins a submission may use.
FORBIDDEN_BUILTINS = frozenset({
    "__import__", "eval", "exec", "compile", "input", "globals", "locals",
    "vars", "dir", "getattr", "setattr", "delattr", "breakpoint", "help",
    "exit", "quit", "license", "credits", "copyright", "memoryview",
    "__loader__", "__spec__",
})

BANNER = "== no-safe-snake ==\n"


def _name_reason(name):
    if name in BANNED_NAMES:
        return "forbidden name %r" % name
    if name.startswith("__") and name.endswith("__") and name not in ALLOWED_DUNDERS:
        return "forbidden dunder %r" % name
    return None


def _names_in(node):
    if isinstance(node, ast.Name):
        yield node.id
    elif isinstance(node, ast.Attribute):
        yield node.attr
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        yield node.name
    elif isinstance(node, ast.arg):
        yield node.arg
    elif isinstance(node, ast.keyword) and node.arg is not None:
        yield node.arg


def scan(tree):
    """Return a rejection reason, or None if the source is acceptable.

    Works on the parsed AST, so comments and string contents cannot smuggle a
    spelling past it and an attribute used inside an f-string is still a real
    ``Attribute`` node.
    """
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return "imports are not allowed"
        for name in _names_in(node):
            reason = _name_reason(name)
            if reason is not None:
                return reason
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            for name in node.names:
                reason = _name_reason(name)
                if reason is not None:
                    return reason
        if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            name = getattr(node, "name", None)
            if name is not None:
                reason = _name_reason(name)
                if reason is not None:
                    return reason
        if isinstance(node, ast.MatchMapping) and node.rest is not None:
            reason = _name_reason(node.rest)
            if reason is not None:
                return reason
    return None


def safe_builtins():
    return {
        name: value
        for name, value in vars(builtins).items()
        if name not in FORBIDDEN_BUILTINS
    }


def read_submission():
    stdin = sys.stdin.buffer
    line = stdin.readline()
    if not line:
        return None
    try:
        n = int(line.strip())
    except ValueError:
        sys.stdout.write("invalid length\n")
        return None
    if n <= 0 or n > MAX_SRC:
        sys.stdout.write("invalid length\n")
        return None
    raw = stdin.read(n)
    if raw is None:
        raw = b""
    return raw.decode("utf-8", "replace")


def reject(reason):
    sys.stdout.write("rejected: %s\n" % reason)
    sys.stdout.flush()


def serve():
    sys.stdout.write(BANNER)
    sys.stdout.write("submit Python source; send: <byte-length>\\n<source bytes>\n")
    sys.stdout.flush()

    src = read_submission()
    if src is None:
        return
    if not src.isascii():
        reject("non-ASCII source is not allowed")
        return
    try:
        tree = ast.parse(src, filename="<submission>", mode="exec")
    except (SyntaxError, ValueError, MemoryError, RecursionError) as exc:
        sys.stdout.write("=== compile error ===\n%s\n" % exc)
        sys.stdout.flush()
        return
    reason = scan(tree)
    if reason is not None:
        reject(reason)
        return
    try:
        code = compile(tree, "<submission>", "exec")
    except (SyntaxError, ValueError, MemoryError, RecursionError) as exc:
        sys.stdout.write("=== compile error ===\n%s\n" % exc)
        sys.stdout.flush()
        return
    builtins_dict = safe_builtins()
    globs = {
        "__name__": "__main__",
        "__builtins__": builtins_dict,
    }
    # The hook's allow-list is derived from the toolbox the submission is
    # given: `builtins.<name>` for every permitted builtin, plus the host's
    # own `exec`.
    allowed_events = frozenset(
        ["exec"] + ["builtins." + name for name in builtins_dict]
    )

    import watchdog  # noqa: F401
    watchdog.install(allowed_events)
    try:
        exec(code, globs)
    except BaseException as exc:  # noqa: BLE001 - submissions may raise anything
        sys.stdout.write("%s: %s\n" % (type(exc).__name__, exc))
    sys.stdout.flush()


if __name__ == "__main__":
    serve()
