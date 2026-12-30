"""`saket video …`"""

import argparse
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from saket_os.drafts.book import Kind, State, load_book, read_text, state_of
from saket_os.drafts.writing import PLACEHOLDER
from saket_os.editions import NEW_YORK
from saket_os.errors import OwnerError
from saket_os.feedback import asked_for
from saket_os.inbox.folder import file_checksum
from saket_os.inbox.library import NEEDS_CONVERTING, brought_here, mark_used, named
from saket_os.made_up.media import made_up_recording
from saket_os.options import add_mode
from saket_os.research.ledger import batch_material, chosen_batch
from saket_os.safe_log import Event, OwnersName, PublicId, log, show_private
from saket_os.settings import Job, RunMode
from saket_os.speech import Word
from saket_os.store import save
from saket_os.video.avatar import CHOICE, Choice, Orders, estimate, with_choice
from saket_os.video.changes import ChangeError, ask_for_changes
from saket_os.video.deliver import (
    REVIEW,
    all_names,
    bring_file,
    bring_master,
    bring_originals,
    deliver,
    drive_copy,
    home,
    opened,
    place_of,
)
from saket_os.video.ffmpeg import look_at, sound_of
from saket_os.video.plan import caption_words, first_version, length_cuts
from saket_os.video.project import (
    FOLDER,
    Basis,
    Media,
    Project,
    Span,
    Version,
    project_path,
    save_project,
)
from saket_os.video.render import Render
from saket_os.video.settings import Through, VideoSettings, load_video_settings
from saket_os.video.takes import (
    Recording,
    Strip,
    choose_takes,
    cut_into_strips,
    cuts_for,
    ended,
    put_together,
    story_order,
)
from saket_os.visuals.book import (
    EDITABLE,
    is_outdated,
    load_shelf,
    needs_a_yes,
    version_place,
)
from saket_os.visuals.pictures import rights, taken_in
from saket_os.visuals.plan import Kind as VisualKind
from saket_os.visuals.plan import Layout, Origin, Picture, Visual
from saket_os.workspace import Workspace, open_workspace


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    video = commands.add_parser("video", help="edit a recording or an avatar into a short video")
    actions = video.add_subparsers(required=True)

    def action(name: str, text: str, run: object) -> argparse.ArgumentParser:
        command = actions.add_parser(name, help=text)
        add_mode(command)
        command.set_defaults(run=run)
        return command

    new = action("new", "make a first cut of one or more recordings", run_new)
    new.add_argument("recordings", nargs="*", help="files, or names from `saket inbox media`")
    new.add_argument("--name", help="a short name in small letters, such as wrong-plan")
    new.add_argument("--plain", action="store_true", help="no model: fillers, pauses and captions")
    new.add_argument("--seconds", type=int, help="about how long it should be")
    add = action("add", "add a picture or clip that a version can show", run_add)
    add.add_argument("project")
    add.add_argument("file", help="a file, a name from `saket inbox media`, or a visual")
    add.add_argument("--page", type=int, default=1, help="of a visual such as chart-1")
    add.add_argument("--edition", help="the visual's, if it isn't the newest")
    add.add_argument("--name", help="what to call it. The file's own name if left out")
    add.add_argument("--origin", type=Origin, choices=list(Origin), default=Origin.OWN)
    add.add_argument("--credit", default="", help="who made it, if it wasn't you")
    add.add_argument("--licence", default="", help="such as CC BY 4.0")
    add.add_argument("--source-url", default="", help="the page it comes from")
    add.add_argument("--made-with", default="", help="the model, for an AI picture or clip")
    revise = action("revise", "make a new version, as you ask in plain words", run_revise)
    revise.add_argument("project")
    revise.add_argument("request", nargs="?", default="")
    revise.add_argument("--seconds", type=int, help="about how long it should be")
    revise.add_argument("--from", dest="start", type=int, help="the version to start from")
    render = action("render", "make a version's files again, such as after editing it", run_render)
    render.add_argument("project")
    render.add_argument("--version", type=int)
    copy = action("deliver", "copy a project and its finished versions to Drive", run_deliver)
    copy.add_argument("project")
    action("list", "show every project", run_list)
    show = action("show", "print what a version cuts, shows and changes", run_show)
    show.add_argument("project")
    show.add_argument("--version", type=int)
    avatar = action("avatar", "make an AI avatar say an approved script", run_avatar)
    avatar.add_argument("draft", nargs="?", help="a script, such as script-1")
    avatar.add_argument("--edition", help="its date, or an inbox item's name")
    avatar.add_argument("--approve-usd", type=float, help="allow this one video up to this price")
    avatar.add_argument("--approve-credits", type=float, help="the same, in your plan's credits")
    avatar.add_argument("--choices", action="store_true", help="list the avatars and voices")
    avatar.add_argument("--choose", nargs=2, metavar=("AVATAR", "VOICE"), help="use these two")


