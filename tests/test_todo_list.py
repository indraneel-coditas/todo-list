"""Unit and persistence tests for the TodoList core (todo_list.py).

Contract under test (from README acceptance criteria / test plan):
- TodoList is constructed with a JSON data-file path (overridable for tests).
- add(title) creates a pending item with a unique id; empty/whitespace
  titles are rejected with a clear error.
- Items can be listed, completed, reopened and deleted by id.
- Operating on a non-existent id raises a clear error.
- State persists to the JSON file and survives reload in a new instance.
- A missing data file starts empty without crashing.

Item representation is normalised through the helpers below so that both
dict items and attribute-bearing objects (with completed/done/status style
fields) are accepted, as long as id, title and status are observable.
"""

import inspect
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IMPORT_ERROR = None
try:
    from todo_list import TodoList
except Exception as exc:  # noqa: BLE001 - turned into a clear test failure below
    TodoList = None
    IMPORT_ERROR = exc


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_todo_list(path):
    """Instantiate TodoList against *path* using the conventional signatures."""
    assert TodoList is not None, (
        f"could not import TodoList from todo_list.py: {IMPORT_ERROR!r}; "
        "expected todo_list.py defining a TodoList class"
    )
    try:
        return TodoList(str(path))
    except TypeError:
        pass
    for kw in (
        "data_file", "filepath", "file_path", "path", "storage_path",
        "storage_file", "db_path", "data_path", "filename", "file",
        "json_file", "store_path",
    ):
        try:
            return TodoList(**{kw: str(path)})
        except TypeError:
            continue
    raise AssertionError(
        "TodoList does not accept a data-file path positionally or via a "
        "common keyword (data_file/filepath/path/...); tests/isolation "
        "require an overridable data file path"
    )


def resolve(obj, names):
    for name in names:
        fn = getattr(obj, name, None)
        if callable(fn):
            return fn
    return None


def maybe_save(tl):
    """Call an explicit save hook if the implementation provides one."""
    save = resolve(tl, ("save", "persist", "save_todos", "persist_todos", "_save"))
    if save is None:
        return
    try:
        sig = inspect.signature(save)
        required = [
            p for p in sig.parameters.values()
            if p.default is p.empty
            and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
        ]
        if required:
            return
    except (TypeError, ValueError):
        pass
    save()


def field(item, *names):
    for name in names:
        if isinstance(item, dict) and name in item:
            return item[name]
        if hasattr(item, name):
            value = getattr(item, name)
            return value() if callable(value) else value
    return None


def item_id(item):
    if isinstance(item, (list, tuple)) and item:
        return item[0]
    value = field(item, "id", "todo_id", "uid", "pk")
    assert value is not None, f"todo item has no observable id: {item!r}"
    return value


def item_title(item):
    if isinstance(item, (list, tuple)) and len(item) > 1:
        return item[1]
    value = field(item, "title", "name", "text", "description", "task")
    assert value is not None, f"todo item has no observable title: {item!r}"
    return str(value)


COMPLETED_WORDS = ("completed", "complete", "done", "finished")
PENDING_WORDS = ("pending", "todo", "open", "active", "incomplete",
                 "not completed", "in_progress", "in-progress")


def item_completed(item):
    if isinstance(item, (list, tuple)):
        if len(item) > 2:
            val = item[2]
            if isinstance(val, str):
                return val.lower() in COMPLETED_WORDS
            return bool(val)
        raise AssertionError(f"cannot determine completed status of {item!r}")
    for name in ("completed", "is_completed", "done", "is_done", "complete"):
        if isinstance(item, dict) and name in item:
            return bool(item[name])
        if hasattr(item, name):
            val = getattr(item, name)
            return bool(val() if callable(val) else val)
    status = field(item, "status", "state")
    if isinstance(status, str):
        low = status.strip().lower()
        if low in COMPLETED_WORDS:
            return True
        if low in PENDING_WORDS:
            return False
    raise AssertionError(
        f"cannot determine completed/pending status of item {item!r}; "
        "expected a completed/done flag or a status field"
    )


def list_items(tl):
    fn = resolve(tl, ("list", "list_todos", "get_all", "all", "items",
                      "get_todos", "todos", "fetch_all"))
    if fn is not None:
        result = fn()
    elif isinstance(getattr(tl, "todos", None), (list, tuple)):
        result = tl.todos
    else:
        try:
            result = list(tl)
        except TypeError:
            raise AssertionError(
                "TodoList exposes no way to list items "
                "(expected list()/list_todos()/todos)"
            )
    if isinstance(result, dict):
        for key in ("todos", "items", "data"):
            if isinstance(result.get(key), (list, tuple)):
                return list(result[key])
        return list(result.values())
    assert result is not None, "listing todos returned None"
    return list(result)


