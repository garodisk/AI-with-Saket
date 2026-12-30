"""Turns a draft or a video version into a post for one channel."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from saket_os.asking import ask, instructions
from saket_os.drafts.book import Kind, fingerprint, load_book, read_text, state_of
from saket_os.drafts.book import State as DraftState
from saket_os.drafts.settings import load_draft_settings
from saket_os.drafts.writing import NEWSLETTERS, invented_experiences
from saket_os.errors import CANT_TELL, OwnerError
from saket_os.evidence import as_material, unsupported_numbers, without_links
from saket_os.inbox.folder import file_checksum
from saket_os.preferences import owners_voice
from saket_os.providers import Request
from saket_os.publishing.answers import PostText
from saket_os.publishing.pictures import check_visual, is_visual, refuse_outdated, shown
from saket_os.publishing.posts import (
    LONGEST,
    MOST_PICTURES,
    TITLE_CHARACTERS,
    WENT_OUT,
    About,
    Origin,
    Post,
    Presenter,
    Public,
    Queue,
    State,
    problems,
    refuse,
)
from saket_os.publishing.settings import ChannelSettings, Service
from saket_os.research.answers import Audience, Language
from saket_os.research.ledger import batch_material, chosen_batch
from saket_os.research.versions import replaced
from saket_os.settings import Job
from saket_os.store import SAFE_NAME, checksum
from saket_os.video.deliver import FINISHED, all_names, bring_file, opened
from saket_os.video.plan import LANGUAGES, spoken
from saket_os.video.project import Project, Version
from saket_os.workspace import Workspace

MOST_NAME = 56  # with room for a number, still a name that logs accept
FITS = {
    Service.SUBSTACK: {Kind.SUBSTACK},
    Service.LINKEDIN: {Kind.LINKEDIN_POST, Kind.LINKEDIN_NEWSLETTER},
    Service.X: {Kind.X_POST},
}


@dataclass(frozen=True)
class Wanted:
    piece: str
    channel: str
    edition: str | None = None
    version: int | None = None
    text: str | None = None
    title: str | None = None
    when: datetime | None = None
    audience: Audience = Audience.GENERAL
    again: bool = False
    visual: str | None = None  # the pictures that go with a draft


def prepare(workspace: Workspace, queue: Queue, wanted: Wanted, settings: ChannelSettings) -> Post:
    """A new post, not approved. It takes the place of an unsent one for the same piece."""
    if not SAFE_NAME.fullmatch(wanted.piece):
        raise OwnerError("That isn't the name of a draft or a video project")
    post = _made_from(workspace, wanted, settings)
    if wanted.when and wanted.when <= workspace.now():
        raise OwnerError("That time has passed")
    refuse(problems(post.public))
    same = [
        old
        for old in queue.posts
        if old.public.channel == wanted.channel
        and (old.origin.batch, old.origin.name) == (post.origin.batch, post.origin.name)
    ]
    out = [old for old in same if old.state in WENT_OUT]
    if out and not wanted.again:
        raise OwnerError("This piece already went to that channel. Add --again to post it again")
    taken = {old.id for old in queue.posts if old not in same or old in out}
    post.id = name = post.id[:MOST_NAME].rstrip("-.")
    number = 2
    while post.id in taken:
        post.id, number = f"{name}-{number}", number + 1
    queue.posts = [old for old in queue.posts if old not in same or old.state in WENT_OUT]
    queue.posts.append(post)
    return post


def _made_from(workspace: Workspace, wanted: Wanted, settings: ChannelSettings) -> Post:
    if wanted.piece in all_names(workspace):
        if wanted.visual:
            raise OwnerError("--visual adds pictures to a draft, not to a video")
        return _from_video(workspace, wanted, settings)
    if is_visual(workspace, chosen_batch(workspace, wanted.edition), wanted.piece):
        return _from_visual(workspace, wanted, settings)
    post = _from_draft(workspace, wanted, settings)
    return _with_visual(workspace, post, wanted.visual) if wanted.visual else post


def _from_visual(workspace: Workspace, wanted: Wanted, settings: ChannelSettings) -> Post:
    """A carousel or a picture by itself, with its own caption."""
    if settings.service not in MOST_PICTURES:
        raise OwnerError(f"Pictures alone aren't for {settings.service.value} here")
    batch = chosen_batch(workspace, wanted.edition)
    found = shown(workspace, batch, wanted.piece, settings.service)
    if not (wanted.text or found.caption):
        raise OwnerError("It has no caption. Give one with --text, or add it to a draft: --visual")
    title = found.visual.title
    public = _public(
        wanted, settings, title, found.caption, found.document, made_with_ai=found.made_with_ai
    )
    return Post(
        id=f"{wanted.channel}-{batch}-{wanted.piece}",
        public=public.model_copy(
            update={
                "pictures": found.pictures,
                "document_title": public.title if found.document else "",
            }
        ),
        origin=found.origin(batch),
        about=found.about(wanted.audience.value, Language.ENGLISH.value),
        made=workspace.now(),
        files=found.files,
        to_check=found.to_check,
    )


def _with_visual(workspace: Workspace, post: Post, name: str) -> Post:
    """A draft's words with a visual's pictures."""
    if post.public.service not in MOST_PICTURES:
        raise OwnerError(f"Pictures can't be added for {post.public.service.value} here")
    found = shown(workspace, post.origin.batch, name, post.public.service)
    number = found.made.latest.number
    look = found.about(post.about.audience, post.about.language)
    post.public = post.public.model_copy(
        update={
            "pictures": found.pictures,
            "file_checksum": found.document,
            "document_title": found.visual.title if found.document else "",
            "made_with_ai": found.made_with_ai,
        }
    )
    post.origin = post.origin.model_copy(update={"visual": name, "visual_version": number})
    keep = {"audience": post.about.audience, "language": post.about.language}
    post.about = look.model_copy(update=keep)
    post.files, post.to_check = found.files, found.to_check
    return post


def _from_draft(workspace: Workspace, wanted: Wanted, settings: ChannelSettings) -> Post:
    batch = chosen_batch(workspace, wanted.edition)
    book = load_book(workspace.store, batch)
    draft = book.find(wanted.piece)
    if draft.kind not in FITS.get(settings.service, set()):
        raise OwnerError(f"That kind of draft isn't for {settings.service.value}")
    text = read_text(workspace.store, book, draft)
    origin = Origin(
        batch=batch,
        name=draft.id,
        version=draft.latest.number,
        checksum=checksum(text.encode()),
    )
    check_draft(workspace, origin)
    heading = re.match(r"# (.+)\n+", text)
    title = heading[1] if heading else draft.title
    return Post(
        id=f"{wanted.channel}-{batch}-{draft.id}",
        public=_public(
            wanted, settings, title=title, text=text[heading.end() :] if heading else text
        ),
        origin=origin,
        about=About(
            audience=draft.audience,
            format="newsletter" if draft.kind in NEWSLETTERS else "text",
            language=draft.language,
            presenter=Presenter.NONE,
        ),
        made=workspace.now(),
    )


def _public(
    wanted: Wanted,
    settings: ChannelSettings,
    title: str,
    text: str,
    file_checksum: str = "",
    made_with_ai: bool = False,
) -> Public:
    return Public(
        channel=wanted.channel,
        service=settings.service,
        account=settings.name,
        destination="",  # filled in from the service
        through=settings.through,
        send=settings.send,
        visibility=settings.visibility,
        title=(wanted.title or title).strip(),
        text=(wanted.text or text).strip(),
        file_checksum=file_checksum,
        when=wanted.when.astimezone(UTC) if wanted.when else None,
        made_with_ai=made_with_ai,
    )


def _from_video(workspace: Workspace, wanted: Wanted, settings: ChannelSettings) -> Post:
    if settings.service is Service.SUBSTACK:
        raise OwnerError("Substack takes newsletters here, not videos")
    project = opened(workspace, wanted.piece)
    version = project.version(wanted.version)
    if version.rendered is None:
        raise OwnerError("That version isn't rendered yet. Run `saket video render` first")
    file = bring_file(workspace, project, version, FINISHED).resolve()
    origin = Origin(
        name=project.name,
        version=version.number,
        checksum=version.rendered.checksums[FINISHED],
    )
    check_video(file, origin)
    check_facts(workspace, project, version)
    title, text = version.cover_title or project.name, wanted.text
    if text is None:
        heard = spoken(project, version)
        language = LANGUAGES.get(project.language, project.language)
        suggested = suggest_text(workspace, heard, settings.service, wanted.channel, language)
        title, text = suggested.title, suggested.text
    made_with_ai = any(media.made_with_ai for media in project.media)
    speaker = project.original(project.source)
    return Post(
        id=f"{wanted.channel}-{project.name}-v{version.number}",
        public=_public(wanted, settings, title, text, origin.checksum, made_with_ai),
        origin=origin,
        about=About(
            audience=wanted.audience,
            format="video",
            language=project.language,
            presenter=Presenter.AVATAR if speaker.made_with_ai else Presenter.OWNER,
        ),
        made=workspace.now(),
        file=str(file),
    )


def suggest_text(
    workspace: Workspace, heard: list[str], service: Service, channel: str, language: str
) -> PostText:
    patterns = load_draft_settings().claims_of_experience.patterns
    longest = min(LONGEST[service], 1200)

    def wrong(answer: PostText) -> list[str]:
        both = f"{answer.title}\n{answer.text}"
        found = []
        if extra := unsupported_numbers(both, heard):
            found.append(f"Nobody says these figures in the video: {sorted(extra)}")
        if invented := invented_experiences(both, " ".join(heard), patterns):
            found.append(f"The speaker doesn't say this happened: {invented}")
        if len(answer.text) > longest or len(answer.title) > TITLE_CHARACTERS:
            found.append("It is too long")
        return found

    prompt = instructions(
        "post_text",
        channel=channel,
        characters=longest,
        title_characters=TITLE_CHARACTERS,
        language=language,
        voice=owners_voice(workspace.store),
    )
    provider = workspace.provider(Job.WRITE)
    answer = ask(provider, Request(prompt, PostText, as_material(said_in_the_video=heard)), wrong)
    if answer.problems:
        raise OwnerError("No good text came back for this video. Give your own with --text")
    return without_links(answer.data)


# The same checks again, just before sending


def bring_video(workspace: Workspace, post: Post) -> None:
    """The finished video from Drive, if the post was prepared on another computer."""
    if post.file and not Path(post.file).is_file():
        project = opened(workspace, post.origin.name)
        version = project.version(post.origin.version)
        post.file = str(bring_file(workspace, project, version, FINISHED).resolve())


def check_origin(workspace: Workspace, post: Post) -> None:
    bring_video(workspace, post)
    if post.origin.visual:
        check_visual(workspace, post.origin)
    if post.origin.batch:
        if post.origin.name != post.origin.visual:
            check_draft(workspace, post.origin)
    else:
        check_video(Path(post.file), post.origin)
        project = opened(workspace, post.origin.name)
        check_facts(workspace, project, project.version(post.origin.version))


def is_unchanged(workspace: Workspace, post: Post) -> bool:
    """Whether an approval still counts: the draft and its facts are as they were."""
    try:
        if post.origin.batch and post.origin.name != post.origin.visual:
            check_draft(workspace, post.origin)
    except CANT_TELL:
        raise
    except OwnerError:
        return False
    return facts_hold(workspace, post)


def facts_hold(workspace: Workspace, post: Post) -> bool:
    """Whether what it says is still what its sources say. It opens no picture and no video."""
    origin = post.origin
    try:
        if not origin.batch:
            project = opened(workspace, origin.name)
            check_facts(workspace, project, project.version(origin.version))
            return True
        claims = dict(batch_material(workspace.store, origin.batch).claims)
        if origin.visual:
            refuse_outdated(workspace, origin.batch, origin.visual)
        if origin.name == origin.visual:
            return True
        book = load_book(workspace.store, origin.batch)
        draft = book.find(origin.name)
        return state_of(workspace.store, book, draft, claims) is not DraftState.OUTDATED
    except CANT_TELL:
        raise
    except OwnerError:
        return False


def check_draft(workspace: Workspace, origin: Origin) -> None:
    book = load_book(workspace.store, origin.batch)
    draft = book.find(origin.name)
    claims = dict(batch_material(workspace.store, origin.batch).claims)
    if state_of(workspace.store, book, draft, claims) is DraftState.OUTDATED:
        raise OwnerError("A fact in this draft was corrected. Revise the draft first")
    if draft.kind in NEWSLETTERS and replaced(workspace, origin.batch, "newsletter.md"):
        raise OwnerError(
            "The research behind this newsletter was renewed. Make the drafts of the newer "
            "edition, or go back with `saket research use`"
        )
    now = checksum(read_text(workspace.store, book, draft).encode())
    if (draft.latest.number, now) != (origin.version, origin.checksum):
        raise OwnerError("The draft changed since this post was prepared. Prepare it again")


def check_facts(workspace: Workspace, project: Project, version: Version) -> None:
    """Whether what the script or a visual in the video says is still what its sources say."""
    for basis in project.bases(version):
        claims = batch_material(workspace.store, basis.batch).claims
        if any(
            name not in claims or fingerprint(claims[name]) != seen
            for name, seen in basis.claims.items()
        ):
            raise OwnerError(
                f"A fact in {basis.piece} was corrected since it went into this video. "
                "Revise it, and put the new one in the video"
            )


def check_video(file: Path, origin: Origin) -> None:
    if not file.is_file() or file_checksum(file) != origin.checksum:
        raise OwnerError("The video isn't the one that was rendered. Render it again first")


def is_open(post: Post) -> bool:
    return post.state in (State.PREPARED, State.REFUSED)
