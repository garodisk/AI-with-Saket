"""`saket visuals …`"""

import argparse
from pathlib import Path

from saket_os.drafts.book import load_book, read_text
from saket_os.drafts.from_edition import UNUSABLE_IDEA, chosen_idea
from saket_os.errors import OwnerError
from saket_os.evidence import SourceKind
from saket_os.feedback import asked_for
from saket_os.inbox.library import brought_here, mark_used, named
from saket_os.options import add_mode
from saket_os.research.answers import Audience, CarouselIdea, Language
from saket_os.research.ledger import batch_material, chosen_batch, rests_on, usable_claims
from saket_os.research.writing import Material
from saket_os.safe_log import Event, PublicId, log, show_private
from saket_os.settings import Job, RunMode, load_provider_settings
from saket_os.visuals.book import (
    EDITABLE,
    Made,
    is_outdated,
    load_shelf,
    needs_a_yes,
    place_of,
    version_place,
)
from saket_os.visuals.ideas import find_ideas, ideas_as_text, load_ideas, written
from saket_os.visuals.making import words_on
from saket_os.visuals.pictures import rights, taken_in
from saket_os.visuals.plan import Arc, Kind, Origin, Size, Story, Visual
from saket_os.visuals.settings import load_visual_settings
from saket_os.visuals.story import StoryStudio
from saket_os.visuals.to_drive import copy_visuals, same_edition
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
    subject.add_argument("--carousel", type=int, help="for a story: its place in `visuals ideas`")
    subject.add_argument("--about", help="what it should show, in plain words")
    make.add_argument("--size", type=Size, choices=list(Size), help="the usual one if left out")
    make.add_argument("--language", type=Language, choices=list(Language))
    make.add_argument("--look", help="for a story, such as warm. See config/visuals.toml")
    make.add_argument("--slides", type=int, help="for a story, 4 to 12")
    make.add_argument("--arc", type=Arc, choices=list(Arc), help="for a story")
    make.add_argument("--audience", type=Audience, choices=list(Audience))
    ideas = action("ideas", "show the week's best stories for carousels", run_ideas, False)
    ideas.add_argument("--again", action="store_true", help="find new ones in the same research")
    drive = actions.add_parser("to-drive", help="copy practice visuals to Drive")
    drive.add_argument("edition", help="the practice edition, such as 2026-12-28-r2")
    drive.add_argument("visuals", nargs="*", help="such as story-1. All of them if left out")
    drive.set_defaults(run=run_to_drive)
    revise = action("revise", "make a new version, as you ask in plain words", run_revise)
    revise.add_argument("request")
    revise.add_argument("--page", type=int, help="change only this page")
    action("draw", "draw a story, after the owner confirmed its words", run_draw)
    action("render", "draw it again after you changed its visual.json", run_render)
    reword = action("reword", "other openings, caption or hashtags for a story", run_reword)
    reword.add_argument("request")
    hook = action("hook", "open a story with one of its other openings", run_hook)
    hook.add_argument("number", type=int, help="its place in storyboard.md, starting at 1")
    look = action("look", "other colours for a story. The words and pictures stay", run_look)
    look.add_argument("look", nargs="?", default="", help="such as warm")
    look.add_argument("--tone", default="", help="one background, such as cream")
    look.add_argument("--page", type=int, help="only this slide, with --tone")
    adapt = action("adapt", "the same story as a new one, for other readers", run_adapt)
    adapt.add_argument("--language", type=Language, choices=list(Language))
    adapt.add_argument("--for", dest="place", choices=["linkedin"])
    adapt.add_argument("--look", default="")
    picture = action("picture", "put a photo on its cover, or on a story's slide", run_picture)
    picture.add_argument("file", help="a file, or the name of a picture in the inbox")
    picture.add_argument("--page", type=int, help="the slide of a story")
    picture.add_argument("--origin", type=Origin, choices=list(Origin), required=True)
    picture.add_argument("--credit", default="", help="shown on the page")
    picture.add_argument("--source-url", default="")
    picture.add_argument("--licence", default="", help='such as "CC BY 4.0"')
    picture.add_argument("--made-with", default="", help="for an AI picture")
    action("list", "show every visual and whether its facts still hold", run_list, False)
    action("show", "print its words, and where its files are", run_show)