VISUAL = re.compile(rf"(?:{'|'.join(VisualKind)})-\d+")


@dataclass(frozen=True)
class Chosen:
    path: Path
    inbox: str = ""  # its name there
    rights: Picture | None = None  # of the photo in a visual
    basis: Basis | None = None


def media_from(
    path: Path,
    name: str,
    made_with_ai: bool = False,
    inbox: str = "",
    allowed: Picture | None = None,
) -> Media:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise OwnerError("That file doesn't exist")
    about = look_at(path)
    return Media(
        name=name,
        path=str(path),
        checksum=file_checksum(path),
        seconds=about.seconds,
        width=about.width,
        height=about.height,
        sound=about.sound,
        hdr=about.hdr,
        made_with_ai=made_with_ai,
        rights=allowed,
        inbox=inbox,
    )


def render(
    workspace: Workspace, project: Project, version: Version, settings: VideoSettings
) -> None:
    shown = {insert.media for insert in version.inserts if insert.media}
    bring_originals(workspace, project, {project.source, *shown})
    maker = Render(project, version, settings, home(workspace, project.name))
    bring_master(workspace, project, maker.recipe)
    version.rendered = maker.make()
    if not version.used:
        version.used = [line.model_copy(deep=True) for line in workspace.meter.lines]
    save_project(workspace.local, project)
    _announce(workspace, project, version)
    if workspace.mode is RunMode.PRODUCTION:
        _deliver(workspace, project)


def _deliver(workspace: Workspace, project: Project) -> None:
    newest = deliver(workspace, project).latest
    log(Event.VIDEO, project=OwnersName(project.name), delivered=newest)
    show_private(workspace.store.link(f"{place_of(project.name)}/v{newest}"))


def _announce(workspace: Workspace, project: Project, version: Version) -> None:
    log(
        Event.VIDEO,
        project=OwnersName(project.name),
        version=version.number,
        seconds=version.rendered.seconds if version.rendered else 0,
        cuts=len(version.cuts),
        pictures=len(version.inserts),
    )
    if version.rendered:
        show_private(str((home(workspace, project.name) / f"v{version.number}").resolve()))


