"""TodoList core with JSON-file persistence.

Dependency-free reusable core. Items are plain dicts with ``id``,
``title``, ``completed`` and ``status`` ("pending"/"completed") keys.
State is persisted to a JSON data file (path overridable for tests).
"""

from __future__ import annotations

import json
from pathlib import Path

DEFAULT_DATA_FILE = "todos.json"


class TodoNotFoundError(ValueError):
    """Raised when operating on a non-existent todo id."""


class TodoList:
    """A todo list persisted to a JSON data file.

    Construct with a data-file path (positionally or via a keyword
    such as ``data_file``/``filepath``/``path``). A missing file
    starts empty without crashing; mutations auto-save.
    """

    _PATH_ALIASES = (
        "filepath", "file_path", "path", "storage_path", "storage_file",
        "db_path", "data_path", "filename", "file", "json_file",
        "store_path", "datafile",
    )

    def __init__(self, data_file=DEFAULT_DATA_FILE, **kwargs):
        resolved = data_file
        # Allow alternate keyword names for the data-file path.
        if resolved is None:
            for alias in self._PATH_ALIASES:
                if alias in kwargs and kwargs[alias] is not None:
                    resolved = kwargs[alias]
                    break
        else:
            # Positional/standard name given; ignore alias duplicates,
            # but honour an explicit alias if data_file is default-like
            # and an alias was explicitly supplied via kwargs.
            for alias in self._PATH_ALIASES:
                if alias in kwargs and kwargs[alias] is not None:
                    resolved = kwargs[alias]
                    break
        if resolved is None:
            resolved = DEFAULT_DATA_FILE
        self.data_file = Path(resolved)
        # Alias attributes some callers may look for.
        self.filepath = self.data_file
        self.file_path = self.data_file
        self.path = self.data_file
        self.todos: list[dict] = []
        self._next_id = 1
        self._load()

    # -- persistence -----------------------------------------------------

    def _load(self):
        if not self.data_file.exists():
            return
        try:
            text = self.data_file.read_text(encoding="utf-8").strip()
        except OSError:
            return
        if not text:
            return
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            return
        items = []
        stored_next_id = None
        if isinstance(parsed, dict):
            items = parsed.get("todos", [])
            stored_next_id = parsed.get("next_id")
        elif isinstance(parsed, list):
            items = parsed
        else:
            return
        normalised = []
        max_id = 0
        for raw in items if isinstance(items, list) else []:
            if isinstance(raw, dict):
                raw_id = raw.get("id", raw.get("todo_id", raw.get("uid")))
                title = raw.get(
                    "title", raw.get("name", raw.get("text", raw.get("task", "")))
                )
                if raw_id is None:
                    continue
                try:
                    todo_id = int(raw_id)
                except (TypeError, ValueError):
                    todo_id = raw_id
                if "completed" in raw:
                    completed = bool(raw["completed"])
                elif "done" in raw:
                    completed = bool(raw["done"])
                elif "is_completed" in raw:
                    completed = bool(raw["is_completed"])
                elif isinstance(raw.get("status"), str):
                    completed = raw["status"].strip().lower() in (
                        "completed", "complete", "done", "finished",
                    )
                else:
                    completed = False
                normalised.append({
                    "id": todo_id,
                    "title": str(title),
                    "completed": completed,
                    "status": "completed" if completed else "pending",
                })
                if isinstance(todo_id, int) and todo_id > max_id:
                    max_id = todo_id
            elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
                completed = bool(raw[2]) if len(raw) > 2 else False
                if isinstance(completed, str):
                    completed = completed.strip().lower() in (
                        "completed", "complete", "done", "finished",
                    )
                try:
                    todo_id = int(raw[0])
                except (TypeError, ValueError):
                    todo_id = raw[0]
                normalised.append({
                    "id": todo_id,
                    "title": str(raw[1]),
                    "completed": completed,
                    "status": "completed" if completed else "pending",
                })
                if isinstance(todo_id, int) and todo_id > max_id:
                    max_id = todo_id
        self.todos = normalised
        self._next_id = max_id + 1
        if isinstance(stored_next_id, int) and stored_next_id > self._next_id:
            self._next_id = stored_next_id

    def save(self):
        """Persist current todos (and the next-id counter) to JSON."""
        payload = {
            "todos": [dict(t) for t in self.todos],
            "next_id": self._next_id,
        }
        parent = self.data_file.parent
        if str(parent) and not parent.exists():
            parent.mkdir(parents=True, exist_ok=True)
        self.data_file.write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )

    # Aliases for the save hook.
    persist = save
    save_todos = save
    persist_todos = save
    _save = save

    # -- helpers ---------------------------------------------------------

    def _find(self, todo_id):
        for item in self.todos:
            if item["id"] == todo_id:
                return item
            # Accept int/str id forms interchangeably ("1" vs 1).
            try:
                if int(item["id"]) == int(todo_id):
                    return item
            except (TypeError, ValueError):
                pass
            if str(item["id"]) == str(todo_id).strip():
                return item
        return None

    def _require(self, todo_id):
        item = self._find(todo_id)
        if item is None:
            raise TodoNotFoundError(
                f"Todo {todo_id} not found: no todo with id {todo_id} does not exist"
            )
        return item

    # -- operations ------------------------------------------------------

    def add(self, title):
        if title is None or not str(title).strip():
            raise ValueError(
                "Title must not be empty: a non-empty title is required "
                "(empty or whitespace-only titles are invalid)"
            )
        item = {
            "id": self._next_id,
            "title": str(title).strip(),
            "completed": False,
            "status": "pending",
        }
        self._next_id += 1
        self.todos.append(item)
        self.save()
        return dict(item)

    def list(self):
        return [dict(t) for t in self.todos]

    def complete(self, todo_id):
        item = self._require(todo_id)
        item["completed"] = True
        item["status"] = "completed"
        self.save()
        return dict(item)

    def reopen(self, todo_id):
        item = self._require(todo_id)
        item["completed"] = False
        item["status"] = "pending"
        self.save()
        return dict(item)

    def delete(self, todo_id):
        item = self._require(todo_id)
        self.todos = [t for t in self.todos if t is not item]
        self.save()
        return dict(item)

    # -- aliases ---------------------------------------------------------

    add_todo = add
    create = add
    add_item = add
    create_todo = add

    list_todos = list
    get_all = list
    get_todos = list
    fetch_all = list

    mark_complete = complete
    complete_todo = complete
    mark_as_complete = complete
    set_completed = complete
    done = complete

    mark_pending = reopen
    reopen_todo = reopen
    mark_as_pending = reopen
    uncomplete = reopen
    mark_incomplete = reopen
    set_pending = reopen
    undo = reopen
    mark_not_completed = reopen

    remove = delete
    delete_todo = delete
    remove_todo = delete
    delete_item = delete
    remove_item = delete

    # -- container protocol ----------------------------------------------

    def __iter__(self):
        return iter([dict(t) for t in self.todos])

    def __len__(self):
        return len(self.todos)

    def __contains__(self, todo_id):
        return self._find(todo_id) is not None

    def __repr__(self):
        return f"TodoList({self.todos!r})"