def studio_for(workspace: Workspace, batch: str, material: Material | None = None) -> StoryStudio:
    """`material` is for a place that may use less than everything the edition found."""
    material = material or batch_material(workspace.store, batch)
    own = [
        claim.quote
        for claim in material.claims.values()
        if material.sources[claim.source_id].kind is SourceKind.OWNER
    ]
    offline = workspace.mode is RunMode.OFFLINE
    chosen = load_provider_settings().for_job(Job.DESIGN)
    return StoryStudio(
        workspace.store,
        load_visual_settings(),
        material,
        batch,
        workspace.printer,
        lambda: workspace.provider(Job.DESIGN),
        "made-up answers" if offline else chosen.provider.value,
        workspace.now,
        "\n".join(own),
        lambda: workspace.meter.lines,
    )


def _done(workspace: Workspace, studio: StoryStudio, made: Made) -> int:
    log(
        Event.VISUAL,
        edition=PublicId(studio.batch),
        name=PublicId(made.id),
        version=made.latest.number,
        drawn=made.latest.drawn,
        pages=sum(name.endswith(".png") for name in made.latest.files),
        pages_left_out=studio.left_out,
        pages_crowded=len(studio.crowded),
    )
    for page, texts in studio.crowded.items():
        show_private(f"Page {page} is too full. Shorten: {'; '.join(texts)}")
    for page in studio.without_photo:
        show_private(f"The photo of slide {page} has no place any more. Earlier versions keep it")
    place = version_place(studio.batch, made.id, made.latest.number)
    if made.kind is Kind.STORY and not made.latest.drawn:
        show_private((workspace.store.read(f"{place}/storyboard.md") or b"").decode())
        show_private(f"Nothing is drawn yet. {needs_a_yes(made)}")
    elif made.kind is Kind.STORY:
        for doubt in _story(workspace, place).to_check:
            show_private(f"Check before you approve. {doubt}")
    show_private(f"Open it: {workspace.store.link(place)}")
    return 0


def _story(workspace: Workspace, place: str) -> Story:
    visual = Visual.model_validate_json(workspace.store.read(f"{place}/{EDITABLE}") or b"")
    if visual.story is None:
        raise OwnerError("That isn't a storytelling carousel")
    return visual.story


def _carousel_idea(workspace: Workspace, batch: str, number: int) -> CarouselIdea:
    found = load_ideas(workspace.store, batch)
    if found is None:
        raise OwnerError("There are no carousel ideas yet. Run `saket visuals ideas` first")
    if not 1 <= number <= len(found.ideas):
        raise OwnerError(f"There are {len(found.ideas)} carousel ideas. Choose one by its number")
    idea = found.ideas[number - 1]
    usable = usable_claims(workspace, batch, written(workspace.store, batch))
    if not rests_on(idea.claim_ids, usable):
        raise OwnerError(f"{UNUSABLE_IDEA}, or find new ones: `saket visuals ideas --again`")
    return idea