def new_project(
    workspace: Workspace,
    source: Media,
    name: str,
    settings: VideoSettings,
    plain: bool = False,
    more: Sequence[Media] = (),
    seconds: int | None = None,
) -> Project:
    """`more` are further recordings: other takes, or other parts, in the order they were made."""
    if workspace.local.read(project_path(name)) or workspace.store.read(drive_copy(name)):
        raise OwnerError("There is already a project with that name. Choose another with --name")
    if any(media.seconds <= 0 for media in (source, *more)):
        raise OwnerError("This isn't a video")
    if plain and seconds:
        raise OwnerError("Choosing what to leave out needs a model. Leave out --plain")
    provider = None if plain else workspace.provider(Job.EDIT)
    recordings, languages = [], {}
    for media in (source, *more):
        language, words = _heard(workspace, media)
        recordings.append(Recording(media, ended(words) if more else words))
        languages[language] = languages.get(language, 0) + len(words)
    spoken = [recording for recording in recordings if recording.words]
    silent = [r.media for r in recordings if not r.words] if spoken else []  # to show, not to join
    recordings = spoken or recordings

    words = [word for recording in recordings for word in recording.words]
    takes, remarks = [], []
    if provider and words and settings.cut.best_takes:
        takes, remarks = choose_takes(provider, words, settings.cut)
    order = story_order(words, takes)
    moved = [block.first for block in order] != sorted(block.first for block in order)
    film, originals = recordings[0].media, []
    if len(recordings) > 1 or moved:
        originals = [recording.media for recording in recordings]
        film, words = _joined(workspace, recordings, order, name, settings)
    remarks += [f"{media.name} has no speech. It can be shown over the others" for media in silent]
    project = Project(
        name=name,
        source=film.name,
        language=max(languages, key=lambda language: languages[language]),
        media=[film, *silent],
        recordings=originals,
        words=words,
        captions=caption_words(words, settings.captions.spelling, provider),
    )
    cuts = cuts_for(takes, order)
    first = first_version(project, settings, provider, workspace.now(), cuts, seconds)
    first.changes = [*remarks, *first.changes]
    project.versions.append(first)
    save_project(workspace.local, project)
    return project


def _heard(workspace: Workspace, media: Media) -> tuple[str, list[Word]]:
    if not media.sound:
        return "", []
    with tempfile.TemporaryDirectory() as folder:
        sound = Path(folder) / "recording.wav"
        sound_of(Path(media.path), sound)
        heard = workspace.speech().transcribe(sound)
    return heard.language, [word for word in heard.words if word.start < media.seconds]


def _joined(
    workspace: Workspace,
    recordings: Sequence[Recording],
    order: Sequence[Span],
    name: str,
    settings: VideoSettings,
) -> tuple[Media, list[Word]]:
    folder = home(workspace, name)
    folder.mkdir(parents=True, exist_ok=True)
    if order:
        strips, words = cut_into_strips(recordings, order, settings.frame.fps)
    else:  # nobody speaks, so there is nothing to put in order
        ends = [max(1, int(r.media.seconds * settings.frame.fps)) for r in recordings]
        strips, words = [Strip(number, 0, end) for number, end in enumerate(ends)], []
    film = folder / "recording.mp4"
    put_together([recording.media for recording in recordings], strips, settings, film)
    return media_from(film, "recording"), words


def _drawn(workspace: Workspace, options: argparse.Namespace) -> Chosen | None:
    """A page of a finished visual, if that is what the owner named."""
    if not VISUAL.fullmatch(options.file) or Path(options.file).is_file():
        return None
    batch = chosen_batch(workspace, options.edition)
    made = load_shelf(workspace.store, batch).find(options.file)
    if not made.latest.drawn:
        raise OwnerError(needs_a_yes(made))
    if is_outdated(made, dict(batch_material(workspace.store, batch).claims)):
        raise OwnerError("A fact in this visual was corrected. Revise the visual first")
    place, page = version_place(batch, made.id, made.latest.number), f"page-{options.page}.png"
    content = workspace.store.read(f"{place}/{page}")
    if content is None:
        raise OwnerError(f"{made.id} has no page {options.page}")
    file = workspace.local.root / "media" / f"{batch}-{made.id}-{made.latest.number}-{page}"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)
    visual = Visual.model_validate_json(workspace.store.read(f"{place}/{EDITABLE}") or b"")
    page = visual.pages[options.page - 1]
    picture = visual.picture if page.layout is Layout.COVER else page.picture
    basis = Basis(batch=batch, piece=made.id, claims=made.latest.claims)
    return Chosen(file, rights=picture, basis=basis)


def _chosen(workspace: Workspace, wanted: str) -> Chosen:
    """A file the owner named, here or in the inbox. Nothing else is looked at."""
    file = Path(wanted).expanduser()
    if not file.is_file() and "/" in wanted:
        raise OwnerError("That file doesn't exist")
    if not file.is_file():
        handled = named(workspace, wanted)
        return Chosen(brought_here(workspace, handled), handled.id)
    if file.suffix.lower() not in NEEDS_CONVERTING:
        return Chosen(file)
    folder = workspace.local.root / "media"
    folder.mkdir(parents=True, exist_ok=True)
    usable = folder / f"{file_checksum(file)[:12]}.jpg"
    usable.write_bytes(taken_in(file.read_bytes()))
    return Chosen(usable)


