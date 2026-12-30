"""Copies video projects to Drive, and brings them back on another computer.

A delivered version never changes: a new edit is a new version. The manifest says which version is
the newest, where every file came from, what was decided, what it cost and what was approved.
"""

import re
from datetime import datetime
from pathlib import Path

from pydantic import Field

from saket_os.errors import OwnerError
from saket_os.evidence import Record
from saket_os.inbox.folder import file_checksum
from saket_os.inbox.library import brought_here, named
from saket_os.publishing.posts import load_queue
from saket_os.store import load, save
from saket_os.usage import Line
from saket_os.video.project import (
    FOLDER,
    Media,
    Project,
    Version,
    load_project,
    project_path,
    save_project,
)
from saket_os.visuals.plan import Origin, Picture
from saket_os.workspace import Workspace

PLACE = "videos"  # in Drive
MASTER, FINISHED, REVIEW = "master.mp4", "captioned.mp4", "review.md"


class File(Record):
    path: str  # inside the project's folder. A master can be an older version's
    checksum: str


class Source(Record):
    name: str
    checksum: str
    seconds: float
    where: str  # the inbox item's name, or a file in the project's folder
    rights: Picture
    made_with_ai: bool = False


class Approval(Record):
    post: str
    channel: str
    state: str
    approved: datetime | None
    at: datetime | None


class Entry(Record):
    number: int
    made: datetime
    based_on: int | None
    request: str
    changes: list[str]
    seconds: float
    files: dict[str, File]
    used: list[Line] = Field(default_factory=list)
    posts: list[Approval] = Field(default_factory=list)


class Manifest(Record):
    project: str
    latest: int  # the newest version. Its files are listed below
    written: datetime
    sources: list[Source] = Field(default_factory=list)
    versions: list[Entry] = Field(default_factory=list)

    def entry(self, number: int) -> Entry | None:
        return next((entry for entry in self.versions if entry.number == number), None)


def place_of(name: str) -> str:
    return f"{PLACE}/{name}"


def manifest_path(name: str) -> str:
    return f"{place_of(name)}/manifest.json"


def drive_copy(name: str) -> str:
    return f"{place_of(name)}/project.json"


def home(workspace: Workspace, project: str) -> Path:
    return workspace.local.root / FOLDER / project


# To Drive


def deliver(workspace: Workspace, project: Project) -> Manifest:
    """Copies what isn't there yet. Stopping halfway is safe: run it again."""
    store, name = workspace.store, project.name
    theirs = load(store, drive_copy(name), Project)
    if theirs and not _goes_on_from(project, theirs):
        raise OwnerError("Drive has another edit of that project. Nothing was changed")
    manifest = load(store, manifest_path(name), Manifest) or Manifest(
        project=name, latest=0, written=workspace.now()
    )
    for media in [*project.media, *project.recordings]:
        _keep(workspace, project, media)
    for version in project.versions:
        if version.rendered and not manifest.entry(version.number):
            manifest.versions.append(_copied(workspace, manifest, project, version))
            version.delivered = workspace.now()
    if not manifest.versions:
        raise OwnerError("No version of that project is rendered yet")
    manifest.latest = max(entry.number for entry in manifest.versions)
    manifest.sources = [_source(media) for media in [*project.media, *project.recordings]]
    _with_approvals(workspace, manifest)
    save_project(workspace.local, project)
    save(store, drive_copy(name), project)
    save(store, manifest_path(name), manifest)  # last: what it lists is there
    return manifest


def note_approvals(workspace: Workspace, name: str) -> None:
    """Keeps the manifest true after a post was approved or sent."""
    if manifest := load(workspace.store, manifest_path(name), Manifest):
        _with_approvals(workspace, manifest)
        save(workspace.store, manifest_path(name), manifest)


def _with_approvals(workspace: Workspace, manifest: Manifest) -> None:
    manifest.written = workspace.now()
    posts = load_queue(workspace.store).posts
    for entry in manifest.versions:
        entry.posts = [
            Approval(
                post=post.id,
                channel=post.public.channel,
                state=post.state.value,
                approved=post.approved_at if post.approved else None,
                at=post.public.when,
            )
            for post in posts
            if (post.origin.name, post.origin.version) == (manifest.project, entry.number)
        ]


def _goes_on_from(new: Project, old: Project) -> bool:
    def made(project: Project) -> list[tuple[int, datetime]]:
        return [(version.number, version.made) for version in project.versions]

    return made(new)[: len(old.versions)] == made(old)


