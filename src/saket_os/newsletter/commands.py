"""`saket newsletter …`"""

import argparse
from pathlib import Path

from saket_os.drafts.writing import PLACEHOLDER
from saket_os.errors import OwnerError
from saket_os.feedback import asked_for
from saket_os.newsletter.desk import Desk, folder
from saket_os.newsletter.issue import desk_for, write_issue
from saket_os.newsletter.master import PERSPECTIVE, heading_of
from saket_os.newsletter.to_drive import newsletter_to_drive
from saket_os.options import add_mode
from saket_os.providers import ProviderError
from saket_os.research.ledger import chosen_batch, home
from saket_os.safe_log import Event, PublicId, log, log_error, show_private
from saket_os.settings import RunMode
from saket_os.visuals.book import Made
from saket_os.visuals.commands import studio_for
from saket_os.visuals.plan import Kind, Size
from saket_os.workspace import Workspace, open_workspace

# A diagram runs down the page, so that its words stay large enough in an email.
SIZES = {Kind.CHART: Size.WIDE, Kind.DIAGRAM: Size.SQUARE}
PICTURES = [Kind.COVER, Kind.DIAGRAM, Kind.CHART, Kind.COMPARISON, Kind.INFOGRAPHIC]


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    newsletter = commands.add_parser("newsletter", help="the weekly newsletter for every place")
    actions = newsletter.add_subparsers(required=True)

    def action(name: str, text: str, run: object) -> argparse.ArgumentParser:
        command = actions.add_parser(name, help=text)
        add_mode(command)
        command.add_argument("--edition", help="its name. The one that counts if left out")
        command.set_defaults(run=run)
        return command

    make = action("make", "write it, draw its pictures and pack it for each place", run_make)
    make.add_argument("--no-pictures", action="store_true", help="only the words")
    take = action("take", "put what you think in it, from your words or my-take.md", run_take)
    take.add_argument("words", nargs="?", default="")
    take.add_argument("--on", default=PERSPECTIVE, metavar="PART", help="such as story-2")
    take.add_argument("--exact", action="store_true", help="use the words exactly as they are")
    source = take.add_mutually_exclusive_group()
    source.add_argument("--file", type=Path, help="a text file with your words")
    source.add_argument("--from-inbox", metavar="ITEM", help="a note, such as inbox-2026-12-28-…")
    revise = action("revise", "change one part, as you ask in plain words", run_revise)
    revise.add_argument("part")
    revise.add_argument("request")
    draw = action("illustrate", "draw a picture for one part", run_illustrate)
    draw.add_argument("part")
    draw.add_argument("kind", type=Kind, choices=PICTURES)
    draw.add_argument("--shows", default="", help="what it should show")
    action("pack", "make the files again after you changed newsletter.md", run_pack)
    action("show", "list its parts, and where the files are", run_show)
    drive = actions.add_parser(
        "to-drive", help="copy a practice newsletter and its pictures to Drive"
    )
    drive.add_argument("edition", help="the practice edition's name, such as 2026-12-28")
    drive.set_defaults(run=run_to_drive)


def _desk(options: argparse.Namespace) -> tuple[Workspace, Desk]:
    workspace = open_workspace(options.mode)
    return workspace, desk_for(workspace, chosen_batch(workspace, options.edition))


def _draw(workspace: Workspace, desk: Desk, part: str, kind: Kind, shows: str) -> None:
    def draws(kind: Kind, subject: str) -> Made:
        studio = studio_for(workspace, desk.batch, desk.writer.material)
        return studio.make(kind, SIZES.get(kind), subject, "newsletter")

    desk.illustrate(part, kind, shows, draws)


def _done(workspace: Workspace, desk: Desk, request: str = "", missing: int = 0) -> int:
    edited = desk.edited_since()
    before = len(desk.record.versions)
    packed = desk.pack(request)
    open_places = sum(bool(PLACEHOLDER.search(text)) for text in desk.parts().values())
    log(
        Event.NEWSLETTER,
        edition=PublicId(desk.batch),
        version=packed.number,
        pictures=sum(name.endswith(".png") for name in packed.files),
        pictures_missing=missing,
        paragraphs_dropped=desk.writer.dropped,
        waiting_for_your_words=open_places,
    )
    for part in desk.left_alone:
        show_private(f"You changed {part} by hand, so your new words aren't in it. Use `revise`")
    if edited and len(desk.record.versions) > before:
        show_private(f"Your changes in {', '.join(edited)} stay there. Edit newsletter.md instead")
    for part in desk.outdated():
        show_private(f"A fact in {part} was corrected. Revise that part")
    show_private(f"Open it: {workspace.store.link(f'{desk.home}/v{packed.number}')}")
    return 0


def run_make(options: argparse.Namespace) -> int:
    workspace, desk = _desk(options)
    write_issue(workspace, desk)
    missing = 0
    for part, kind, shows in [] if options.no_pictures else desk.wanted_pictures():
        try:
            _draw(workspace, desk, part, kind, shows)
        except (OwnerError, ProviderError) as error:  # the words are worth having without it
            log_error(error)
            missing += 1
    return _done(workspace, desk, missing=missing)


def run_take(options: argparse.Namespace) -> int:
    workspace, desk = _desk(options)
    words = options.words
    if options.file:
        if not options.file.is_file():
            raise OwnerError("That file doesn't exist")
        words = options.file.read_text()
    elif options.from_inbox:
        chosen_batch(workspace, options.from_inbox)
        content = workspace.store.read(f"{home(options.from_inbox)}/original.txt")
        if content is None or not options.from_inbox.startswith("inbox-"):
            raise OwnerError("There is no inbox item with that name")
        words = content.decode()
    if words.strip():
        desk.say(words, options.on, options.exact)
    if not desk.use_takes() and not desk.left_alone:
        raise OwnerError("There is nothing new in my-take.md")
    return _done(workspace, desk, words)


def run_revise(options: argparse.Namespace) -> int:
    workspace, desk = _desk(options)
    desk.revise(options.part, options.request)
    before = desk.record.versions[-1].number if desk.record.versions else 1
    piece = f"newsletter {options.part}"
    asked_for(workspace.store, workspace.now(), desk.batch, piece, before, options.request)
    return _done(workspace, desk, options.request)


def run_illustrate(options: argparse.Namespace) -> int:
    workspace, desk = _desk(options)
    _draw(workspace, desk, options.part, options.kind, options.shows)
    return _done(workspace, desk, options.shows)


def run_pack(options: argparse.Namespace) -> int:
    return _done(*_desk(options))


def run_to_drive(options: argparse.Namespace) -> int:
    practice = open_workspace(RunMode.DRY_RUN).store
    workspace = open_workspace(RunMode.PRODUCTION)
    edition = newsletter_to_drive(practice, workspace, options.edition)
    log(Event.NEWSLETTER, edition=PublicId(edition), in_drive=True)
    show_private(f"Open it: {workspace.store.link(folder(edition))}")
    return 0


def run_show(options: argparse.Namespace) -> int:
    workspace, desk = _desk(options)
    lines = [f"{name}: {heading_of(text)}".rstrip(": ") for name, text in desk.parts().items()]
    place = workspace.store.link(folder(desk.batch))
    lines += ["", f"To edit: newsletter.md and my-take.md in {place}"]
    if desk.record.versions:
        lines.append(f"Finished: v{desk.record.versions[-1].number} in the same folder")
    show_private("\n".join(lines))
    return 0
