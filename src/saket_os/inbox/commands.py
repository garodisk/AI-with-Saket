"""`saket inbox …`"""

import argparse
from dataclasses import replace

from saket_os.alerts import NoAlerts
from saket_os.errors import OwnerError
from saket_os.google.drive import DriveStore
from saket_os.inbox.folder import Typed
from saket_os.inbox.settings import load_inbox_settings
from saket_os.inbox.work import PROBLEM, RECORD, Handler, State, find, load_log
from saket_os.research.commands import add_mode
from saket_os.research.ledger import home
from saket_os.research.settings import load_research_settings
from saket_os.safe_log import Event, PublicId, log, show_private
from saket_os.settings import RunMode
from saket_os.store import save
from saket_os.workspace import DROP_FOLDER, open_workspace


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    inbox = commands.add_parser("inbox", help="links, notes, voice memos and clips from a phone")
    actions = inbox.add_subparsers(required=True)

    def action(name: str, text: str, run: object) -> argparse.ArgumentParser:
        command = actions.add_parser(name, help=text)
        add_mode(command)
        command.set_defaults(run=run)
        return command

    action("run", "handle what is new", run_inbox)
    draft = action("draft", "write drafts from a link or a thought, now", run_draft)
    draft.add_argument("text", help="the link, or your own words with any links in them")
    action("list", "show what was handled, and how it ended", run_list)
    action("look", "count what is in the folder, without opening anything", run_look)
    action("folder", "make the Drive folder to share things to, and show its address", run_folder)
    show = action("show", "print what one item said, and what to check", run_show)
    show.add_argument("item")
    retry = action("retry", "handle one item again in the next run", run_retry)
    retry.add_argument("item")


def run_inbox(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    handler = Handler(
        workspace,
        workspace.open_inbox(),
        workspace.speech(),
        load_inbox_settings(),
        load_research_settings(),
    )
    done = handler.run()
    log(Event.INBOX, **{state.value: done[state] for state in State})
    return 1 if done[State.FAILED] else 0


def run_draft(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    typed = Typed(options.text.strip(), workspace.now())
    # The owner is here, so an email about it would only be noise.
    quiet = replace(workspace, alerts=NoAlerts())
    settings, research = load_inbox_settings(), load_research_settings()
    Handler(quiet, typed, workspace.speech(), settings, research).run()
    handled = load_log(workspace.store).items[typed.items()[0].fingerprint]
    log(Event.INBOX, name=PublicId(handled.id), state=handled.state)
    return 1 if handled.state is State.FAILED else 0


def run_list(options: argparse.Namespace) -> int:
    for handled in load_log(open_workspace(options.mode).store).items.values():
        log(
            Event.INBOX,
            name=PublicId(handled.id),
            kind=handled.item.kind,
            state=handled.state,
            attempts=handled.attempts,
        )
    return 0


def run_look(options: argparse.Namespace) -> int:
    items = open_workspace(options.mode).open_inbox().items()
    kinds = [item.kind.value for item in items]
    log(Event.INBOX, files=len(items), **{kind: kinds.count(kind) for kind in sorted(set(kinds))})
    return 0


def run_folder(options: argparse.Namespace) -> int:
    if options.mode is not RunMode.PRODUCTION:
        raise OwnerError("Only --mode production uses Drive. Dry runs read data/inbox/")
    store = open_workspace(options.mode).store
    if isinstance(store, DriveStore):
        show_private(f"https://drive.google.com/drive/folders/{store.folder(DROP_FOLDER)}")
    return 0


def run_show(options: argparse.Namespace) -> int:
    store = open_workspace(options.mode).store
    handled = find(store, options.item)
    names = ["summary.md", *([PROBLEM] if handled.state is State.FAILED else [])]
    parts = [store.read(f"{home(handled.id)}/{name}") for name in names]
    show_private("\n".join(part.decode() for part in parts if part) or "Nothing was written yet")
    return 0


def run_retry(options: argparse.Namespace) -> int:
    store = open_workspace(options.mode).store
    record = load_log(store)
    chosen = [h for h in record.items.values() if h.id == options.item]
    if not chosen:
        raise OwnerError("There is no inbox item with that name")
    chosen[0].state, chosen[0].attempts, chosen[0].alert = State.FAILED, 0, None
    save(store, RECORD, record)
    return run_list(options)
