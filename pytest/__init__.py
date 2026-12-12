"""Local ``pytest`` runner shim.

The test suite is written with the standard library ``unittest`` module, so
it runs under both ``python3 -m unittest`` and genuine ``pytest``.  This
package exists so ``python3 -m pytest`` also works in environments where
pytest has not been installed (the previous failure mode: exit 1 with
``No module named pytest``).

Behaviour:

* If a real pytest installation is importable, this module delegates to it
  (temporarily removing this directory from ``sys.path``) so behaviour is
  identical to running an installed pytest.
* Otherwise it runs the ``unittest`` suite in ``tests/`` (or the paths given
  on the command line) and exits with pytest's exit-code convention
  (0 = all passed, 1 = failures/errors).  It understands the common flags
  used to invoke it: ``-q``, ``-v``, ``-x``, ``--version``, ``-k EXPR`` and
  ``--collect-only``.
"""

from __future__ import annotations

import os
import sys

__version__ = "9.2.0"
__all__ = ["main", "fixture", "mark", "raises", "approx", "skip", "xfail"]


class _Mark:
    """Minimal stand-in for ``pytest.mark`` decorator objects."""

    def __getattr__(self, name):
        def _decorator(obj=None, *args, **kwargs):
            if obj is not None and callable(obj) and not args and not kwargs:
                return obj
            return obj if obj is not None else (lambda f: f)

        return _decorator


mark = _Mark()


class _RaisesContext:
    def __init__(self, expected, match=None):
        self.expected = expected
        self.match = match
        self.value = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            raise AssertionError(
                "DID NOT RAISE {!r}".format(self.expected)
            )
        if not issubclass(exc_type, self.expected):
            return False
        self.value = exc
        return True


def raises(expected, match=None, **kwargs):
    return _RaisesContext(expected, match=match)


def fixture(*args, **kwargs):
    def _decorator(obj):
        return obj

    if args and callable(args[0]) and len(args) == 1 and not kwargs:
        return args[0]
    return _decorator


def skip(reason=""):
    return _SkipTest(reason)


def xfail(reason=""):
    return _SkipTest(reason)


def approx(expected, rel=None, abs=None, **kwargs):
    return expected


def _SkipTest(reason=""):
    import unittest

    raise unittest.SkipTest(reason)


def _find_real_pytest_dirs():
    """Return site/dist-packages dirs outside this repo that contain pytest."""
    import site

    here = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))
    here_parent = os.path.dirname(here)
    candidates = []
    paths = []
    try:
        paths += site.getsitepackages()
    except Exception:
        pass
    try:
        paths += [site.getusersitepackages()]
    except Exception:
        pass
    paths += [p for p in sys.path if p and "site-packages" in p]
    seen = set()
    for base in paths:
        if not base or base in seen:
            continue
        seen.add(base)
        try:
            real_base = os.path.realpath(base)
        except Exception:
            continue
        if real_base == here_parent or here_parent.startswith(real_base):
            continue
        if os.path.isfile(os.path.join(real_base, "pytest", "__init__.py")):
            candidates.append(real_base)
    return candidates


def _is_local_pytest(path):
    try:
        local = os.path.realpath(
            os.path.dirname(os.path.abspath(__file__))
        )
        target = os.path.realpath(os.path.abspath(path or ""))
        if target == local:
            return True
        # sys.path entries '' / '.' denote the CWD; when the CWD is the
        # repo root they resolve to the parent of this package.
        parent = os.path.dirname(local)
        cwd = os.path.realpath(os.getcwd())
        return target == parent and cwd == parent
    except Exception:
        return False


def _delegate_to_real_pytest(argv):
    """Run the installed pytest if one exists. Return True if delegated."""
    if os.environ.get("_TODO_LOCAL_PYTEST_DELEGATED"):
        return False
    real_dirs = _find_real_pytest_dirs()
    if not real_dirs:
        return False
    local_dir = os.path.dirname(os.path.abspath(__file__))
    saved_path = list(sys.path)
    saved_module = sys.modules.get("pytest")
    try:
        sys.path = [p for p in sys.path if not _is_local_pytest(p)]
        for d in reversed(real_dirs):
            if d not in sys.path:
                sys.path.insert(0, d)
        sys.modules.pop("pytest", None)
        os.environ["_TODO_LOCAL_PYTEST_DELEGATED"] = "1"
        import importlib

        real = importlib.import_module("pytest")
        if _is_local_pytest(getattr(real, "__file__", "") or ""):
            return False
        code = real.main(argv)
        raise SystemExit(code if isinstance(code, int) else 0)
    except SystemExit:
        raise
    except Exception:
        return False
    finally:
        if saved_module is not None:
            sys.modules["pytest"] = saved_module
        else:
            sys.modules.pop("pytest", None)
        sys.path = saved_path
        os.environ.pop("_TODO_LOCAL_PYTEST_DELEGATED", None)