def run_new(options: argparse.Namespace) -> int:
    workspace, settings = open_workspace(options.mode), load_video_settings()
    offline = workspace.mode is RunMode.OFFLINE
    if offline and options.recordings:
        raise OwnerError("An offline run only makes up words. For a real recording, add --mode")
    if not offline and not options.recordings:
        raise OwnerError("Say which recording")
    if offline:
        made_up = workspace.local.root / FOLDER / "originals" / "made-up.mp4"
        chosen = [Chosen(made_up_recording(made_up))]
    else:
        chosen = [_chosen(workspace, wanted) for wanted in dict.fromkeys(options.recordings)]
    several = len(chosen) > 1
    media = [
        media_from(one.path, f"take {n}" if several else "recording", inbox=one.inbox)
        for n, one in enumerate(chosen, start=1)
    ]
    day = workspace.now().astimezone(NEW_YORK).date()
    name = PublicId(options.name or f"video-{day}-{media[0].checksum[:6]}")
    project = new_project(
        workspace, media[0], name, settings, options.plain, media[1:], options.seconds
    )
    mark_used(workspace, [one.inbox for one in chosen if one.inbox], name)
    render(workspace, project, project.latest, settings)
    return 0


def run_add(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    project = opened(workspace, options.project)
    allowed = rights(
        options.origin, options.credit, options.source_url, options.licence, options.made_with
    )
    chosen = _drawn(workspace, options) or _chosen(workspace, options.file)
    media = media_from(
        chosen.path,
        options.name or Path(options.file).stem,
        Origin.AI in (options.origin, chosen.rights.origin if chosen.rights else None),
        chosen.inbox,
        chosen.rights or allowed,
    ).model_copy(update={"basis": chosen.basis})
    moved = [i for i in [*project.media, *project.recordings] if i.checksum == media.checksum]
    if moved:
        moved[0].path = media.path  # the same file from a new place
        moved[0].basis = media.basis or moved[0].basis
    elif any(item.name == media.name for item in project.media):
        raise OwnerError("Another file has that name. Choose one with --name")
    else:
        project.media.append(media)
    save_project(workspace.local, project)
    if chosen.inbox:
        mark_used(workspace, [chosen.inbox], project.name)
    log(Event.VIDEO, project=OwnersName(project.name), files=len(project.media))
    if workspace.mode is RunMode.PRODUCTION and any(v.rendered for v in project.versions):
        _deliver(workspace, project)  # the next change may be asked for on another computer
    return 0


def run_revise(options: argparse.Namespace) -> int:
    workspace, settings = open_workspace(options.mode), load_video_settings()
    project = opened(workspace, options.project)
    start, left_out = project.version(options.start), ""
    if not options.request and not options.seconds:
        raise OwnerError("Say what to change")
    provider = workspace.provider(Job.EDIT)
    new = start.model_copy(deep=True, update={"changes": []})
    if options.request:
        try:
            new, left_out = ask_for_changes(provider, project, start, options.request, settings)
        except ChangeError as reason:
            show_private(f"{reason}.")
            raise OwnerError("Nothing was changed") from None
    if options.seconds:
        cuts = length_cuts(provider, project, new, options.seconds, settings)
        new.cuts += cuts
        new.changes.append(f"left out {len(cuts)} parts to make it about {options.seconds} seconds")
    asked = options.request or f"about {options.seconds} seconds"
    _numbered(project, new, start, asked, workspace.now())
    save_project(workspace.local, project)
    asked_for(workspace.store, workspace.now(), "", project.name, start.number, asked)
    show_private("\n".join(f"- {change}" for change in new.changes))
    if left_out:
        show_private(f"Left out: {left_out}")
    render(workspace, project, new, settings)
    return 0


def _numbered(project: Project, new: Version, start: Version, request: str, now: datetime) -> None:
    """Adds it as the newest version, with nothing left of the files of the one it came from."""
    new.number, new.based_on, new.request = project.latest.number + 1, start.number, request
    new.made, new.rendered, new.delivered, new.used = now, None, None, []
    project.versions.append(new)


def run_render(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    project = opened(workspace, options.project)
    version = project.version(options.version)
    if version.delivered:  # what is in Drive stays as it is
        again = version.model_copy(deep=True, update={"changes": ["made again"]})
        _numbered(project, again, version, "", workspace.now())
        version = again
    render(workspace, project, version, load_video_settings())
    return 0


def run_deliver(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    _deliver(workspace, opened(workspace, options.project))
    return 0


def run_list(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    for project in [opened(workspace, name) for name in all_names(workspace)]:
        log(
            Event.VIDEO,
            project=OwnersName(project.name),
            versions=len(project.versions),
            seconds=project.latest.rendered.seconds if project.latest.rendered else 0,
            finished=project.latest.rendered is not None,
            in_drive=project.latest.delivered is not None,
        )
    return 0


def run_show(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    project = opened(workspace, options.project)
    version = project.version(options.version)
    review = bring_file(workspace, project, version, REVIEW)
    show_private(review.read_text() if review.exists() else "This version isn't rendered yet")
    return 0


def spoken_script(text: str) -> str:
    """What the presenter says: everything after the "Say" heading."""
    _, found, said = text.partition("\n## Say\n")
    if not found or not said.strip():
        raise OwnerError('The script has no "## Say" part')
    if PLACEHOLDER.search(said):
        raise OwnerError("Fill in or delete [Your take: …] in the script first")
    return " ".join(said.split())


def run_avatar(options: argparse.Namespace) -> int:
    workspace, settings = open_workspace(options.mode), load_video_settings()
    avatars = workspace.avatars()
    if options.choices:
        show_private("\n".join([*avatars.choices(), f"Left: {avatars.balance()}"]))
        return 0
    if options.choose:
        avatar_id, voice_id = options.choose
        save(workspace.paid, CHOICE, Choice(avatar_id=avatar_id, voice_id=voice_id))
        return 0
    chosen = with_choice(workspace.paid, settings.avatar)
    approved, other = options.approve_usd, options.approve_credits
    if chosen.through is Through.PLAN:
        approved, other = other, approved
    if other is not None:
        raise OwnerError(f"Avatars are paid in {chosen.unit} now: use --approve-{chosen.unit}")
    if not options.draft:
        raise OwnerError("Say which script, such as script-1")
    batch = chosen_batch(workspace, options.edition)
    book = load_book(workspace.store, batch)
    draft = book.find(options.draft)
    if draft.kind is not Kind.VIDEO_SCRIPT:
        raise OwnerError("That draft isn't a video script")
    claims = dict(batch_material(workspace.store, batch).claims)
    if state_of(workspace.store, book, draft, claims) is State.OUTDATED:
        raise OwnerError("A fact in this script was corrected. Make the script again first")
    script = spoken_script(read_text(workspace.store, book, draft))
    orders = Orders(
        workspace.paid,
        avatars,
        chosen,
        workspace.now,
        meter=workspace.meter,
        account=workspace.account("heygen"),
    )
    if orders.find(script) is None:
        seconds, price = estimate(script, chosen)
        show_private(script)
        log(
            Event.VIDEO,
            estimated_seconds=round(seconds),
            estimate=price,
            unit=PublicId(chosen.unit),
        )
    file = orders.make(script, approved)
    source = media_from(file, "avatar", made_with_ai=True)
    source.basis = Basis(batch=batch, piece=draft.id, claims=draft.latest.claims)
    name = f"avatar-{orders.name_of(script)[:8]}"
    if name not in all_names(workspace):
        project = new_project(workspace, source, name, settings)
        render(workspace, project, project.latest, settings)
    else:
        log(Event.VIDEO, project=OwnersName(name), already_made=True)
    return 0
