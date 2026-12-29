"""What can still happen to a finished edition, without making it again."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from saket_os.errors import OwnerError, ServiceError
from saket_os.providers import Request
from saket_os.research.additions import add_x, to_drive
from saket_os.research.answers import ClaimList, Report
from saket_os.research.edition import Manifest, load_manifest, run_edition
from saket_os.research.settings import load_research_settings, load_sources
from saket_os.research.writing import COVERED_HEADING, LIMITS_HEADING, X_HEADING, file_problems
from saket_os.research.x_api import Post
from saket_os.settings import Job, RunMode
from saket_os.usage import Line, Paid
from tests.test_x import post
from tests.world import MemoryStore, PowerCutError, World, made_up

SETTINGS, SOURCES = load_research_settings(), load_sources()
WEEK = "2026-12-28"
FOLDER = f"editions/{WEEK}"
TEXT = "I tested the made-up AI agent PaperKite on 60 receipts and it sorted 57 of them."


@dataclass
class Broken:
    """An X that refuses everything, as it does with a wrong token."""

    def search(self, query: str, since: datetime, most: int) -> list[Post]:
        raise OwnerError("refused")

    def look_up(self, ids: Sequence[str]) -> list[Post]:
        raise OwnerError("refused")


@dataclass
class Working(Broken):
    now: datetime
    searches: int = 0

    def search(self, query: str, since: datetime, most: int) -> list[Post]:
        self.searches += 1
        when = {"observed": self.now, "published": self.now - timedelta(days=1)}
        return [post("77", TEXT, **when)]


def without_x() -> World:
    world = World(x=Broken(), missing={Job.SEARCH_X})
    _, manifest = run_edition(world.workspace(), SETTINGS, SOURCES)
    assert any(gap.source.startswith("X: ") for gap in manifest.gaps)
    world.pass_time(hours=1)
    return world


def add(world: World) -> tuple[Manifest, int]:
    return add_x(world.workspace(), SETTINGS, SOURCES, None)


def files_of(world: World, manifest: Manifest) -> dict[str, str]:
    return {name: world.store.text(f"{FOLDER}/{name}") for name in manifest.files}


def test_posts_join_a_finished_edition_once_and_nothing_is_written_again() -> None:
    world = without_x()
    before = world.store.text(f"{FOLDER}/research.md")
    asked = len(world.model.asked)
    world.x = Working(world.now())
    manifest, claims = add(world)
    assert claims == 1
    assert len(world.model.asked) - asked == 2  # the claims and the section
    files = files_of(world, manifest)
    assert file_problems(files) == []
    report = files["research.md"]
    assert "https://x.com/user77/status/77" in files["sources.jsonl"]
    assert report.index(X_HEADING) < report.index(LIMITS_HEADING) < report.index(COVERED_HEADING)
    first = before.index(LIMITS_HEADING)
    assert report.startswith(before[:first])
    assert "X was added on 2026-12-29" in files["executive-summary.md"]
    assert not any(gap.source.startswith("X: ") for gap in manifest.gaps)
    assert "- X: " not in report[report.index("## Coverage gaps") :]
    assert "77" not in world.store.text(f"{FOLDER}/state/x-later-x.json")
    searches = world.x.searches
    assert add(world)[1] == 0
    assert (world.x.searches, len(world.mail.sent)) == (searches, 1)


def test_the_owners_edits_stay_when_posts_join() -> None:
    world = without_x()
    path = f"{FOLDER}/research.md"
    world.store.files[path] = world.store.files[path].replace(b"# Made-up", b"# My own words")
    world.x = Working(world.now())
    add(world)
    report = world.store.text(path)
    assert report.startswith("# My own words")
    assert X_HEADING in report


def test_what_the_owner_writes_during_the_searches_stays_with_their_own_links() -> None:
    world = without_x()
    path = f"{FOLDER}/research.md"

    def write_meanwhile(request: Request[Any]) -> Any:
        mine = world.store.text(path) + "\nMine: [a note](https://mine.test/note)\n"
        world.store.files[path] = mine.encode()
        return made_up(Report, request)

    world.model.answers[Report] = write_meanwhile
    world.x = Working(world.now())
    assert add(world)[1] == 1
    report = world.store.text(path)
    assert "https://mine.test/note" in report
    assert X_HEADING in report


def test_a_try_without_claims_keeps_no_posts_and_the_next_one_works() -> None:
    world = without_x()
    world.x = Working(world.now())
    world.model.answers[ClaimList] = ClaimList(claims=[])
    with pytest.raises(OwnerError, match="supported a claim"):
        add(world)
    kept = [name for name in world.store.files if "x-later" in name]
    assert all("PaperKite" not in world.store.text(name) for name in kept)
    searches = world.x.searches
    del world.model.answers[ClaimList]
    assert add(world)[1] == 1
    assert world.x.searches == searches  # the posts were already paid for


def test_posts_cleaned_up_before_the_section_was_written_are_found_again() -> None:
    world = without_x()
    world.x = Working(world.now())
    world.model.answers[Report] = OwnerError("busy")
    with pytest.raises(OwnerError, match="busy"):
        add(world)
    del world.model.answers[Report]
    run_edition(world.workspace(), SETTINGS, SOURCES)  # deletes the copies of posts
    assert add(world)[1] == 1


def test_an_edition_that_used_x_gets_no_second_section() -> None:
    world = World()
    run_edition(world.workspace(), SETTINGS, SOURCES)
    with pytest.raises(OwnerError, match="could already use X"):
        add(world)


def test_an_interrupted_addition_goes_on_without_paying_or_repeating() -> None:
    for writes in range(1, 40):
        world = without_x()
        world.x = Working(world.now())
        world.store.stop_after = writes
        try:
            add(world)
            break
        except PowerCutError:
            pass
        world.store.stop_after = None
        manifest, _ = add(world)
        files = files_of(world, manifest)
        assert world.x.searches <= len(SOURCES.x.plans) + 1
        assert files["research.md"].count(X_HEADING) == 1
        assert files["research.md"].count("X was added on") == 1
        assert files["sources.jsonl"].count('"url":"https://x.com/user77/status/77"') == 1
        assert file_problems(files) == []
    else:
        raise AssertionError("it never finished")


def test_the_cost_of_an_interrupted_addition_is_written_once_and_whole() -> None:
    world = without_x()
    workspace = world.workspace()

    @dataclass
    class Charging(Working):
        def search(self, query: str, since: datetime, most: int) -> list[Post]:
            paid = {"charged_usd": Decimal("0.1"), "requests": 1}
            line = Line(service="x", sign_in="paid_key", paid=Paid.CHARGED)
            workspace.meter.add(line.model_copy(update=paid))
            return super().search(query, since, most)

    world.x = x = Charging(world.now())
    write = world.store.write

    def cut(path: str, content: bytes) -> None:
        if path.endswith("executive-summary.md"):
            raise PowerCutError
        write(path, content)

    world.store.write = cut
    with pytest.raises(PowerCutError):
        add_x(workspace, SETTINGS, SOURCES, None)
    world.store.write = write
    add(world)
    report = world.store.text(f"{FOLDER}/research.md")
    assert report.count("For X, added later:") == 1
    assert f"**Charged: ${x.searches / 10:.2f}.**" in report.split("For X, added later:")[1]


def test_nothing_is_saved_when_x_still_refuses() -> None:
    world = without_x()
    before = dict(world.store.files)
    with pytest.raises(OwnerError, match="no posts to add"):
        add(world)
    report = f"{FOLDER}/research.md"
    assert world.store.files[report] == before[report]
    world.x = Working(world.now())
    assert add(world)[1] == 1


def test_a_practice_edition_moves_to_drive_as_its_weeks_edition_with_one_alert() -> None:
    practice = World()
    run_edition(practice.workspace(), SETTINGS, SOURCES)
    _, again = run_edition(practice.workspace(), SETTINGS, SOURCES, revision=True)
    assert again.edition == f"{WEEK}-r2"
    drive = World()
    to_drive(practice.store, drive.workspace(), SETTINGS, SOURCES, again.edition)
    moved = load_manifest(drive.workspace(), WEEK)
    assert moved is not None
    assert (moved.edition, moved.mode) == (WEEK, RunMode.PRODUCTION)
    assert file_problems(files_of(drive, moved)) == []
    assert [subject for subject, _ in drive.mail.sent] == [f"Research edition {WEEK} is ready"]
    assert not any("-r2" in path for path in drive.store.files)
    with pytest.raises(OwnerError, match="already has an edition"):
        to_drive(practice.store, drive.workspace(), SETTINGS, SOURCES, again.edition)
    run_edition(drive.workspace(), SETTINGS, SOURCES)
    assert len(drive.mail.sent) == 1


def test_only_a_finished_edition_moves_to_drive() -> None:
    with pytest.raises(OwnerError, match="no practice edition"):
        to_drive(MemoryStore(), World().workspace(), SETTINGS, SOURCES, WEEK)


def test_moving_again_after_a_refused_alert_keeps_what_was_edited_in_drive() -> None:
    practice, drive = World(), World()
    run_edition(practice.workspace(), SETTINGS, SOURCES)
    drive.mail.error = ServiceError("Gmail", "refused the request", 403)
    with pytest.raises(ServiceError):
        to_drive(practice.store, drive.workspace(), SETTINGS, SOURCES, WEEK)
    drive.store.files[f"{FOLDER}/research.md"] = b"My own words"
    drive.mail.error = None
    to_drive(practice.store, drive.workspace(), SETTINGS, SOURCES, WEEK)
    assert drive.store.text(f"{FOLDER}/research.md") == "My own words"
    assert len(drive.mail.sent) == 1