def normalised(tl):
    return [(str(item_id(i)), item_title(i), item_completed(i))
            for i in list_items(tl)]


def add_item(tl, title):
    fn = resolve(tl, ("add", "create", "add_todo", "add_item", "create_todo"))
    assert fn is not None, "TodoList has no add() method"
    return fn(title)


def added_id(tl, result, title):
    """Determine the id of a just-added item from the return value or list."""
    if result is not None and not isinstance(result, (bool, int, str)):
        try:
            return item_id(result)
        except AssertionError:
            pass
    if isinstance(result, (int, str)) and not isinstance(result, bool):
        # Could be the new id (common) - verify it matches a listed item.
        for item in list_items(tl):
            if str(item_id(item)) == str(result):
                return item_id(item)
    matches = [i for i in list_items(tl) if item_title(i).strip() == title.strip()]
    assert matches, f"added item {title!r} not present in list: {list_items(tl)!r}"
    return item_id(matches[-1])


def find_by_id(tl, todo_id):
    for item in list_items(tl):
        if str(item_id(item)) == str(todo_id):
            return item
    return None


def complete_item(tl, todo_id):
    fn = resolve(tl, ("complete", "mark_complete", "complete_todo",
                      "mark_as_complete", "set_completed", "done"))
    assert fn is not None, "TodoList has no complete() method"
    return fn(todo_id)


def reopen_item(tl, todo_id):
    fn = resolve(tl, ("reopen", "mark_pending", "reopen_todo",
                      "mark_as_pending", "uncomplete", "mark_incomplete",
                      "set_pending", "undo", "mark_not_completed"))
    assert fn is not None, "TodoList has no reopen() method"
    return fn(todo_id)


def delete_item(tl, todo_id):
    fn = resolve(tl, ("delete", "remove", "delete_todo", "remove_todo",
                      "delete_item", "remove_item"))
    assert fn is not None, "TodoList has no delete() method"
    return fn(todo_id)


class TodoListTestCase(unittest.TestCase):
    def setUp(self):
        if TodoList is None:
            self.fail(
                f"todo_list.py / TodoList unavailable: {IMPORT_ERROR!r} "
                "(feature not yet implemented)"
            )
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.data_file = Path(self._tmpdir.name) / "todos.json"
        self.tl = make_todo_list(self.data_file)

    def reload_list(self):
        maybe_save(self.tl)
        return make_todo_list(self.data_file)

    def assert_clear_error(self, thunk, fragments, *, context="operation"):
        """Assert thunk raises a clear, user-facing error mentioning fragments."""
        with self.assertRaises(Exception) as cm:
            thunk()
        exc = cm.exception
        self.assertNotIsInstance(
            exc, AssertionError,
            f"{context} failed with AssertionError instead of a clear error: {exc!r}",
        )
        message = f"{type(exc).__name__}: {exc} {exc.args!r}".lower()
        self.assertTrue(
            any(frag.lower() in message for frag in fragments),
            f"{context} error should clearly mention one of {fragments}; "
            f"got {type(exc).__name__}: {exc!r}",
        )
        return exc


# ---------------------------------------------------------------------------
# Core behaviour
# ---------------------------------------------------------------------------

class TestAddAndList(TodoListTestCase):
    def test_new_list_is_empty(self):
        self.assertEqual(list_items(self.tl), [])

    def test_add_creates_pending_item_with_id(self):
        result = add_item(self.tl, "Buy milk")
        items = list_items(self.tl)
        self.assertEqual(len(items), 1, f"expected 1 item after add, got {items!r}")
        item = items[0]
        self.assertEqual(item_title(item), "Buy milk")
        self.assertIsNotNone(item_id(item))
        self.assertFalse(item_completed(item), "newly added item must start pending")
        self.assertEqual(str(added_id(self.tl, result, "Buy milk")), str(item_id(item)))

    def test_add_multiple_items_have_unique_ids_and_preserve_order(self):
        add_item(self.tl, "Alpha task")
        add_item(self.tl, "Beta task")
        add_item(self.tl, "Gamma task")
        items = list_items(self.tl)
        ids = [str(item_id(i)) for i in items]
        self.assertEqual(len(ids), len(set(ids)), f"ids must be unique, got {ids}")
        self.assertEqual(
            [item_title(i) for i in items],
            ["Alpha task", "Beta task", "Gamma task"],
        )
        self.assertTrue(all(not item_completed(i) for i in items))

    def test_add_title_with_surrounding_whitespace_keeps_core_text(self):
        add_item(self.tl, "  Buy milk  ")
        items = list_items(self.tl)
        self.assertEqual(len(items), 1)
        self.assertIn("Buy milk", item_title(items[0]))

    def test_ids_remain_unique_after_delete_and_add(self):
        add_item(self.tl, "First task")
        add_item(self.tl, "Second task")
        first_id = item_id(list_items(self.tl)[0])
        second_id = item_id(list_items(self.tl)[1])
        delete_item(self.tl, first_id)
        add_item(self.tl, "Third task")
        ids = [str(item_id(i)) for i in list_items(self.tl)]
        self.assertEqual(len(ids), len(set(ids)), f"ids must stay unique, got {ids}")
        self.assertIn(str(second_id), ids)
        self.assertEqual(len(ids), 2)


