"""What can still happen to a finished edition: posts from X join it, or it moves to Drive.

Neither makes the edition again. What is already written stays, with the owner's own edits.
"""

import re
from itertools import batched

from saket_os.costs import cost_lines
from saket_os.errors import OwnerError
from saket_os.evidence import Claim, Record
from saket_os.preferences import preferences_text
from saket_os.research.answers import Report
from saket_os.research.collect import Gap
from saket_os.research.edition import (
    AT_ONCE,
    FOLDER,
    LATER_X,
    Manifest,
    Run,
    Spent,
    Stage,
    XFound,
    later_x,
    latest_delivered,
    load_manifest,
    manifest_path,
)
from saket_os.research.settings import ResearchSettings, SourceSettings
from saket_os.research.steps import Claims, extract_claims
from saket_os.research.writing import (
    COST_HEADING,
    COVERED_HEADING,
    CREATORS_HEADING,
    GAPS_HEADING,
    LIMITS_HEADING,
    X_HEADING,
    LedgerLine,
    Material,
    Writer,
    doubts_about,
    file_problems,
    gaps_part,
    ledger_file,
    x_part,
)
from saket_os.research.x_discovery import as_source, best_posts, discover, posts_between
from saket_os.settings import Job, RunMode
from saket_os.store import Store, checksum, save
from saket_os.usage import Line, used_since
from saket_os.workspace import Workspace

EVENT = "Posts on X"
COST_LATER = "For X, added later:"


class UsedBefore(Record):
    lines: list[Line]


def finished(workspace: Workspace, name: str | None) -> Manifest:
    manifest = load_manifest(workspace, name) if name else latest_delivered(workspace)
    if manifest is None or manifest.stage is not Stage.DELIVERED:
        raise OwnerError("There is no finished edition with that name")
    return manifest


def add_x(
    workspace: Workspace, settings: ResearchSettings, sources: SourceSettings, name: str | None
) -> tuple[Manifest, int]:
    """Runs the searches of X that are due and puts what they found in a finished edition, once.

    Gives the number of claims it added.
    """
    manifest = finished(workspace, name)
    if manifest.x_added:
        return manifest, 0
    if not any(_about_x(gap) for gap in manifest.gaps):
        raise OwnerError("That edition could already use X")
    store, now = workspace.store, workspace.now()
    run = Run(workspace, settings, sources, manifest, began=now, prefix=LATER_X)
    before = run.step("before", UsedBefore, lambda: UsedBefore(lines=list(manifest.services)))
    run.prefix = later_x(manifest.x_tries)
    ledger = f"{run.folder}/sources.jsonl"
    known = {line.id for line in _ledger((store.read(ledger) or b"").decode())}

    def search() -> XFound:
        gaps = discover(workspace.x, store, sources.x, now).gaps
        best = best_posts(store, sources.x, settings.x, manifest.since, now)
        ranked = [item for item in best if as_source(item.post).id not in known]
        found = XFound(
            ranked=ranked,
            discussions=[],
            collected=len(posts_between(store, manifest.since, now)),
            gaps=gaps,
        )
        if not found.sources:
            raise OwnerError("X gave no posts to add")  # nothing is saved, so it can be tried again
        return found

    found = run.step("x", XFound, search)
    if not found.sources:  # another run has cleaned up since, so start again
        _start_again(run)
        found = run.step("x", XFound, search)
    model = workspace.provider(Job.WRITE)
    new = found.sources
    claims: dict[str, Claim] = {}
    for number, group in enumerate(batched(new, AT_ONCE), start=1):
        some = run.step(
            f"claims-{number}",
            Claims,
            lambda g=group: extract_claims(model, EVENT, g, "x_claims"),
        )
        claims |= {claim.id: claim for claim in some.claims}
    by_id = {source.id: source for source in new}
    material = Material(claims, by_id, preferences=preferences_text(store))
    if not claims:
        run.forget_posts()
        _start_again(run)
        raise OwnerError("No post on X supported a claim")
    writer = Writer(model, material, settings.writing)
    section = run.step("report", Report, writer.posts_on_x)
    # A step, so that a run that is started again writes what all its tries used.
    spent = run.step(
        "spent", Spent, lambda: Spent(lines=cost_lines(used_since(before.lines, manifest.services)))
    )

    gaps = [gap for gap in manifest.gaps if not _about_x(gap)] + found.gaps
    note = (
        f"X was added on {now:%Y-%m-%d}: {found.collected} posts found, {len(new)} of them shown "
        f"to the model and {len(material.used)} used for claims."
    )
    lines = [
        line.model_dump_json() for line in _ledger(ledger_file(material)) if line.id not in known
    ]
    part = x_part(section, material)
    # Only what is new is checked. The files can hold links and words of the owner's by now.
    if problems := file_problems({"sources.jsonl": ledger_file(material), "x": part}, ("x",)):
        raise OwnerError(f"The posts failed their last check: {'; '.join(problems)}")
    # Read this late, so that what the owner changed during the searches is in here too.
    names = ("sources.jsonl", "research.md", "executive-summary.md", "trends.md")
    present = {file: store.read(f"{run.folder}/{file}") or b"" for file in names}
    files = {file: content.decode() for file, content in present.items()}
    files["sources.jsonl"] += "".join(f"{line}\n" for line in lines)
    files["research.md"] = _in_report(files["research.md"], part, material)
    files["research.md"] = _before(files["research.md"], GAPS_HEADING, f"- {note}")
    pointer = f"{note} Read “{X_HEADING.removeprefix('## ')}” in research.md."
    files["executive-summary.md"] = _before(files["executive-summary.md"], GAPS_HEADING, pointer)
    if COST_HEADING in files["research.md"] and COST_LATER not in files["research.md"]:
        used = "".join(f"\n- {line}" for line in spent.lines)
        files["research.md"] = f"{files['research.md'].rstrip()}\n\n{COST_LATER}\n{used}\n"
    old, updated = gaps_part(manifest.gaps), gaps_part(gaps)
    for file, text in files.items():
        if text:
            manifest.files[file] = checksum(present[file])
            run.put(file, text.replace(old, updated))
    manifest.claims += len(claims)
    manifest.sources_read += len(material.used)
    manifest.gaps, manifest.x_added = gaps, True
    run.remember()
    run.forget_posts()
    return manifest, len(claims)


