"""`saket drafts …`"""

import argparse
from pathlib import Path

from saket_os.drafts.book import Kind, load_book, read_text, state_of
from saket_os.drafts.settings import load_draft_settings
from saket_os.drafts.writing import SAMPLES, DraftWriter
from saket_os.errors import OwnerError
from saket_os.evidence import SourceKind
from saket_os.feedback import asked_for
from saket_os.feedback.examples import liked_texts
from saket_os.newsletter.issue import desk_for, write_issue
from saket_os.options import add_mode
from saket_os.research.answers import Ideas, Language
from saket_os.research.ledger import batch_material, chosen_batch, correct
from saket_os.research.versions import FOLDER as EDITIONS
from saket_os.safe_log import Event, PublicId, log, show_private
from saket_os.settings import Job
from saket_os.store import load
from saket_os.workspace import Workspace, open_workspace


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    drafts = commands.add_parser("drafts", help="newsletters, posts and video scripts")
    actions = drafts.add_subparsers(required=True)

    def action(name: str, text: str, run: object) -> argparse.ArgumentParser:
        command = actions.add_parser(name, help=text)
        add_mode(command)
        command.add_argument(
            "--edition", help="its date, or an inbox item's name. The newest edition if left out"
        )
        command.set_defaults(run=run)
        return command

    create = action("create", "write the week's drafts, or what is missing of them", run_create)
    create.add_argument("--after-research", action="store_true", help="only if the settings say so")
    script = action("script", "write a video script for one of the edition's ideas", run_script)
    script.add_argument("idea", type=int, help="its place in ideas.json, starting at 1")
    script.add_argument("--language", type=Language, choices=list(Language))
    action("list", "show every draft and whether its facts still hold", run_list)
    show = action("show", "print a draft", run_show)
    show.add_argument("draft")
    revise = action("revise", "write a new version, as you ask in plain words", run_revise)
    revise.add_argument("draft")
    revise.add_argument("request")
    samples = action("samples", "save examples of your own writing, privately", run_samples)
    samples.add_argument("file", type=Path)
    fix = action("correct", "correct a claim or withdraw it", run_correct)
    fix.add_argument("claim", help="such as c-1a2b3c4d5e, from sources.jsonl")
    change = fix.add_mutually_exclusive_group(required=True)
    change.add_argument("--text", help="what the claim should say")
    change.add_argument("--withdraw", action="store_true")


def writer_for(workspace: Workspace, edition: str) -> DraftWriter:
    book = load_book(workspace.store, edition)
    book.edition = edition
    material = batch_material(workspace.store, edition)
    # What the owner said, as it stands after corrections. A withdrawn part is gone from here too.
    own = [
        claim.quote
        for claim in material.claims.values()
        if material.sources[claim.source_id].kind is SourceKind.OWNER
    ]
    return DraftWriter(
        workspace.provider(Job.WRITE),
        workspace.store,
        load_draft_settings(),
        material,
        book,
        workspace.now,
        "\n".join(own),
        liked_texts(workspace.store),
    )


def edition_ideas(workspace: Workspace, edition: str) -> Ideas:
    found = load(workspace.store, f"{EDITIONS}/{edition}/ideas.json", Ideas)
    return found or Ideas(ideas=[], shortlist=[], reason_for_shortfall="")


def create(workspace: Workspace, edition: str) -> DraftWriter:
    newsletter = desk_for(workspace, edition)
    write_issue(workspace, newsletter)  # nothing if there is one
    if not newsletter.record.versions:
        newsletter.pack()
    writer = writer_for(workspace, edition)
    writer.dropped = newsletter.writer.dropped
    ideas = edition_ideas(workspace, edition).ideas
    for kind in (Kind.LINKEDIN_POST, Kind.X_POST):
        writer.posts(kind, ideas)
    return writer


def run_create(options: argparse.Namespace) -> int:
    settings = load_draft_settings()
    if options.after_research and not settings.after_research:
        return 0
    workspace = open_workspace(options.mode)
    writer = create(workspace, chosen_batch(workspace, options.edition))
    count = {kind: sum(d.kind is kind for d in writer.book.drafts) for kind in Kind}
    log(
        Event.DRAFT,
        edition=PublicId(writer.book.batch),
        newsletters=count[Kind.SUBSTACK] + count[Kind.LINKEDIN_NEWSLETTER],
        linkedin_posts=count[Kind.LINKEDIN_POST],
        x_posts=count[Kind.X_POST],
        wanted=2 + settings.linkedin_posts.count + settings.x_posts.count,
        paragraphs_dropped=writer.dropped,
    )
    return 0


def run_script(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    edition = chosen_batch(workspace, options.edition)
    ideas = edition_ideas(workspace, edition).ideas
    if not 1 <= options.idea <= len(ideas):
        raise OwnerError(f"The edition has {len(ideas)} ideas. Choose one by its number")
    idea = ideas[options.idea - 1]
    name = f"script-{options.idea}"
    writer = writer_for(workspace, edition)
    chosen = idea.model_dump(mode="json")
    writer.script(name, chosen, options.language or idea.language, idea.audience)
    log(Event.DRAFT, edition=PublicId(edition), name=PublicId(name))
    return 0


def run_list(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    edition = chosen_batch(workspace, options.edition)
    book = load_book(workspace.store, edition)
    claims = dict(batch_material(workspace.store, edition).claims)
    for draft in book.drafts:
        log(
            Event.DRAFT,
            name=PublicId(draft.id),
            version=draft.latest.number,
            state=state_of(workspace.store, book, draft, claims),
            audience=draft.audience,
            language=draft.language,
        )
    return 0


def run_show(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    book = load_book(workspace.store, chosen_batch(workspace, options.edition))
    show_private(read_text(workspace.store, book, book.find(options.draft)))
    return 0


def run_revise(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    writer = writer_for(workspace, chosen_batch(workspace, options.edition))
    draft = writer.revise(options.draft, options.request)
    before, now = draft.latest.number - 1, workspace.now()
    asked_for(workspace.store, now, writer.book.batch, draft.id, before, options.request)
    log(
        Event.DRAFT,
        name=PublicId(draft.id),
        version=draft.latest.number,
        paragraphs_dropped=writer.dropped,
    )
    return 0


def run_samples(options: argparse.Namespace) -> int:
    if not options.file.is_file():
        raise OwnerError("That file doesn't exist")
    workspace = open_workspace(options.mode)
    workspace.store.write(SAMPLES, options.file.read_bytes())
    log(Event.DRAFT, samples_saved=True)
    return 0


def run_correct(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    edition = chosen_batch(workspace, options.edition)
    if not options.withdraw and not options.text.strip():
        raise OwnerError("Say what the claim should say, or use --withdraw")
    correct(workspace, edition, options.claim, options.text or "")
    return run_list(options)