class TestCompleteAndReopen(TodoListTestCase):
    def test_complete_changes_status_to_completed(self):
        add_item(self.tl, "Write report")
        todo_id = item_id(list_items(self.tl)[0])
        complete_item(self.tl, todo_id)
        item = find_by_id(self.tl, todo_id)
        self.assertIsNotNone(item)
        self.assertTrue(item_completed(item), "completed item must report done/completed")

    def test_complete_only_affects_target_item(self):
        add_item(self.tl, "Task one")
        add_item(self.tl, "Task two")
        ids = [item_id(i) for i in list_items(self.tl)]
        complete_item(self.tl, ids[0])
        self.assertTrue(item_completed(find_by_id(self.tl, ids[0])))
        self.assertFalse(item_completed(find_by_id(self.tl, ids[1])))

    def test_reopen_completed_returns_to_pending(self):
        add_item(self.tl, "Write report")
        todo_id = item_id(list_items(self.tl)[0])
        complete_item(self.tl, todo_id)
        self.assertTrue(item_completed(find_by_id(self.tl, todo_id)))
        reopen_item(self.tl, todo_id)
        item = find_by_id(self.tl, todo_id)
        self.assertIsNotNone(item)
        self.assertFalse(item_completed(item), "reopened item must be pending again")

    def test_complete_persists_after_reload(self):
        add_item(self.tl, "Pay bills")
        todo_id = item_id(list_items(self.tl)[0])
        complete_item(self.tl, todo_id)
        reloaded = self.reload_list()
        item = find_by_id(reloaded, todo_id)
        self.assertIsNotNone(item, "completed item must survive reload")
        self.assertTrue(item_completed(item), "completed status must persist after reload")

    def test_reopen_persists_after_reload(self):
        add_item(self.tl, "Pay bills")
        todo_id = item_id(list_items(self.tl)[0])
        complete_item(self.tl, todo_id)
        reopen_item(self.tl, todo_id)
        reloaded = self.reload_list()
        item = find_by_id(reloaded, todo_id)
        self.assertIsNotNone(item, "reopened item must survive reload")
        self.assertFalse(item_completed(item), "reopened (pending) status must persist")


class TestDelete(TodoListTestCase):
    def test_delete_removes_item(self):
        add_item(self.tl, "Keep me")
        add_item(self.tl, "Delete me")
        keep_id, delete_id = (item_id(i) for i in list_items(self.tl))
        delete_item(self.tl, delete_id)
        items = list_items(self.tl)
        self.assertEqual([item_title(i) for i in items], ["Keep me"])
        self.assertIsNone(find_by_id(self.tl, delete_id))

    def test_delete_removes_from_persisted_storage(self):
        add_item(self.tl, "Vanish permanently")
        add_item(self.tl, "Stay here")
        delete_id = item_id(list_items(self.tl)[0])
        delete_item(self.tl, delete_id)
        maybe_save(self.tl)
        reloaded = self.reload_list()
        self.assertIsNone(
            find_by_id(reloaded, delete_id),
            "deleted item must not reappear after reload",
        )
        self.assertEqual([t for _, t, _ in normalised(reloaded)], ["Stay here"])
        if self.data_file.exists():
            raw = self.data_file.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn(
                "Vanish permanently", raw,
                "deleted title must be removed from the persisted JSON file",
            )


