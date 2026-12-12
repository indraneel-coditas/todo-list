"""Command-line interface for the todo list application.

Usage:
    python3 main.py add "Buy milk"
    python3 main.py list
    python3 main.py complete 1
    python3 main.py reopen 1
    python3 main.py delete 1

Options:
    --file / --data-file PATH   JSON data file (default: todos.json,
                                overridable via the TODO_FILE env var).

Run with no arguments or ``--help`` to see usage.
"""

from __future__ import annotations

import argparse
import os
import sys

from todo_list import DEFAULT_DATA_FILE, TodoList

# Accepted spellings for the data-file flag (both before and, on
# subcommands, after the subcommand name).
FILE_FLAGS = ("--file", "--data-file", "--filepath", "--file-path", "--path")


def _status_label(item):
    return "completed" if item["completed"] else "pending"


def format_item(item):
    mark = "[x]" if item["completed"] else "[ ]"
    return f"{item['id']}: {item['title']} {mark} ({_status_label(item)})"


def build_parser():
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Simple todo list. Commands: add, list, complete, "
                    "reopen, delete.",
    )
    parser.add_argument(
        *FILE_FLAGS,
        dest="file",
        default=None,
        metavar="PATH",
        help="JSON data file for todos (default: todos.json, or the "
             "TODO_FILE environment variable)",
    )
    subparsers = parser.add_subparsers(dest="command")

    # Parent for subcommands so --file also works after the subcommand,
    # e.g. ``main.py add "task" --file todos.json``. SUPPRESS default
    # keeps a flag given before the subcommand from being overwritten.
    file_after = argparse.ArgumentParser(add_help=False)
    file_after.add_argument(
        *FILE_FLAGS,
        dest="file",
        default=argparse.SUPPRESS,
        metavar="PATH",
        help="JSON data file for todos",
    )

    p_add = subparsers.add_parser(
        "add", parents=[file_after], help="Add a new todo"
    )
    p_add.add_argument("title", nargs="+", help="Title of the todo")

    subparsers.add_parser(
        "list", parents=[file_after], help="List all todos"
    )

    for name, help_text in (
        ("complete", "Mark a todo complete"),
        ("reopen", "Reopen a completed todo (mark pending)"),
        ("delete", "Delete a todo"),
    ):
        p = subparsers.add_parser(name, parents=[file_after], help=help_text)
        p.add_argument("id", type=int, help="ID of the todo")

    return parser


def resolve_data_file(args):
    return (
        getattr(args, "file", None)
        or os.environ.get("TODO_FILE")
        or DEFAULT_DATA_FILE
    )


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # argparse exits itself for --help (0) and bad args (2) after
        # printing help/errors; convert that to a return code so callers
        # invoking main() in-process get a clean exit status.
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 1

    if not getattr(args, "command", None):
        parser.print_help()
        return 0

    todo_list = TodoList(resolve_data_file(args))

    try:
        if args.command == "add":
            title = " ".join(args.title)
            item = todo_list.add(title)
            print(f"Added todo {format_item(item)}")
        elif args.command == "list":
            items = todo_list.list()
            if not items:
                print("No todos yet. The list is empty.")
            else:
                for item in items:
                    print(format_item(item))
        elif args.command == "complete":
            item = todo_list.complete(args.id)
            print(f"Completed todo {format_item(item)}")
        elif args.command == "reopen":
            item = todo_list.reopen(args.id)
            print(f"Reopened todo {format_item(item)}")
        elif args.command == "delete":
            item = todo_list.delete(args.id)
            print(f"Deleted todo {item['id']}: {item['title']}")
    except (ValueError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
