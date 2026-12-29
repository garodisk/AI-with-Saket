"""`saket feedback …`"""

import argparse
from collections import Counter

from saket_os.drafts.book import FOLDER as DRAFTS
from saket_os.drafts.book import load_book
from saket_os.editions import NEW_YORK
from saket_os.errors import OwnerError
from saket_os.feedback import Said, Verdict, load_feedback, note
from saket_os.options import add_mode
from saket_os.research.ledger import chosen_batch
from saket_os.safe_log import Event, log, show_private
from saket_os.video.deliver import opened
from saket_os.visuals.book import load_shelf
from saket_os.workspace import Workspace, open_workspace


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    feedback = commands.add_parser("feedback", help="what you said about each piece")
    actions = feedback.add_subparsers(required=True)
    add = actions.add_parser("add", help="note what you think of a piece, without changing it")
    add_mode(add)
    add.add_argument("piece", help="a draft, a visual or a video project")
    add.add_argument("words", nargs="?", default="")
    opinion = add.add_mutually_exclusive_group(required=True)
    opinion.add_argument("--liked", action="store_const", dest="verdict", const=Verdict.LIKED)
    opinion.add_argument("--disliked", action="store_const", dest="verdict", const=Verdict.DISLIKED)
    add.add_argument("--edition", help="the newest if left out")
    add.add_argument("--version", type=int, help="the newest if left out")
    add.set_defaults(run=run_add)
    listed = actions.add_parser("list", help="show what you said, oldest first")
    add_mode(listed)
    listed.add_argument("piece", nargs="?", default="")
    listed.set_defaults(run=run_list)


def _found(workspace: Workspace, options: argparse.Namespace) -> tuple[str, int, str]:
    """Its batch, the version, and the file of a draft's text."""
    batch = chosen_batch(workspace, options.edition)
    drafts = {draft.id: draft for draft in load_book(workspace.store, batch).drafts}
    visuals = {made.id: made for made in load_shelf(workspace.store, batch).visuals}
    if draft := drafts.get(options.piece):
        files = {version.number: version.file for version in draft.versions}
    elif made := visuals.get(options.piece):
        files = dict.fromkeys((version.number for version in made.versions), "")
    else:
        batch = ""
        project = opened(workspace, options.piece)
        files = dict.fromkeys((version.number for version in project.versions), "")
    number = options.version or max(files)
    if number not in files:
        raise OwnerError("It has no version with that number")
    return batch, number, f"{DRAFTS}/{batch}/{files[number]}" if files[number] else ""


def run_add(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    batch, number, file = _found(workspace, options)
    liked = options.verdict is Verdict.LIKED
    note(
        workspace.store,
        Said(
            at=workspace.now(),
            batch=batch,
            piece=options.piece,
            version=number,
            verdict=options.verdict,
            words=options.words,
            file=file if liked else "",
        ),
    )
    log(Event.FEEDBACK, verdict=options.verdict, version=number)
    return 0


def run_list(options: argparse.Namespace) -> int:
    kept = load_feedback(open_workspace(options.mode).store).said
    chosen = [said for said in kept if options.piece in ("", said.piece)]
    for said in chosen:
        day = said.at.astimezone(NEW_YORK).date()
        place = f"{said.batch} {said.piece}".strip()
        show_private(f"{day}  {place} v{said.version}  {said.verdict.value}: {said.words}")
    counts = Counter(said.verdict for said in chosen)
    log(Event.FEEDBACK, **{verdict.value: counts[verdict] for verdict in Verdict})
    return 0
