"""Copies a finished practice edition to Drive, next to what is there."""

from saket_os.errors import OwnerError
from saket_os.research.edition import Run
from saket_os.research.settings import ResearchSettings, SourceSettings
from saket_os.research.versions import (
    FOLDER,
    Manifest,
    Stage,
    edition_names,
    load_manifest,
    manifest_path,
    next_revision,
    use,
    write_history,
)
from saket_os.settings import RunMode
from saket_os.store import Store, load, save
from saket_os.workspace import Workspace

SKIPPED = ("manifest.json", "state")


def to_drive(
    practice: Store,
    workspace: Workspace,
    settings: ResearchSettings,
    sources: SourceSettings,
    name: str,
) -> Manifest:
    """The first one of a week becomes its edition, with an alert. A later one is a revision."""
    manifest = load(practice, manifest_path(name), Manifest)
    if manifest is None:
        raise OwnerError("There is no practice edition with that name")
    if manifest.stage is not Stage.DELIVERED:
        raise OwnerError("That edition isn't finished")
    week = manifest.week
    present = {
        found.started: found
        for other in edition_names(workspace)
        if other[:10] == week and (found := load_manifest(workspace, other))
    }
    there = present.get(manifest.started)
    if there and (there.alert or there.edition != week):
        raise OwnerError(f"Drive already has that edition, as {there.edition}")
    if there is None:
        base = (
            load(practice, manifest_path(manifest.based_on), Manifest)
            if manifest.based_on
            else None
        )
        same = present.get(base.started) if base else None
        there = manifest.model_copy(
            update={
                "edition": next_revision(workspace, week) if present else week,
                "mode": RunMode.PRODUCTION,
                "alert": None,
                "pdf": "",
                "based_on": same.edition if same else "",
            }
        )
        old, new = f"{FOLDER}/{name}", f"{FOLDER}/{there.edition}"
        names = [f for f in practice.names(old) if f not in SKIPPED and not f.endswith(".pdf")]
        for file in [*names, *(f"state/{step}" for step in practice.names(f"{old}/state"))]:
            workspace.store.write(f"{new}/{file}", practice.read(f"{old}/{file}") or b"")
        save(workspace.store, manifest_path(there.edition), there)  # last: from here on it exists
        use(workspace, there)
        write_history(workspace)
    # If only the alert was missing, the files may have been edited in Drive since. They stay.
    run = Run(workspace, settings, sources, there, began=workspace.now())
    if not there.pdf:
        run.make_pdf()
    if there.edition == week:
        run.alert()
    return there