class TestInvalidInput(TodoListTestCase):
    def test_empty_title_is_rejected_and_creates_nothing(self):
        self.assert_clear_error(
            lambda: add_item(self.tl, ""),
            ("empty", "blank", "title", "required", "invalid", "whitespace"),
            context="add('')",
        )
        self.assertEqual(list_items(self.tl), [], "rejected add must not create an item")

    def test_whitespace_only_title_is_rejected_and_creates_nothing(self):
        add_item(self.tl, "Real task")
        before = normalised(self.tl)
        for bad in ("   ", "\t", " \n "):
            with self.subTest(title=repr(bad)):
                self.assert_clear_error(
                    lambda bad=bad: add_item(self.tl, bad),
                    ("empty", "blank", "title", "required", "invalid", "whitespace"),
                    context=f"add({bad!r})",
                )
        self.assertEqual(
            normalised(self.tl), before,
            "rejected whitespace-only titles must not alter existing todos",
        )

    def test_complete_unknown_id_raises_and_preserves_existing(self):
        add_item(self.tl, "Existing task")
        before = normalised(self.tl)
        self.assert_clear_error(
            lambda: complete_item(self.tl, 999999),
            ("999999", "not found", "no such", "no todo", "does not exist",
             "doesn't exist", "unknown", "invalid"),
            context="complete(999999)",
        )
        self.assertEqual(normalised(self.tl), before)

    def test_reopen_unknown_id_raises_and_preserves_existing(self):
        add_item(self.tl, "Existing task")
        todo_id = item_id(list_items(self.tl)[0])
        complete_item(self.tl, todo_id)
        before = normalised(self.tl)
        self.assert_clear_error(
            lambda: reopen_item(self.tl, 999999),
            ("999999", "not found", "no such", "no todo", "does not exist",
             "doesn't exist", "unknown", "invalid"),
            context="reopen(999999)",
        )
        self.assertEqual(normalised(self.tl), before)

    def test_delete_unknown_id_raises_and_preserves_existing(self):
        add_item(self.tl, "Existing task")
        before = normalised(self.tl)
        self.assert_clear_error(
            lambda: delete_item(self.tl, 999999),
            ("999999", "not found", "no such", "no todo", "does not exist",
             "doesn't exist", "unknown", "invalid"),
            context="delete(999999)",
        )
        self.assertEqual(normalised(self.tl), before)

    def test_operations_on_deleted_id_fail(self):
        add_item(self.tl, "Short lived")
        todo_id = item_id(list_items(self.tl)[0])
        delete_item(self.tl, todo_id)
        self.assert_clear_error(
            lambda: complete_item(self.tl, todo_id),
            (str(todo_id), "not found", "no such", "no todo", "does not exist",
             "unknown", "invalid"),
            context="complete(deleted id)",
        )
        self.assert_clear_error(
            lambda: delete_item(self.tl, todo_id),
            (str(todo_id), "not found", "no such", "no todo", "does not exist",
             "unknown", "invalid"),
            context="delete(deleted id)",
        )
        self.assertEqual(list_items(self.tl), [])


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

class TestPersistence(TodoListTestCase):
    def test_missing_data_file_starts_empty_without_crashing(self):
        self.assertFalse(self.data_file.exists())
        self.assertEqual(list_items(self.tl), [])

    def test_save_then_reload_yields_identical_items_and_statuses(self):
        add_item(self.tl, "First persistent")
        add_item(self.tl, "Second persistent")
        add_item(self.tl, "Third persistent")
        second_id = item_id(list_items(self.tl)[1])
        complete_item(self.tl, second_id)
        before = normalised(self.tl)
        reloaded = self.reload_list()
        self.assertEqual(
            normalised(reloaded), before,
            "reload into a new TodoList must yield identical ids/titles/statuses",
        )

    def test_todos_survive_multiple_reloads_and_appends(self):
        add_item(self.tl, "Original task")
        reloaded = self.reload_list()
        add_item(reloaded, "Later task")
        self.tl = reloaded
        again = self.reload_list()
        self.assertEqual(
            [t for _, t, _ in normalised(again)],
            ["Original task", "Later task"],
        )

    def test_data_file_is_valid_json_containing_items_after_add(self):
        add_item(self.tl, "JSON stored task")
        maybe_save(self.tl)
        self.assertTrue(
            self.data_file.exists(),
            f"data file {self.data_file} must be created after add",
        )
        text = self.data_file.read_text(encoding="utf-8")
        parsed = json.loads(text)  # must be valid JSON
        self.assertIn("JSON stored task", text)
        self.assertIsInstance(parsed, (list, dict))

    def test_empty_list_after_deleting_all_persists_as_empty(self):
        add_item(self.tl, "Only task")
        delete_item(self.tl, item_id(list_items(self.tl)[0]))
        reloaded = self.reload_list()
        self.assertEqual(list_items(reloaded), [])
        if self.data_file.exists():
            text = self.data_file.read_text(encoding="utf-8").strip()
            if text:
                parsed = json.loads(text)
                items = parsed if isinstance(parsed, list) else parsed.get("todos", [])
                self.assertEqual(items, [])


if __name__ == "__main__":
    unittest.main()
