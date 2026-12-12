# todo-list

A simple, dependency-free Python todo list application.

- `todo_list.py` — reusable `TodoList` core with JSON-file persistence
  (add, list, complete, reopen, delete).
- `main.py` — `argparse` command-line interface wrapping the core.

## Requirements

Python 3.10+. The application itself has no third-party dependencies.
pytest is used only to run the tests (see `requirements.txt`); the test
suite is stdlib-`unittest`-based, and a repo-local runner in `pytest/`
lets `python3 -m pytest` work even before pytest is installed.

## Usage

```bash
python3 main.py add "Buy milk"     # add a todo
python3 main.py list               # list todos (id, title, status)
python3 main.py complete 1         # mark todo 1 complete
python3 main.py reopen 1           # reopen todo 1 (back to pending)
python3 main.py delete 1           # delete todo 1
```

Run with no arguments or `--help` for full usage:

```bash
python3 main.py --help
```

### Data file

Todos are stored in a JSON data file, by default `todos.json` in the
current directory, so they survive across separate CLI invocations.
Override the path with `--file` (aliases: `--data-file`, `--filepath`,
`--file-path`, `--path`), before or after the subcommand, or via the
`TODO_FILE` environment variable:

```bash
python3 main.py --file /tmp/my-todos.json add "Isolated task"
python3 main.py add "Another task" --file /tmp/my-todos.json
TODO_FILE=/tmp/my-todos.json python3 main.py list
```

### Errors

- Empty or whitespace-only titles are rejected with an error and a
  non-zero exit code; no item is created.
- Completing, reopening, or deleting a non-existent id fails with a
  clear error and a non-zero exit code, leaving existing todos unchanged.

## Library API

```python
from todo_list import TodoList

todos = TodoList("todos.json")   # or TodoList(data_file="todos.json")
item = todos.add("Buy milk")     # -> {"id": 1, "title": "Buy milk", ...}
print(todos.list())
todos.complete(item["id"])
todos.reopen(item["id"])
todos.delete(item["id"])
```

## Tests

```bash
python3 -m unittest discover -s tests -v
python3 -m pytest -q
```

Install the real pytest (optional, recommended):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # or: pip install pytest
python3 -m pytest -q              # delegates via pytest/ shim to installed pytest
```

If pytest is not installed, `python3 -m pytest` falls back to the
repo-local shim in `pytest/`, which runs the same unittest suite and
honours `-q`/`-v`/`-x`/`-k`, `--version` and `--collect-only`.
