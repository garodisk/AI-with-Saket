"""`saket video …`"""

import argparse
import tempfile
from collections.abc import Sequence
from pathlib import Path

from saket_os.drafts.book import Kind, State, load_book, read_text, state_of
from saket_os.drafts.writing import PLACEHOLDER
from saket_os.editions import NEW_YORK
from saket_os.errors import OwnerError
from saket_os.inbox.folder import Kind as ItemKind
from saket_os.inbox.folder import file_checksum
from saket_os.inbox.work import RECORD, find, load_log
from saket_os.inbox.work import State as ItemState
from saket_os.made_up.media import made_up_recording
from saket_os.research.commands import add_mode
from saket_os.research.ledger import INBOX, batch_material, chosen_batch
from saket_os.safe_log import Event, PublicId, log, show_private
from saket_os.settings import Job, RunMode
from saket_os.store import LocalStore, save
from saket_os.video.avatar import CHOICE, Choice, Orders, estimate, with_choice
from saket_os.video.ffmpeg import look_at, sound_of
from saket_os.video.plan import ChangeError, ask_for_changes, caption_words, first_version
from saket_os.video.project import (
    FOLDER,
    Media,
    Project,
    Version,
    load_project,
    project_path,
    save_project,
)
from saket_os.video.render import Render
from saket_os.video.settings import Through, VideoSettings, load_video_settings
from saket_os.workspace import Workspace, open_workspace


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    video = commands.add_parser("video", help="edit a recording or an avatar into a short video")
    actions = video.add_subparsers(required=True)

    def action(name: str, text: str, run: object) -> argparse.ArgumentParser:
        command = actions.add_parser(name, help=text)
        add_mode(command)
        command.set_defaults(run=run)
        return command

    new = action("new", "make a first cut of a recording", run_new)
    new.add_argument("recording", nargs="?", help="a file, or the name of a clip from the inbox")
    new.add_argument("--name", help="a short name in small letters, such as wrong-plan")
    new.add_argument("--plain", action="store_true", help="no model: fillers, pauses and captions")
    add = action("add", "add a picture or clip that a version can show", run_add)
    add.add_argument("project")
    add.add_argument("file", type=Path)
    add.add_argument("--name", help="what to call it. The file's own name if left out")
    revise = action("revise", "make a new version, as you ask in plain words", run_revise)
    revise.add_argument("project")
    revise.add_argument("request")
    revise.add_argument("--from", dest="start", type=int, help="the version to start from")
    render = action("render", "make a version's files again, such as after editing it", run_render)
    render.add_argument("project")
    render.add_argument("--version", type=int)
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


def home(workspace: Workspace, project: str) -> Path:
    return workspace.local.root / FOLDER / project


def media_from(path: Path, name: str, made_with_ai: bool = False) -> Media:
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
    )


def render(
    workspace: Workspace, project: Project, version: Version, settings: VideoSettings
) -> None:
    version.rendered = Render(project, version, settings, home(workspace, project.name)).make()
    save_project(workspace.local, project)
    _announce(workspace, project, version)


def _announce(workspace: Workspace, project: Project, version: Version) -> None:
    log(
        Event.VIDEO,
        project=PublicId(project.name),
        version=version.number,
        seconds=version.rendered.seconds if version.rendered else 0,
        cuts=len(version.cuts),
        pictures=len(version.inserts),
    )
    if version.rendered:
        show_private(str((home(workspace, project.name) / f"v{version.number}").resolve()))


def new_project(
    workspace: Workspace, source: Media, name: str, settings: VideoSettings, plain: bool = False
) -> Project:
    if workspace.local.read(project_path(name)) is not None:
        raise OwnerError("There is already a project with that name. Choose another with --name")
    if source.seconds <= 0:
        raise OwnerError("This isn't a video")
    provider = None if plain else workspace.provider(Job.WRITE)
    heard = None
    if source.sound:
        with tempfile.TemporaryDirectory() as folder:
            sound = Path(folder) / "recording.wav"
            sound_of(Path(source.path), sound)
            heard = workspace.speech().transcribe(sound)
    words = [w for w in heard.words if w.start < source.seconds] if heard else []
    project = Project(
        name=name,
        source=source.name,
        language=heard.language if heard else "",
        media=[source],
        words=words,
        captions=caption_words(words, settings.captions.spelling, provider),
    )
    project.versions.append(first_version(project, settings, provider, workspace.now()))
    save_project(workspace.local, project)
    return project