def _keep(workspace: Workspace, project: Project, media: Media) -> None:
    """The inbox keeps what came from there. Everything else is copied once."""
    if media.inbox or media.kept:
        return
    file = Path(media.path)
    simple = re.sub(r"[^A-Za-z0-9]+", "-", media.name).strip("-") or "file"
    path = f"originals/{simple}-{media.checksum[:8]}{file.suffix.lower()}"
    if file_checksum(file) != media.checksum:
        raise OwnerError(f"{media.name} has changed since it was added")
    workspace.store.write_file(f"{place_of(project.name)}/{path}", file)
    media.kept = path


def _copied(workspace: Workspace, manifest: Manifest, project: Project, version: Version) -> Entry:
    rendered, files = version.rendered, {}
    if rendered is None:
        raise OwnerError("That version isn't rendered yet")
    masters = [entry.files[MASTER] for entry in manifest.versions if MASTER in entry.files]
    known = {file.checksum: file for file in masters}  # large, and often the same
    for name, wanted in rendered.checksums.items():
        if name != MASTER or wanted not in known:
            file = home(workspace, project.name) / f"v{version.number}" / name
            if not file.is_file() or file_checksum(file) != wanted:
                raise OwnerError(
                    f"Version {version.number} isn't as it was rendered. "
                    f"Run `saket video render {project.name} --version {version.number}`"
                )
            path = f"v{version.number}/{name}"
            workspace.store.write_file(f"{place_of(project.name)}/{path}", file)
            known[wanted] = File(path=path, checksum=wanted)
        files[name] = known[wanted]
    return Entry(
        number=version.number,
        made=version.made,
        based_on=version.based_on,
        request=version.request,
        changes=version.changes,
        seconds=rendered.seconds,
        files=files,
        used=version.used,
    )


def _source(media: Media) -> Source:
    return Source(
        name=media.name,
        checksum=media.checksum,
        seconds=media.seconds,
        where=media.inbox or media.kept,
        rights=media.rights
        or Picture(file=media.name, origin=Origin.AI if media.made_with_ai else Origin.OWN),
        made_with_ai=media.made_with_ai,
    )


# Back from Drive


def opened(workspace: Workspace, name: str) -> Project:
    """The project, with the edits that were made on another computer."""
    theirs = load(workspace.store, drive_copy(name), Project)
    if theirs is None:
        return load_project(workspace.local, name)
    if workspace.local.read(project_path(name)) is not None:
        mine = load_project(workspace.local, name)
        if _goes_on_from(mine, theirs):
            return mine
        if not _goes_on_from(theirs, mine):
            raise OwnerError(
                "This computer and Drive have different edits of that project. "
                f"To take the one in Drive, move data/{workspace.mode}/video/{name} away first"
            )
    save_project(workspace.local, theirs)
    return theirs


def all_names(workspace: Workspace) -> list[str]:
    local = [n for n in workspace.local.names(FOLDER) if workspace.local.read(project_path(n))]
    return sorted({*local, *workspace.store.names(PLACE)})


def bring_originals(workspace: Workspace, project: Project, names: set[str]) -> None:
    """Fetches originals that this computer doesn't have."""
    for media in project.media:
        if media.name not in names or Path(media.path).is_file():
            continue
        if media.inbox:
            media.path = str(brought_here(workspace, named(workspace, media.inbox)).resolve())
        elif media.kept:
            place = home(workspace, project.name) / media.kept
            if not place.is_file():
                _fetched(workspace, project.name, media.kept, place)
            media.path = str(place.resolve())


def bring_master(workspace: Workspace, project: Project, recipe: str) -> None:
    """A master that was made elsewhere, so that a caption fix doesn't make it again."""
    for version in project.versions:
        if version.rendered and version.rendered.master_recipe == recipe and version.delivered:
            bring_file(workspace, project, version, MASTER)
            return


def bring_file(workspace: Workspace, project: Project, version: Version, name: str) -> Path:
    """One finished file of a version, from Drive if this computer doesn't have it."""
    file = home(workspace, project.name) / f"v{version.number}" / name
    if not file.is_file() and version.delivered:
        manifest = load(workspace.store, manifest_path(project.name), Manifest)
        entry = manifest.entry(version.number) if manifest else None
        if entry and name in entry.files:
            _fetched(workspace, project.name, entry.files[name].path, file)
    return file


def _fetched(workspace: Workspace, project: str, path: str, to: Path) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    unfinished = to.with_name(f"unfinished-{to.name}")
    if not workspace.store.fetch_file(f"{place_of(project)}/{path}", unfinished):
        raise OwnerError("A file of that project is missing in Drive")
    unfinished.replace(to)