def _start_again(run: Run) -> None:
    """The steps of a try that gave nothing are left behind, so that the next one can work."""
    run.manifest.x_tries += 1
    run.prefix = later_x(run.manifest.x_tries)
    run.remember()


def _ledger(text: str) -> list[LedgerLine]:
    return [LedgerLine.model_validate_json(line) for line in text.splitlines() if line.strip()]


def _about_x(gap: Gap) -> bool:
    return gap.source == "X" or gap.source.startswith("X: ")


def _before(text: str, heading: str, part: str) -> str:
    """Puts a part in front of a heading, unless an interrupted run already did."""
    if part in text:
        return text
    place = re.search(rf"^{re.escape(heading)}$", text, re.MULTILINE)
    if place is None:
        return f"{text.rstrip()}\n\n{part}\n"
    return f"{text[: place.start()]}{part}\n\n{text[place.start() :]}"


def _in_report(text: str, section: str, material: Material) -> str:
    after = (CREATORS_HEADING, LIMITS_HEADING, COVERED_HEADING)
    heading = next((h for h in after if re.search(rf"^{re.escape(h)}$", text, re.MULTILINE)), "")
    text = _before(text, heading or COVERED_HEADING, section)
    doubts = doubts_about(material)
    return _before(text, COVERED_HEADING, doubts) if doubts else text


def to_drive(
    practice: Store,
    workspace: Workspace,
    settings: ResearchSettings,
    sources: SourceSettings,
    name: str,
) -> Manifest:
    """Copies a finished practice edition to Drive as its week's edition, and sends the alert."""
    content = practice.read(manifest_path(name))
    if content is None:
        raise OwnerError("There is no practice edition with that name")
    manifest = Manifest.model_validate_json(content)
    if manifest.stage is not Stage.DELIVERED:
        raise OwnerError("That edition isn't finished")
    week = name[:10]
    there = load_manifest(workspace, week)
    if there and (there.started != manifest.started or there.alert):
        raise OwnerError(f"Drive already has an edition for the week of {week}")
    if there:  # only the alert is missing. The files may have been edited in Drive since
        Run(workspace, settings, sources, there, began=workspace.now()).alert()
        return there
    manifest = manifest.model_copy(
        update={"edition": week, "mode": RunMode.PRODUCTION, "alert": None}
    )
    old, new = f"{FOLDER}/{name}", f"{FOLDER}/{week}"
    files = [file for file in practice.names(old) if file not in ("manifest.json", "state")]
    for file in [*files, *(f"state/{step}" for step in practice.names(f"{old}/state"))]:
        workspace.store.write(f"{new}/{file}", practice.read(f"{old}/{file}") or b"")
    save(workspace.store, manifest_path(week), manifest)  # last: from here on it exists
    Run(workspace, settings, sources, manifest, began=workspace.now()).alert()
    return manifest