def _recording(workspace: Workspace, options: argparse.Namespace, settings: VideoSettings) -> Path:
    folder = workspace.local.root / FOLDER / "originals"
    if options.recording is None:
        if workspace.mode is not RunMode.OFFLINE:
            raise OwnerError("Say which recording")
        folder.mkdir(parents=True, exist_ok=True)
        return made_up_recording(folder / "made-up.mp4")
    if workspace.mode is RunMode.OFFLINE:
        raise OwnerError("An offline run only makes up words. For a real recording, add --mode")
    if not options.recording.startswith(f"{INBOX}-"):
        return Path(options.recording)
    handled = find(workspace.store, options.recording)
    if handled.item.kind is not ItemKind.CLIP:
        raise OwnerError("That inbox item isn't a video")
    folder.mkdir(parents=True, exist_ok=True)
    clip = folder / f"{handled.id}{Path(handled.item.name).suffix.lower()}"
    if not clip.exists():
        workspace.open_inbox().fetch(handled.item, clip)
    record = load_log(workspace.store)
    for item in record.items.values():
        if item.id == handled.id:
            item.state = ItemState.IN_VIDEO
    save(workspace.store, RECORD, record)
    return clip


def run_new(options: argparse.Namespace) -> int:
    workspace, settings = open_workspace(options.mode), load_video_settings()
    path = _recording(workspace, options, settings)
    source = media_from(path, "recording")
    day = workspace.now().astimezone(NEW_YORK).date()
    name = PublicId(options.name or f"video-{day}-{source.checksum[:6]}")
    project = new_project(workspace, source, name, settings, options.plain)
    render(workspace, project, project.latest, settings)
    return 0


def run_add(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    project = load_project(workspace.local, options.project)
    media = media_from(options.file, options.name or options.file.stem)
    moved = [item for item in project.media if item.checksum == media.checksum]
    if moved:
        moved[0].path = media.path  # the same file from a new place
    elif any(item.name == media.name for item in project.media):
        raise OwnerError("Another file has that name. Choose one with --name")
    else:
        project.media.append(media)
    save_project(workspace.local, project)
    log(Event.VIDEO, project=PublicId(project.name), files=len(project.media))
    return 0


def run_revise(options: argparse.Namespace) -> int:
    workspace, settings = open_workspace(options.mode), load_video_settings()
    project = load_project(workspace.local, options.project)
    start = project.version(options.start)
    try:
        new, left_out = ask_for_changes(
            workspace.provider(Job.WRITE), project, start, options.request, settings
        )
    except ChangeError as reason:
        show_private(f"{reason}.")
        raise OwnerError("Nothing was changed") from None
    new.number = project.latest.number + 1
    new.made, new.based_on, new.request = workspace.now(), start.number, options.request
    project.versions.append(new)
    save_project(workspace.local, project)
    show_private("\n".join(f"- {change}" for change in new.changes))
    if left_out:
        show_private(f"Left out: {left_out}")
    render(workspace, project, new, settings)
    return 0


def run_render(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    project = load_project(workspace.local, options.project)
    render(workspace, project, project.version(options.version), load_video_settings())
    return 0


def _projects(store: LocalStore) -> Sequence[Project]:
    names = [name for name in store.names(FOLDER) if store.read(project_path(name))]
    return [load_project(store, name) for name in names]


def run_list(options: argparse.Namespace) -> int:
    for project in _projects(open_workspace(options.mode).local):
        log(
            Event.VIDEO,
            project=PublicId(project.name),
            versions=len(project.versions),
            seconds=project.latest.rendered.seconds if project.latest.rendered else 0,
            finished=project.latest.rendered is not None,
        )
    return 0


def run_show(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    project = load_project(workspace.local, options.project)
    version = project.version(options.version)
    review = home(workspace, project.name) / f"v{version.number}" / "review.md"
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
    orders = Orders(workspace.paid, avatars, chosen, workspace.now, meter=workspace.meter)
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
    name = f"avatar-{orders.name_of(script)[:8]}"
    if workspace.local.read(project_path(name)) is None:
        project = new_project(workspace, source, name, settings)
        render(workspace, project, project.latest, settings)
    else:
        log(Event.VIDEO, project=PublicId(name), already_made=True)
    return 0
