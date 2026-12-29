"""`saket preferences …`"""

import argparse
from collections.abc import Callable

from saket_os.editions import NEW_YORK
from saket_os.preferences import add, change, checked, load_preferences
from saket_os.safe_log import Event, PublicId, log, show_private
from saket_os.workspace import open_workspace


def add_commands(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
    add_mode: Callable[[argparse.ArgumentParser], None],
) -> None:
    preferences = commands.add_parser("preferences", help="what to remember for everything written")
    actions = preferences.add_subparsers(required=True)

    def action(name: str, text: str, run: object, *given: str) -> None:
        command = actions.add_parser(name, help=text)
        add_mode(command)
        for argument in given:
            command.add_argument(argument)
        command.set_defaults(run=run)

    action("add", "remember something from now on", run_add, "text")
    action("list", "show what is remembered", run_list)
    action("change", "give one new words", run_change, "preference", "text")
    action("remove", "forget one", run_remove, "preference")


def run_add(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    new = add(workspace.store, options.text, workspace.now().astimezone(NEW_YORK).date())
    log(Event.PREFERENCE, name=PublicId(new.id), saved=True)
    return 0


def run_list(options: argparse.Namespace) -> int:
    kept = load_preferences(open_workspace(options.mode).store).kept
    for item in kept:
        show_private(f"{item.id}  {item.since}  {item.text}")
    log(Event.PREFERENCE, count=len(kept))
    return 0


def run_change(options: argparse.Namespace) -> int:
    change(open_workspace(options.mode).store, options.preference, checked(options.text))
    log(Event.PREFERENCE, saved=True)
    return 0


def run_remove(options: argparse.Namespace) -> int:
    change(open_workspace(options.mode).store, options.preference, None)
    log(Event.PREFERENCE, removed=True)
    return 0
