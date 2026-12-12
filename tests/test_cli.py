"""End-to-end CLI tests for main.py.

Contract under test (from README acceptance criteria / test plan):
- `python3 main.py add/list/complete/reopen/delete` works against a JSON
  data file whose path is overridable (for tests/isolation).
- Todos survive across separate CLI invocations via that file.
- Listing shows id, title and completed/pending status, with a clear
  empty-state message when there are no todos.
- Empty/whitespace titles and unknown ids fail with a clear error and a
  non-zero exit code, without altering existing todos.
- No arguments or --help prints usage describing all commands.

The data-file flag name is not fixed by the spec, so it is discovered at
runtime from --help / common flag names, then used for every invocation.
Tests invoke the CLI both in-process (main.main with patched argv) and as
separate `python3 main.py` subprocesses (true cross-invocation persistence).
"""

import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
MAIN_PY = ROOT / "main.py"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IMPORT_ERROR = None
try:
    import main as cli_module  # noqa: F401
except Exception as exc:  # noqa: BLE001 - reported as test failures below
    cli_module = None
    IMPORT_ERROR = exc

FILE_FLAG_CANDIDATES = (
    "--file", "--data-file", "--filepath", "--file-path", "--path",
    "--data", "--db", "--storage", "--datafile", "-f",
)
EMPTY_PHRASES = (
    "no todos", "empty", "nothing to do", "no tasks", "no items",
    "list is empty", "no todo",
)
USAGE_WORDS = ("usage", "add", "list", "complete", "delete")


def run_main(argv):
    """Run main.main() in-process; return (exit_code, combined_output)."""
    if cli_module is None:
        raise AssertionError(
            f"could not import main.py: {IMPORT_ERROR!r} "
            "(feature not yet implemented)"
        )
    main_fn = getattr(cli_module, "main", None)
    if not callable(main_fn):
        raise AssertionError("main.py must expose a callable main() entry point")

    out, err = io.StringIO(), io.StringIO()
    code = 0
    with mock.patch.object(sys, "argv", argv):
        with redirect_stdout(out), redirect_stderr(err):
            try:
                result = main_fn()
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else (
                    0 if exc.code is None else 1
                )
            except BrokenPipeError:
                code = 0
    if isinstance(result, int):
        code = result
    elif result is not None and code == 0:
        # A truthy non-int return treated by some mains as an error code.
        code = 1 if result else 0
    return code, out.getvalue() + err.getvalue()


