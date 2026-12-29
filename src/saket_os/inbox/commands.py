"""`saket inbox …`"""

import argparse
from datetime import timedelta
from pathlib import Path

from saket_os.errors import OwnerError
from saket_os.google.drive import DriveStore
from saket_os.inbox.folder import SHELVES, Kind, Typed, has_arrived, kind_of
from saket_os.inbox.library import MEDIA, add_file, all_media, described, register
from saket_os.inbox.settings import load_inbox_settings
from saket_os.inbox.work import PROBLEM, RECORD, Handler, State, find, load_log
from saket_os.options import add_mode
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
    media = action("media", "show recordings and pictures, and what awaits editing", run_media)
    media.add_argument("--awaiting", action="store_true", help="only recordings not edited yet")
    add = action("add", "put files from this computer or a chat into the inbox", run_add)
    add.add_argument("files", nargs="+", type=Path)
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
    if not options.text.strip():
        raise OwnerError("Give a link or some words")
    typed = Typed(options.text.strip(), workspace.now())
    settings, research = load_inbox_settings(), load_research_settings()
    Handler(workspace, typed, workspace.speech(), settings, research, tell=False).run()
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
        # Another folder that the owner named is theirs to arrange.
        for shelf in ("", *(f"/{name}" for name in SHELVES.values())):
            place = f"{DROP_FOLDER}{shelf}"
            show_private(f"{place}: https://drive.google.com/drive/folders/{store.folder(place)}")
    return 0


def run_media(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    settle = timedelta(minutes=load_inbox_settings().settle_minutes)
    items = [item for item in workspace.open_inbox().items() if item.kind in MEDIA]
    arrived = [item for item in items if has_arrived(item, workspace.now(), settle)]
    register(workspace, arrived)
    media = all_media(workspace)
    waiting = [handled for handled in media if handled.state is State.WAITING_FOR_VIDEO]
    if shown := [described(handled) for handled in (waiting if options.awaiting else media)]:
        show_private("\n".join(shown))
    log(
        Event.INBOX,
        recordings=sum(handled.item.kind is Kind.CLIP for handled in media),
        awaiting_editing=len(waiting),
        pictures=sum(handled.item.kind is Kind.PICTURE for handled in media),
        still_arriving=len(items) - len(arrived),
    )
    return 0


def run_add(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    for file in options.files:
        if not file.expanduser().is_file():
            raise OwnerError("One of those files doesn't exist. Nothing was added")
        if kind_of(file.name) not in MEDIA:
            raise OwnerError("Only recordings and pictures. For words, use `saket inbox draft`")
    for file in options.files:
        handled, new = add_file(workspace, file.expanduser())
        show_private(described(handled))
        log(Event.INBOX, name=PublicId(handled.id), new=new)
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