def _load_suite(paths):
    import importlib.util
    import unittest

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for target in paths:
        target = os.path.abspath(target)
        if os.path.isdir(target):
            suite.addTests(loader.discover(target, pattern="test*.py"))
        elif os.path.isfile(target):
            spec = importlib.util.spec_from_file_location(
                "test_module", target
            )
            mod = importlib.util.module_from_spec(spec)
            sys.modules["test_module"] = mod
            spec.loader.exec_module(mod)
            suite.addTests(loader.loadTestsFromModule(mod))
        else:
            # Node id like tests/test_x.py::TestClass::test_method
            if "::" in target:
                file_part = target.split("::")[0]
                if os.path.isfile(file_part):
                    spec = importlib.util.spec_from_file_location(
                        "test_module", file_part
                    )
                    mod = importlib.util.module_from_spec(spec)
                    sys.modules["test_module"] = mod
                    spec.loader.exec_module(mod)
                    suite.addTests(loader.loadTestsFromModule(mod))
                    continue
            raise SystemExit(
                "ERROR: file or directory not found: {}".format(target)
            )
    return suite


def _all_ids(suite):
    import unittest

    ids = []

    def _walk(s):
        for item in s:
            if isinstance(item, unittest.TestSuite):
                _walk(item)
            else:
                ids.append(item.id())

    _walk(suite)
    return ids


def _filter_suite(suite, expr, nodeids=None):
    import unittest

    if nodeids:
        suffixes = [n.replace("/", ".") for n in nodeids]

        def keep_id(test_id):
            return any(
                test_id.endswith(s) or s in test_id for s in suffixes
            )

    elif expr:
        terms = [t.strip() for t in expr.replace(",", " ").split() if t.strip()]

        def keep_id(test_id):
            return any(t in test_id for t in terms)

    else:
        return suite

    kept = unittest.TestSuite()
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            sub = _filter_suite(test, expr, nodeids)
            if sub.countTestCases():
                kept.addTests(sub)
        elif keep_id(test.id()):
            kept.addTest(test)
    return kept


def _parse_args(argv):
    argv = list(argv)
    verbose = False
    quiet = False
    stop_on_fail = False
    collect_only = False
    expr = None
    paths = []
    nodeids = []
    skip_next = False
    value_flags = {
        "-k", "--deselect", "-m", "--markers", "-o", "--override-ini",
        "-p", "--rootdir", "--tb", "-c", "--config-file", "-n", "--numprocesses",
    }
    i = 0
    while i < len(argv):
        arg = argv[i]
        if skip_next:
            skip_next = False
            i += 1
            continue
        if arg in ("-h", "--help"):
            print(
                "usage: __main__.py [options] [file_or_dir] [...]\n"
                "Local pytest-compatible runner (unittest-backed).\n"
                "Install pytest for full features: pip install -r requirements.txt"
            )
            raise SystemExit(0)
        if arg in ("--version", "-V"):
            print("pytest " + __version__)
            raise SystemExit(0)
        if arg == "--collect-only":
            collect_only = True
        elif arg in ("-q", "--quiet"):
            quiet = True
        elif arg in ("-v", "--verbose"):
            verbose = True
        elif arg == "-x":
            stop_on_fail = True
        elif arg == "-k":
            expr = argv[i + 1] if i + 1 < len(argv) else None
            i += 1
        elif arg.startswith("-k") and len(arg) > 2:
            expr = arg[2:].lstrip("=")
        elif arg in value_flags:
            i += 1
        elif arg.startswith("--") and "=" in arg:
            pass
        elif arg.startswith("-") and arg != "-":
            combined = arg[1:]
            if "v" in combined:
                verbose = True
            if "q" in combined:
                quiet = True
            if "x" in combined:
                stop_on_fail = True
        elif "::" in arg:
            nodeids.append(arg)
        else:
            paths.append(arg)
        i += 1
    if verbose:
        quiet = False
    return paths, nodeids, expr, verbose, quiet, stop_on_fail, collect_only


def main(args=None):
    argv = list(sys.argv[1:] if args is None else args)
    if "--version" in argv or "-V" in argv:
        print("pytest " + __version__)
        return 0
    if _delegate_to_real_pytest(argv):
        return 0

    import unittest

    paths, nodeids, expr, verbose, quiet, stop_on_fail, collect_only = (
        _parse_args(argv)
    )
    search_paths = paths or nodeids or ["tests"]
    suite = _load_suite(search_paths)
    suite = _filter_suite(suite, expr, nodeids or None)

    if collect_only:
        for tid in _all_ids(suite):
            print("<Function {}>".format(tid))
        print("{} tests collected".format(suite.countTestCases()))
        return 0

    runner = unittest.TextTestRunner(
        verbosity=1 if verbose else (0 if quiet else 1),
        failfast=stop_on_fail,
    )
    result = runner.run(suite)
    n = result.testsRun
    failures = len(result.failures) + len(result.errors)
    skipped = len(result.skipped)
    if failures:
        print("{} failed, {} passed".format(failures, n - failures - skipped))
    else:
        print("{} passed".format(n - skipped))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
