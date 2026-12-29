"""`saket visuals …`"""

import argparse
from pathlib import Path

from saket_os.drafts.book import load_book, read_text
from saket_os.drafts.commands import edition_ideas
from saket_os.errors import OwnerError
from saket_os.evidence import SourceKind
from saket_os.options import add_mode
from saket_os.research.answers import Language
from saket_os.research.ledger import batch_material, chosen_batch
from saket_os.safe_log import Event, PublicId, log, show_private
from saket_os.settings import Job, RunMode, load_provider_settings
from saket_os.visuals.book import (
    Made,
    is_outdated,
    load_shelf,
    place_of,
    version_place,
)
from saket_os.visuals.making import Studio, words_on
from saket_os.visuals.pictures import rights, taken_in
from saket_os.visuals.plan import Kind, Origin, Size, Visual
from saket_os.visuals.settings import load_visual_settings
from saket_os.workspace import Workspace, open_workspace


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    visuals = commands.add_parser("visuals", help="carousels, diagrams, charts and covers")
    actions = visuals.add_subparsers(required=True)

    def action(name: str, text: str, run: object, visual: bool = True) -> argparse.ArgumentParser:
        command = actions.add_parser(name, help=text)
        add_mode(command)
        command.add_argument(
            "--edition", help="its date, or an inbox item's name. The newest edition if left out"
        )
        if visual:
            command.add_argument("visual", help="its name, such as carousel-1")
        command.set_defaults(run=run)
        return command

    make = action("make", "make one, from a draft, an idea or your own words", run_make, False)
    make.add_argument("kind", type=Kind, choices=list(Kind))
    subject = make.add_mutually_exclusive_group(required=True)
    subject.add_argument("--draft", help="such as linkedin-2")
    subject.add_argument("--idea", type=int, help="its place in ideas.json, starting at 1")
    subject.add_argument("--about", help="what it should show, in plain words")
    make.add_argument("--size", type=Size, choices=list(Size), help="the usual one if left out")
    make.add_argument("--language", type=Language, choices=list(Language), default=Language.ENGLISH)
    revise = action("revise", "make a new version, as you ask in plain words", run_revise)
    revise.add_argument("request")
    revise.add_argument("--page", type=int, help="change only this page")
    action("render", "draw it again after you changed its visual.json", run_render)
    picture = action("picture", "put a photo or an illustration on its cover", run_picture)
    picture.add_argument("file", type=Path)
    picture.add_argument("--origin", type=Origin, choices=list(Origin), required=True)
    picture.add_argument("--credit", default="", help="shown on the page")
    picture.add_argument("--source-url", default="")
    picture.add_argument("--licence", default="", help='such as "CC BY 4.0"')
    picture.add_argument("--made-with", default="", help="for an AI picture")
    action("list", "show every visual and whether its facts still hold", run_list, False)
    action("show", "print its words, and where its files are", run_show)


def studio_for(workspace: Workspace, batch: str) -> Studio:
    material = batch_material(workspace.store, batch)
    own = [
        claim.quote
        for claim in material.claims.values()
        if material.sources[claim.source_id].kind is SourceKind.OWNER
    ]
    offline = workspace.mode is RunMode.OFFLINE
    chosen = load_provider_settings().for_job(Job.DESIGN)
    return Studio(
        workspace.store,
        load_visual_settings(),
        material,
        batch,
        workspace.printer,
        lambda: workspace.provider(Job.DESIGN),
        "made-up answers" if offline else chosen.provider.value,
        workspace.now,
        "\n".join(own),
    )


def _done(workspace: Workspace, studio: Studio, made: Made) -> int:
    log(
        Event.VISUAL,
        edition=PublicId(studio.batch),
        name=PublicId(made.id),
        version=made.latest.number,
        pages=sum(name.endswith(".png") for name in made.latest.files),
        pages_left_out=studio.left_out,
        pages_crowded=len(studio.crowded),
    )
    for page, texts in studio.crowded.items():
        show_private(f"Page {page} is too full. Shorten: {'; '.join(texts)}")
    place = version_place(studio.batch, made.id, made.latest.number)
    show_private(f"Open it: {workspace.store.link(place)}")
    return 0


def run_make(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    batch = chosen_batch(workspace, options.edition)
    studio = studio_for(workspace, batch)
    draft = ""
    if options.draft:
        book = load_book(workspace.store, batch)
        subject, draft = read_text(workspace.store, book, book.find(options.draft)), options.draft
    elif options.idea is not None:
        ideas = edition_ideas(workspace, batch).ideas
        if not 1 <= options.idea <= len(ideas):
            raise OwnerError(f"The edition has {len(ideas)} ideas. Choose one by its number")
        subject = ideas[options.idea - 1].model_dump_json()
    else:
        subject = options.about.strip()
        studio.own_words += f"\n{subject}"
    if not subject.strip():
        raise OwnerError("Say what it should show")
    made = studio.make(options.kind, options.size, subject, draft, options.language)
    return _done(workspace, studio, made)


def _studio(options: argparse.Namespace) -> tuple[Workspace, Studio]:
    workspace = open_workspace(options.mode)
    return workspace, studio_for(workspace, chosen_batch(workspace, options.edition))


def run_revise(options: argparse.Namespace) -> int:
    workspace, studio = _studio(options)
    if not options.request.strip():
        raise OwnerError("Say what to change")
    return _done(workspace, studio, studio.revise(options.visual, options.request, options.page))


def run_render(options: argparse.Namespace) -> int:
    workspace, studio = _studio(options)
    return _done(workspace, studio, studio.render(options.visual))


def run_picture(options: argparse.Namespace) -> int:
    allowed = rights(
        options.origin, options.credit, options.source_url, options.licence, options.made_with
    )
    if not options.file.is_file():
        raise OwnerError("That file doesn't exist")
    workspace, studio = _studio(options)
    content = taken_in(options.file.read_bytes())
    return _done(workspace, studio, studio.place_picture(options.visual, content, allowed))


def run_list(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    batch = chosen_batch(workspace, options.edition)
    claims = dict(batch_material(workspace.store, batch).claims)
    for made in load_shelf(workspace.store, batch).visuals:
        log(
            Event.VISUAL,
            name=PublicId(made.id),
            version=made.latest.number,
            size=made.size,
            outdated=is_outdated(made, claims),
        )
    return 0


def run_show(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    batch = chosen_batch(workspace, options.edition)
    made = load_shelf(workspace.store, batch).find(options.visual)
    place = version_place(batch, made.id, made.latest.number)
    visual = Visual.model_validate_json(workspace.store.read(f"{place}/visual.json") or b"")
    lines = [f"{visual.title} ({made.id}, version {made.latest.number})"]
    for number, page in enumerate(visual.pages, start=1):
        lines += ["", f"Page {number}, {page.layout.value}", words_on(page).strip()]
    lines += [
        "",
        f"Finished files: {workspace.store.link(place)}",
        f"To edit: visual.json in {workspace.store.link(place_of(batch, made.id))}",
    ]
    show_private("\n".join(lines))
    return 0