def run_subprocess(args, data_file=None, extra_argv=None):
    """Run `python3 main.py ...` as a separate process."""
    cmd = [sys.executable, str(MAIN_PY)]
    argv = list(args)
    if extra_argv:
        argv = extra_argv(argv)
    cmd += argv
    proc = subprocess.run(
        cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=30,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def file_flag(data_file, help_text=""):
    """Discover the data-file CLI flag: --help first, then common names."""
    if help_text:
        for match in re.finditer(r"--[\w-]+", help_text):
            flag = match.group(0)
            if any(word in flag for word in
                   ("file", "data", "path", "storage", "db", "store")):
                return flag
    for flag in FILE_FLAG_CANDIDATES:
        if help_text and flag in help_text:
            return flag
    return "--file"


class CliTestCase(unittest.TestCase):
    def setUp(self):
        if cli_module is None:
            self.fail(
                f"main.py unavailable: {IMPORT_ERROR!r} "
                "(feature not yet implemented)"
            )
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.data_file = Path(self._tmpdir.name) / "todos.json"
        # Probe --help once to learn the data-file flag (and usage text).
        _, help_out = run_main(["main.py", "--help"])
        self.flag = file_flag(self.data_file, help_out)
        self._selftest_flag()
        # Pre-create an empty JSON data file so implementations that require
        # an existing file (or `[]` content) still start cleanly.
        self.data_file.write_text("[]", encoding="utf-8")

    def _selftest_flag(self):
        """Fail clearly (not cryptically) if no data-file flag is accepted."""
        if self.data_file.exists():
            return
        code, out = run_main(["main.py", self.flag, str(self.data_file), "list"])
        low = out.lower()
        if code != 0 and "unrecognized" in low:
            code2, out2 = run_main(
                ["main.py", "list", self.flag, str(self.data_file)])
            if code2 != 0 and "unrecognized" in out2.lower():
                code3, out3 = run_main(["main.py", "--help"])
                self.fail(
                    "CLI does not accept an overridable data-file flag "
                    f"(tried '{self.flag}' before/after subcommand); "
                    f"--help output was:\n{out3}\n"
                    "Tests/isolation require a flag such as --file/--data-file "
                    "and/or a TODO_FILE-style environment variable."
                )

    # -- invocation helpers -------------------------------------------------

    def with_file(self, argv):
        return argv[:1] + [self.flag, str(self.data_file)] + argv[1:]

    def invoke(self, *args):
        """In-process CLI call: main.py --file <tmp> <args...>."""
        return run_main(self.with_file(["main.py", *args]))

    def invoke_after(self, *args):
        """In-process CLI call: main.py <args...> --file <tmp>."""
        return run_main(["main.py", *args, self.flag, str(self.data_file)])

    def invoke_subprocess(self, *args):
        return run_subprocess(
            list(args),
            extra_argv=lambda a: [self.flag, str(self.data_file), *a],
        )

    # -- assertion helpers --------------------------------------------------

    def assert_ok(self, code, out, context="command"):
        self.assertEqual(code, 0, f"{context} should exit 0; exit={code}, output:\n{out}")

    def assert_fails(self, code, out, context="command"):
        self.assertNotEqual(
            code, 0,
            f"{context} should exit non-zero for invalid input; got 0, output:\n{out}",
        )
        self.assertTrue(
            out.strip(),
            f"{context} should print a clear error message (got empty output)",
        )
        low = out.lower()
        self.assertTrue(
            any(w in low for w in
                ("error", "empty", "invalid", "not found", "no such",
                 "does not exist", "title", "required")),
            f"{context} error output should explain the problem; got:\n{out}",
        )

    def add_via_cli(self, title):
        code, out = self.invoke("add", title)
        self.assert_ok(code, out, context=f"add {title!r}")
        return out

    def parse_id(self, out, title=None):
        """Extract a todo id from CLI output (prefer the line naming title)."""
        lines = [ln for ln in out.splitlines() if ln.strip()]
        candidates = lines
        if title:
            titled = [ln for ln in lines if title.split()[0] in ln]
            if titled:
                candidates = titled
        for line in candidates:
            match = re.search(r"(?<![\w-])(\d+)\s*(?:[:.|\]])\s+|\bID[:=\s]+(\d+)", line)
            if match:
                return match.group(1) or match.group(2)
            match = re.search(r"^\s*(\d+)\b", line)
            if match:
                return match.group(1)
        for line in candidates:
            match = re.search(r"#?(\d+)", line)
            if match:
                return match.group(1)
        self.fail(f"could not find a todo id in CLI output:\n{out}")

    def list_via_cli(self):
        code, out = self.invoke("list")
        self.assert_ok(code, out, context="list")
        return out


class TestBasicFlow(CliTestCase):
    def test_add_then_list_shows_id_title_and_pending_status(self):
        out = self.add_via_cli("Buy milk")
        todo_id = self.parse_id(out, "Buy milk")
        listing = self.list_via_cli()
        self.assertIn("Buy milk", listing)
        self.assertIn(todo_id, listing, "list output must show the item id")
        low = listing.lower()
        self.assertTrue(
            any(w in low for w in ("pending", "[ ]", "todo", "open", "not done")),
            f"list output must show pending status for a new item; got:\n{listing}",
        )
        self.assertNotIn("completed", low.replace("not completed", ""))

    def test_empty_list_shows_clear_empty_state_message(self):
        _, listing = self.invoke("list")
        low = listing.lower().strip()
        self.assertTrue(
            any(p in low for p in EMPTY_PHRASES),
            "empty list must show a clear empty-state message such as "
            f"'No todos yet...'; got:\n{listing}",
        )

    def test_add_multiple_and_list_shows_all(self):
        self.add_via_cli("Alpha task")
        self.add_via_cli("Beta task")
        listing = self.list_via_cli()
        self.assertIn("Alpha task", listing)
        self.assertIn("Beta task", listing)


class TestCompleteReopenDelete(CliTestCase):
    def test_complete_changes_status_in_list_output(self):
        self.add_via_cli("Write report")
        listing = self.list_via_cli()
        todo_id = self.parse_id(listing, "Write report")
        code, out = self.invoke("complete", todo_id)
        self.assert_ok(code, out, context="complete")
        listing = self.list_via_cli()
        self.assertIn("Write report", listing)
        low = listing.lower()
        self.assertTrue(
            any(w in low for w in ("completed", "done", "[x]", "complete")),
            f"completed item must show done/completed status; got:\n{listing}",
        )

    def test_reopen_returns_completed_to_pending(self):
        self.add_via_cli("Write report")
        todo_id = self.parse_id(self.list_via_cli(), "Write report")
        self.assert_ok(*self.invoke("complete", todo_id), context="complete")
        code, out = self.invoke("reopen", todo_id)
        self.assert_ok(code, out, context="reopen")
        low = self.list_via_cli().lower()
        self.assertTrue(
            any(w in low for w in ("pending", "[ ]", "open")),
            f"reopened item must show pending status; got:\n{low}",
        )

    def test_delete_removes_item_from_list_and_storage(self):
        self.add_via_cli("Delete me please")
        self.add_via_cli("Keep me please")
        listing = self.list_via_cli()
        doomed = self.parse_id(listing, "Delete")
        code, out = self.invoke("delete", doomed)
        self.assert_ok(code, out, context="delete")
        listing = self.list_via_cli()
        self.assertNotIn("Delete me please", listing)
        self.assertIn("Keep me please", listing)
        if self.data_file.exists():
            raw = self.data_file.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn(
                "Delete me please", raw,
                "deleted title must be gone from persisted JSON storage",
            )

    def test_complete_persists_across_invocations(self):
        self.add_via_cli("Persist completion")
        todo_id = self.parse_id(self.list_via_cli(), "Persist")
        self.assert_ok(*self.invoke("complete", todo_id), context="complete")
        low = self.list_via_cli().lower()
        self.assertTrue(any(w in low for w in ("completed", "done", "[x]")))
        raw = self.data_file.read_text(encoding="utf-8", errors="ignore").lower()
        self.assertIn("persist completion", raw)
        self.assertTrue(
            any(w in raw for w in ("true", "completed", "done")),
            f"persisted JSON should record completed status; got:\n{raw}",
        )


class TestPersistenceAcrossProcesses(CliTestCase):
    def test_todos_survive_separate_cli_invocations(self):
        code, out = self.invoke_subprocess("add", "Cross-process task")
        self.assert_ok(code, out, context="subprocess add")
        code, out = self.invoke_subprocess("list")
        self.assert_ok(code, out, context="subprocess list")
        self.assertIn("Cross-process task", out)

    def test_complete_and_delete_survive_separate_invocations(self):
        self.assert_ok(*self.invoke_subprocess("add", "Process task"),
                       context="subprocess add")
        code, out = self.invoke_subprocess("list")
        todo_id = self.parse_id(out, "Process")
        code, out = self.invoke_subprocess("complete", todo_id)
        self.assert_ok(code, out, context="subprocess complete")
        code, out = self.invoke_subprocess("list")
        self.assertTrue(any(w in out.lower()
                            for w in ("completed", "done", "[x]")))
        code, out = self.invoke_subprocess("delete", todo_id)
        self.assert_ok(code, out, context="subprocess delete")
        code, out = self.invoke_subprocess("list")
        self.assertNotIn("Process task", out)

    def test_store_is_valid_json_file(self):
        self.add_via_cli("JSON check task")
        self.assertTrue(self.data_file.exists(), "data file must be created")
        parsed = json.loads(self.data_file.read_text(encoding="utf-8"))
        self.assertIsInstance(parsed, (list, dict))
        self.assertIn("JSON check task",
                      self.data_file.read_text(encoding="utf-8"))


class TestInvalidInput(CliTestCase):
    def test_empty_title_rejected_nonzero_no_item_created(self):
        code, out = self.invoke("add", "")
        self.assert_fails(code, out, context="add ''")
        listing = self.list_via_cli()
        low = listing.lower()
        self.assertTrue(
            any(p in low for p in EMPTY_PHRASES),
            f"no item may be created for empty title; list shows:\n{listing}",
        )

    def test_whitespace_only_title_rejected_nonzero(self):
        self.add_via_cli("Real task")
        for bad in ("   ", "\t", " \n "):
            with self.subTest(title=repr(bad)):
                code, out = self.invoke("add", bad)
                self.assert_fails(code, out, context=f"add {bad!r}")
        listing = self.list_via_cli()
        self.assertIn("Real task", listing)
        # Only the one real task may be present.
        count_lines = [ln for ln in listing.splitlines() if "Real task" in ln]
        self.assertEqual(len(count_lines), 1)

    def test_complete_unknown_id_fails_and_preserves_existing(self):
        self.add_via_cli("Existing task")
        before = self.list_via_cli()
        code, out = self.invoke("complete", "999999")
        self.assert_fails(code, out, context="complete 999999")
        self.assertIn(
            "999999", out,
            f"error for unknown id should name the id; got:\n{out}",
        )
        self.assertEqual(
            self.list_via_cli(), before,
            "failed complete must not alter existing todos",
        )

    def test_reopen_unknown_id_fails_and_preserves_existing(self):
        self.add_via_cli("Existing task")
        before = self.list_via_cli()
        code, out = self.invoke("reopen", "999999")
        self.assert_fails(code, out, context="reopen 999999")
        self.assertEqual(self.list_via_cli(), before)

    def test_delete_unknown_id_fails_and_preserves_existing(self):
        self.add_via_cli("Existing task")
        before = self.list_via_cli()
        code, out = self.invoke("delete", "999999")
        self.assert_fails(code, out, context="delete 999999")
        self.assertEqual(self.list_via_cli(), before)
        self.assertIn("Existing task", self.data_file.read_text(
            encoding="utf-8", errors="ignore"))

    def test_non_numeric_id_fails(self):
        self.add_via_cli("Existing task")
        before = self.list_via_cli()
        for cmd in ("complete", "reopen", "delete"):
            with self.subTest(command=cmd):
                code, out = self.invoke(cmd, "not-a-number")
                self.assert_fails(code, out, context=f"{cmd} not-a-number")
        self.assertEqual(self.list_via_cli(), before)


class TestHelp(CliTestCase):
    def assert_usage_describes_all_commands(self, out, context):
        low = out.lower()
        for word in USAGE_WORDS:
            self.assertIn(
                word, low,
                f"{context} output must mention '{word}' (usage describing "
                f"all commands); got:\n{out}",
            )

    def test_help_flag_prints_usage(self):
        code, out = run_main(["main.py", "--help"])
        self.assert_ok(code, out, context="--help")
        self.assert_usage_describes_all_commands(out, "--help")

    def test_no_arguments_prints_usage(self):
        code, out = run_main(["main.py"])
        # Exit code may be 0 (usage) or 2 (argparse error); either is fine
        # as long as usage is shown. Require output describing all commands.
        self.assert_usage_describes_all_commands(out, "no-args invocation")

    def test_help_via_subprocess(self):
        code, out = run_subprocess(["--help"])
        self.assert_ok(code, out, context="subprocess --help")
        self.assert_usage_describes_all_commands(out, "subprocess --help")

    def test_no_arguments_via_subprocess_shows_usage(self):
        code, out = run_subprocess([])
        self.assert_usage_describes_all_commands(out, "subprocess no-args")


class TestAlternateFlagPlacement(CliTestCase):
    """At least one data-file flag placement must work for isolation."""

    def test_flag_after_subcommand_or_env_isolation_available(self):
        code, out = self.invoke_after("add", "Flag placement task")
        if code == 0:
            code2, out2 = self.invoke_after("list")
            self.assert_ok(code2, out2, context="list (flag after subcommand)")
            self.assertIn("Flag placement task", out2)
            return
        # Fall back: flag before subcommand must work (checked in setUp),
        # so this test simply documents that placement is not required.
        code, out = self.invoke("add", "Flag placement task")
        self.assert_ok(code, out, context="add (flag before subcommand)")
        self.assertIn("Flag placement task", self.list_via_cli())


if __name__ == "__main__":
    unittest.main()