def run_ideas(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    batch = chosen_batch(workspace, options.edition)
    found = load_ideas(workspace.store, batch)
    if found is None or options.again:
        found = find_ideas(workspace, batch)
    log(Event.VISUAL, edition=PublicId(batch), carousel_ideas=len(found.ideas))
    show_private(ideas_as_text(workspace.store, batch))
    return 0


def run_to_drive(options: argparse.Namespace) -> int:
    practice = open_workspace(RunMode.DRY_RUN).store
    workspace = open_workspace(RunMode.PRODUCTION)
    edition = same_edition(practice, workspace, options.edition)
    copy_visuals(practice, workspace.store, options.edition, edition, options.visuals)
    shelf = load_shelf(workspace.store, edition)
    names = options.visuals or [made.id for made in shelf.visuals]
    log(Event.VISUAL, edition=PublicId(edition), in_drive=len(names))
    for name in names:
        place = version_place(edition, name, shelf.find(name).latest.number)
        show_private(f"{name}: {workspace.store.link(place)}")
    return 0


def run_make(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    batch = chosen_batch(workspace, options.edition)
    studio = studio_for(workspace, batch)
    draft, idea = "", None
    if options.draft:
        book = load_book(workspace.store, batch)
        subject, draft = read_text(workspace.store, book, book.find(options.draft)), options.draft
    elif options.idea is not None:
        subject = chosen_idea(workspace, batch, options.idea).model_dump_json()
    elif options.carousel is not None:
        idea = _carousel_idea(workspace, batch, options.carousel)
        subject = idea.model_dump_json(exclude={"ask_owner"})
    else:
        subject = options.about.strip()
        studio.own_words += f"\n{subject}"
    if not subject.strip():
        raise OwnerError("Say what it should show")
    if options.kind is not Kind.STORY:
        if options.look or options.slides or options.arc:
            raise OwnerError("--look, --slides and --arc are for a story")
        language = options.language or Language.ENGLISH
        made = studio.make(options.kind, options.size, subject, draft, language)
        return _done(workspace, studio, made)
    if options.size not in (None, Size.PORTRAIT):
        raise OwnerError("A story is always upright")
    look = options.look or (idea.look if idea else next(iter(studio.settings.looks)))
    slides = options.slides or (idea.slides if idea else studio.settings.story.usual_slides)
    language = options.language or (idea.language if idea else Language.ENGLISH)
    audience = options.audience or (idea.audience if idea else Audience.GENERAL)
    arc = options.arc or (idea.arc if idea else None)
    exactly = options.slides is not None
    made = studio.tell(subject, look, slides, audience, language, arc, draft, exactly)
    return _done(workspace, studio, made)


def _studio(options: argparse.Namespace) -> tuple[Workspace, StoryStudio]:
    workspace = open_workspace(options.mode)
    return workspace, studio_for(workspace, chosen_batch(workspace, options.edition))


def run_revise(options: argparse.Namespace) -> int:
    workspace, studio = _studio(options)
    if not options.request.strip():
        raise OwnerError("Say what to change")
    before = studio.shelf.find(options.visual).latest.number
    made = studio.revise(options.visual, options.request, options.page)
    asked = f"page {options.page}: {options.request}" if options.page else options.request
    asked_for(workspace.store, workspace.now(), studio.batch, made.id, before, asked)
    return _done(workspace, studio, made)


def run_draw(options: argparse.Namespace) -> int:
    workspace, studio = _studio(options)
    return _done(workspace, studio, studio.draw(options.visual))


def run_render(options: argparse.Namespace) -> int:
    workspace, studio = _studio(options)
    return _done(workspace, studio, studio.render(options.visual))


def run_picture(options: argparse.Namespace) -> int:
    allowed = rights(
        options.origin, options.credit, options.source_url, options.licence, options.made_with
    )
    workspace, studio = _studio(options)
    file, item = Path(options.file), None
    if not file.is_file():
        item = named(workspace, options.file)
        file = brought_here(workspace, item)
    content = taken_in(file.read_bytes())
    if studio.shelf.find(options.visual).kind is Kind.STORY:
        if options.page is None:
            raise OwnerError("Say which slide it goes on, with --page")
        made = studio.place_photo(options.visual, options.page, content, allowed)
    else:
        made = studio.place_picture(options.visual, content, allowed)
    if item:
        mark_used(workspace, [item.id], f"{studio.batch}/{made.id}")
    return _done(workspace, studio, made)


def run_reword(options: argparse.Namespace) -> int:
    workspace, studio = _studio(options)
    if not options.request.strip():
        raise OwnerError("Say what to change")
    before = studio.shelf.find(options.visual).latest.number
    made = studio.reword_around(options.visual, options.request)
    asked_for(workspace.store, workspace.now(), studio.batch, made.id, before, options.request)
    place = version_place(studio.batch, made.id, made.latest.number)
    for number, hook in enumerate(_story(workspace, place).hooks, start=1):
        show_private(f"{number}. {hook}")
    return _done(workspace, studio, made)


def run_hook(options: argparse.Namespace) -> int:
    workspace, studio = _studio(options)
    return _done(workspace, studio, studio.use_hook(options.visual, options.number))


def run_look(options: argparse.Namespace) -> int:
    if not options.look and not options.tone:
        raise OwnerError("Say which look or --tone")
    if options.page and not options.tone:
        raise OwnerError("One slide can have another --tone, but not another look")
    workspace, studio = _studio(options)
    made = studio.use_look(options.visual, options.look, options.page, options.tone)
    return _done(workspace, studio, made)


def run_adapt(options: argparse.Namespace) -> int:
    workspace, studio = _studio(options)
    linkedin = options.place == "linkedin"
    made = studio.adapt(options.visual, options.language, linkedin, options.look)
    return _done(workspace, studio, made)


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
            drawn=made.latest.drawn,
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
