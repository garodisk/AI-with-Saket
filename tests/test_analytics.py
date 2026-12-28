"""Results, the weekly report and experiments. Buffer and the model are stand-ins."""

import contextlib
import json
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from saket_os.analytics import commands
from saket_os.analytics.answers import Proposal
from saket_os.analytics.experiments import load_experiments
from saket_os.analytics.report import Report, compared, main_number
from saket_os.analytics.results import (
    FROM_BUFFER,
    Snapshot,
    Track,
    every_track,
    load_results,
)
from saket_os.analytics.settings import (
    Age,
    AnalyticsSettings,
    Where,
    load_analytics_settings,
)
from saket_os.cli import main
from saket_os.decisions import accepted_decisions
from saket_os.editions import NEW_YORK, edition_for
from saket_os.errors import ServiceError
from saket_os.publishing.buffer import Channel, Result
from saket_os.publishing.posts import (
    About,
    Origin,
    Post,
    Presenter,
    Public,
    Queue,
    State,
    save_queue,
)
from saket_os.publishing.settings import Send, Service, Visibility
from saket_os.research import commands as research
from saket_os.research.answers import Ideas
from saket_os.research.edition import run_edition
from saket_os.research.settings import load_research_settings
from tests.test_research import SOURCES
from tests.world import PowerCutError, World

SETTINGS = load_analytics_settings()


@dataclass
class Numbers:
    """Buffer, as far as results go."""

    posts: list[Result] = field(default_factory=list)
    problem: Exception | None = None
    since: datetime | None = None

    def channels(self) -> list[Channel]:
        if self.problem:
            raise self.problem
        names = ("instagram", "youtube", "twitter", "tiktok")
        return [Channel(f"c-{name}", name, name, working=True) for name in names]

    def results(self, since: datetime) -> list[Result]:
        self.since = since
        return self.posts


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    """Sunday 27 December 2026, a little after five in New York."""
    made = World(moment=datetime(2026, 12, 27, 17, 17, tzinfo=NEW_YORK), local=tmp_path)
    made.publisher = Numbers()
    for module in (commands, research):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: made.workspace())
    return made


def result(
    world: World, name: str, hours: float, views: float | None = 100, service: str = "youtube"
) -> Result:
    return Result(
        id=name,
        url=f"https://x.test/{name}",
        text=f"Words of {name}\nMore",
        channel=f"c-{service}",
        published=world.now() - timedelta(hours=hours),
        numbers={} if views is None else {"views": views, "impressions": views},
        updated=world.now(),
    )


def about(**changes: str) -> About:
    fine = {"audience": "general", "format": "video", "language": "en", "presenter": "owner"}
    return About.model_validate(fine | changes)


def post(world: World, name: str, service: Service, send: Send, **changes: Any) -> Post:
    public = Public(
        channel=service.value,
        service=service,
        account="",
        destination="",
        send=send,
        visibility=Visibility.PUBLIC,
        title="A title",
        text="Words",
    )
    return Post(
        id=name,
        public=public,
        origin=Origin(name="x", version=1, checksum="x"),
        about=changes.pop("about", about()),
        made=world.now(),
        state=State.PUBLISHED,
        **changes,
    )


def queue(world: World, *posts: Post) -> None:
    save_queue(world.store, Queue(posts=list(posts)))


def run(*arguments: str) -> int:
    return main(["analytics", *arguments])


def tracks(world: World) -> dict[str, Track]:
    return {track.id: track for track in every_track(world.store)}


# Collecting


def test_numbers_count_only_near_24_hours_and_seven_days_and_the_closest_win(world: World) -> None:
    ages = {"new": 5, "day": 26, "between": 90, "week": 170, "old": 230}
    world.publisher.posts = [result(world, name, hours) for name, hours in ages.items()]
    world.publisher.posts.append(result(world, "waiting", 30, views=None))
    world.publisher.posts.append(result(world, "elsewhere", 30, service="tiktok"))
    assert run("collect") == 0
    seen = {name: set(track.seen) for name, track in tracks(world).items()}
    assert seen == {
        "new": set(),
        "day": {Age.DAY},
        "between": set(),
        "week": {Age.WEEK},
        "old": set(),
        "waiting": set(),
    }
    assert world.now() - world.publisher.since == timedelta(days=SETTINGS.follow_days)

    world.pass_time(hours=20)  # "day" is now 46 hours old, and "new" 25
    world.publisher.posts = [
        result(world, "day", 46, views=999),
        result(world, "new", 25, views=50),
    ]
    assert run("collect") == 0
    found = tracks(world)
    assert found["day"].seen[Age.DAY].numbers["views"] == 100  # 26 hours was closer to a day
    assert found["new"].seen[Age.DAY].numbers["views"] == 50
    assert len(found) == 6


def test_the_age_is_counted_to_the_moment_buffer_read_the_numbers(world: World) -> None:
    stale = result(world, "p", 30)
    world.publisher.posts = [replace(stale, updated=world.now() - timedelta(hours=22))]
    assert run("collect") == 0
    assert tracks(world)["p"].seen == {}  # the numbers are from its eighth hour


def test_a_zero_from_buffer_is_not_taken_for_a_result(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Buffer sends 0 both for "none" and for "the site didn't say"."""
    day_old = result(world, "p", 23, views=500)
    world.publisher.posts = [replace(day_old, numbers={"views": 500, "reactions": 9})]
    assert run("collect") == 0
    world.pass_time(hours=1)  # exactly a day old, but the site left the views out
    unclear = replace(day_old, numbers={"reactions": 10}, unclear=("views", "comments"))
    silent = replace(
        result(world, "q", 24), numbers={"reactions": 3}, unclear=("views", "comments")
    )
    world.publisher.posts = [replace(unclear, updated=world.now()), silent]
    assert run("collect") == 0
    found = tracks(world)
    assert found["p"].seen[Age.DAY].numbers["views"] == 500  # a real number isn't replaced
    assert found["q"].seen[Age.DAY].unclear == ["comments", "views"]
    assert main_number(found["q"], Age.DAY, SETTINGS) is None
    capsys.readouterr()
    assert run("report") == 0
    assert "reactions 3, comments and views 0 or not reported" in capsys.readouterr().out


def test_our_posts_keep_their_labels(world: World) -> None:
    ours = post(
        world,
        "youtube-talk-v1",
        Service.YOUTUBE,
        Send.DRAFT,
        buffer_id="p1",
        about=about(audience="engineers", presenter=Presenter.AVATAR),
    )
    queue(world, ours)
    world.publisher.posts = [result(world, "p1", 26), result(world, "p2", 26)]
    assert run("collect") == 0
    found = tracks(world)
    assert found["p1"].about and found["p1"].about.audience == "engineers"
    assert found["p2"].about is None
    assert found["p1"].title == "Words of p1"


def test_numbers_of_posts_made_by_hand_are_entered(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    day_old = {"published": world.now() - timedelta(hours=25)}
    queue(
        world,
        post(world, "linkedin-1", Service.LINKEDIN, Send.BY_HAND, **day_old),
        post(
            world,
            "newsletter",
            Service.LINKEDIN,
            Send.BY_HAND,
            about=about(format="newsletter"),
            **day_old,
        ),
        post(
            world,
            "fresh",
            Service.LINKEDIN,
            Send.BY_HAND,
            published=world.now() - timedelta(hours=2),
        ),
        post(world, "x-1", Service.X, Send.DRAFT, **day_old),
    )
    assert run("add", "linkedin-1", "impressions=900", "reactions=12.5") == 0
    assert run("add", "newsletter", "impressions=900") == 1  # newsletters go by views
    assert run("add", "newsletter", "views=70") == 0
    assert run("add", "fresh", "impressions=9") == 1
    assert "2 hours old" in capsys.readouterr().err
    assert run("add", "x-1", "impressions=9") == 1
    with pytest.raises(SystemExit):
        run("add", "linkedin-1", "impressions=many")
    found = tracks(world)
    assert found["linkedin-1"].seen[Age.DAY].numbers == {"impressions": 900, "reactions": 12.5}
    assert found["newsletter"].where is Where.LINKEDIN_NEWSLETTER
    assert set(found) == {"linkedin-1", "newsletter", "fresh"}
    assert FROM_BUFFER not in world.store.files  # that file belongs to the daily run


def test_a_mistake_entered_by_hand_can_be_corrected(world: World) -> None:
    published = world.now() - timedelta(hours=25)
    queue(world, post(world, "p", Service.LINKEDIN, Send.BY_HAND, published=published))
    assert run("add", "p", "impressions=9000") == 0
    world.pass_time(hours=1)  # further from 24 hours than the mistake
    assert run("add", "p", "impressions=900") == 0
    assert tracks(world)["p"].seen[Age.DAY].numbers == {"impressions": 900}

    # The date was wrong too: those numbers were from its seventh day.
    earlier = published - timedelta(days=6)
    queue(world, post(world, "p", Service.LINKEDIN, Send.BY_HAND, published=earlier))
    assert run("add", "p", "impressions=950") == 0
    assert {age: s.numbers for age, s in tracks(world)["p"].seen.items()} == {
        Age.WEEK: {"impressions": 950}
    }


def test_a_proposal_made_late_does_not_delay_the_next_one(world: World) -> None:
    world.model.answers[Proposal] = proposal(reason="A guess.")
    world.pass_time(days=1)  # Sunday was dropped, so it is made on Monday
    world.publisher.posts = [result(world, "p1", 50), result(world, "p2", 170)]
    assert run("run") == 0
    for days in (6, 7):
        world.pass_time(days=days)
        assert run("run") == 0
    assert [e.id for e in load_experiments(world.store)] == ["e-2026-12-28", "e-2027-01-10"]


# Comparing


def track(
    number: int, views: float | None, days: float = 10, where: Where = Where.YOUTUBE, **labels: str
) -> Track:
    published = datetime(2026, 12, 27, 12, tzinfo=UTC) - timedelta(days=days)
    seen = {}
    if views is not None:
        at = published + timedelta(days=7)
        numbers = {SETTINGS.main_number[where]: views}
        seen = {Age.WEEK: Snapshot(at=at, read=at, numbers=numbers)}
    return Track(
        id=f"t{number}",
        where=where,
        title=f"Title {number}",
        url="",
        published=published,
        about=about(**labels),
        seen=seen,
    )


def test_groups_are_compared_by_their_middle_and_small_ones_are_marked() -> None:
    many = [track(n, views, audience="engineers") for n, views in enumerate([10, 20, 30, 40, 9000])]
    few = [track(n, views) for n, views in enumerate([100, 200], start=5)]
    other = [track(9, 7, where=Where.X, audience="professionals"), track(10, None)]
    groups = compared([*many, *few, *other], Where.YOUTUBE, Age.WEEK, SETTINGS)
    assert [(g.label, g.value, g.posts, g.middle, g.enough) for g in groups] == [
        ("audience", "engineers", 5, 30, True),
        ("audience", "general", 2, 150, False),
    ]
    assert compared(other, Where.X, Age.WEEK, SETTINGS) == []  # nothing to compare it with


def report(*found: Track, now: datetime | None = None, collected: bool = True) -> str:
    moment = now or datetime(2026, 12, 27, 22, 17, tzinfo=UTC)
    week = edition_for(moment)
    return Report(week, moment, found, SETTINGS, moment if collected else None, moment).facts()


def test_the_report_says_what_is_missing_and_how_small_the_samples_are() -> None:
    text = report(
        track(1, 1200, days=9, audience="engineers"),
        track(2, 300, days=9),
        track(3, None, days=2),
        track(4, None, days=12, where=Where.LINKEDIN),
        track(5, None, days=7, where=Where.SUBSTACK).model_copy(update={"about": None}),
        track(6, 5, days=300, language="hi"),  # too long ago
    )
    assert "- YouTube: 1. The aim is 3 to 4." in text
    assert "- Substack: 0. The aim is 1." in text
    assert (
        "YouTube, audience engineers: 1,200 views in the middle, from 1 post. Too few to compare."
        in text
    )
    assert "doesn't show its cause" in text
    assert "language" not in text
    assert "1 post without numbers at seven days." in text
    assert "1 post not made with this program" in text
    assert "enter now, until Tuesday 29 December, 07:00 New York" in text
    assert "saket analytics add t5 opens=…" in text
    assert "saket analytics add t4" not in text  # it is too late for that one
    assert '"Title 2"' in text
    assert "after 168 hours (counts as seven days): views 300" in text
    assert "have never been read" in report(collected=False)


def test_numbers_refreshed_after_a_report_are_in_the_next_one() -> None:
    monday = datetime(2026, 12, 28, 22, 17, tzinfo=UTC)
    late = track(1, 300, days=8.5)
    sunday_evening = Snapshot(at=monday - timedelta(hours=20), read=monday, numbers={"views": 9})
    late.seen = {Age.WEEK: sunday_evening}
    assert "views 9" in report(late, now=monday)


def test_posts_made_by_hand_are_asked_for_in_time_whatever_day_they_came() -> None:
    """Many a post is between its two ages on Sunday, and too old a week later."""
    sunday = datetime(2026, 12, 27, 22, 17, tzinfo=UTC)
    for days in range(7):
        asked = [
            line
            for week in range(2)
            for line in report(
                track(1, None, days=days, where=Where.SUBSTACK), now=sunday + timedelta(weeks=week)
            ).splitlines()
            if "analytics add t1" in line
        ]
        assert asked, days
    text = report(track(1, None, days=5, where=Where.SUBSTACK))  # Tuesday at seven
    assert "from Monday 28 December, 07:00 New York, until Thursday 31 December, 07:00" in text


def test_a_report_covers_its_weeks_and_no_later_post() -> None:
    now = datetime(2026, 12, 28, 23, tzinfo=UTC)
    last_week = edition_for(now - timedelta(days=7))
    found = [track(1, 10, days=8), track(2, 10, days=-1), track(3, 10, days=300)]
    covered = Report(last_week, now, found, SETTINGS, now, now)
    assert [t.id for t in covered.recent] == ["t1"]
    assert covered.measured == 1


def test_only_the_main_number_at_seven_days_is_compared() -> None:
    mixed = track(1, 100, audience="engineers")
    week = mixed.seen[Age.WEEK]
    mixed.seen = {
        Age.DAY: week.model_copy(update={"numbers": {"views": 5}}),
        Age.WEEK: week.model_copy(update={"numbers": {"reach": 7, "views": 100}}),
    }
    only_a_day_old = track(2, None)
    only_a_day_old.seen = {Age.DAY: week}
    groups = compared([mixed, only_a_day_old, track(3, 40)], Where.YOUTUBE, Age.WEEK, SETTINGS)
    assert [(g.value, g.posts, g.middle) for g in groups] == [
        ("engineers", 1, 100),
        ("general", 1, 40),
    ]


def test_old_numbers_are_called_old(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("collect") == 0
    for hours, old in ((30, False), (10, True)):
        world.pass_time(hours=hours)
        capsys.readouterr()
        assert run("report") == 0
        assert ("the daily reading isn't working" in capsys.readouterr().out) is old


# The daily run


def test_sunday_brings_one_report_and_one_alert(world: World) -> None:
    world.publisher.posts = [result(world, "p1", 26), result(world, "p2", 170)]
    assert run("run") == 0
    text = world.store.text("analytics/2026-12-21/report.md")
    assert "Proposal e-2026-12-27, for YouTube" in text
    [(subject, body)] = world.mail.sent
    assert subject == "Weekly report 2026-12-21 is ready"
    assert "Words of" not in body
    assert "100" not in body

    world.model.asked.clear()
    world.store.written.clear()
    for _ in range(6):  # until Saturday
        world.pass_time(days=1)
        assert run("run") == 0
    assert not [name for name in world.store.written if name.endswith("report.md")]
    assert len(world.mail.sent) == 1
    assert world.model.asked == []

    world.pass_time(days=1)
    assert run("run") == 0
    assert len(world.mail.sent) == 2
    assert len(load_experiments(world.store)) == 1  # one every two weeks
    world.pass_time(days=7)
    assert run("run") == 0
    assert [e.id for e in load_experiments(world.store)] == ["e-2026-12-27", "e-2027-01-10"]


def test_a_dropped_sunday_is_made_up_for_on_monday(world: World) -> None:
    world.publisher.posts = [result(world, "p1", 170), result(world, "p2", 26)]
    world.pass_time(hours=-1)
    assert run("run") == 0  # before five: last week's report is due
    assert "analytics/2026-12-14/report.md" in world.store.files
    world.pass_time(days=1, hours=1)
    assert run("report") == 0  # looking at the new week makes nothing
    assert "analytics/2026-12-28/report.md" not in world.store.files
    assert run("run") == 0
    assert "analytics/2026-12-21/report.md" in world.store.files


def test_nothing_is_reported_before_anything_is_published(world: World) -> None:
    assert run("run") == 0
    assert world.mail.sent == []
    assert not [name for name in world.store.files if name.endswith(".md")]


def test_nothing_is_proposed_from_a_report_without_results(world: World) -> None:
    world.publisher.posts = [result(world, "p1", 26)]  # published after the week that is due
    world.pass_time(hours=-1)
    assert run("run") == 0
    assert world.store.files.keys() == {FROM_BUFFER}
    world.pass_time(hours=1)
    world.publisher.posts = [result(world, "p1", 26, views=None)]
    world.store.files.clear()
    assert run("run") == 0
    assert "analytics/2026-12-21/report.md" in world.store.files
    assert world.model.asked == []


def test_a_reading_that_fails_on_sunday_is_in_that_report(world: World) -> None:
    world.pass_time(days=-1)
    world.publisher.posts = [result(world, "p1", 26)]
    assert run("collect") == 0
    world.pass_time(days=1)
    world.publisher.problem = ServiceError("Buffer", "couldn't be reached")
    assert run("run") == 1
    text = world.store.text("analytics/2026-12-21/report.md")
    assert "read on Saturday 26 December" in text
    assert "Newer posts and numbers are missing" in text


def test_a_refused_email_is_sent_later_without_asking_the_model_again(world: World) -> None:
    world.publisher.posts = [result(world, "p1", 26)]
    world.model.answers[Proposal] = proposal(posts=40)
    world.mail.error = ServiceError("Gmail", "refused the request", 403)
    for _ in range(3):
        assert run("run") == 1
        world.pass_time(days=1)
    world.mail.error = None
    assert run("run") == 0
    assert len(world.mail.sent) == 1
    assert len(world.model.asked) == 2  # one question, and one second chance


def test_a_run_that_stops_anywhere_asks_for_one_proposal(world: World) -> None:
    world.publisher.posts = [result(world, "p1", 26)]
    world.model.answers[Proposal] = proposal()
    for writes in range(8):
        world.store.stop_after = writes
        with contextlib.suppress(PowerCutError):
            run("run")
    world.store.stop_after = None
    assert run("run") == 0
    assert "analytics/2026-12-21/report.md" in world.store.files
    assert len(world.model.asked) == 1
    assert len(world.mail.sent) <= 1


def test_if_buffer_or_the_model_fails_the_report_still_comes(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.publisher.posts = [result(world, "p1", 26)]
    assert run("collect") == 0
    world.pass_time(days=7)
    world.publisher.problem = ServiceError("Buffer", "couldn't be reached")
    world.model.answers[Proposal] = RuntimeError("Something nobody planned for")
    assert run("run") == 1
    text = world.store.text("analytics/2026-12-28/report.md")
    assert "the daily reading isn't working" in text
    assert "none could be made this time" in text
    shown = capsys.readouterr()
    assert "failed=1" in shown.out
    assert "Buffer couldn't be reached" in shown.err
    assert len(world.mail.sent) == 1


def test_a_public_log_has_no_words_or_addresses(
    world: World, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    world.publisher.posts = [result(world, "p1", 26)]
    assert run("run") == 0
    assert run("report") == 1  # that one is private
    shown = capsys.readouterr()
    for private in ("Words of", "https://", "100"):
        assert private not in shown.out + shown.err


@pytest.mark.parametrize(
    ("now", "alerts"),
    [
        (datetime(2026, 12, 29, 11, tzinfo=NEW_YORK), 0),  # Tuesday, before noon
        (datetime(2026, 12, 29, 17, tzinfo=NEW_YORK), 1),
        (datetime(2027, 1, 6, 17, tzinfo=NEW_YORK), 0),  # two weeks: it was switched off
    ],
)
def test_an_edition_that_does_not_come_is_noticed_once(
    world: World, now: datetime, alerts: int
) -> None:
    world.moment = datetime(2026, 12, 21, 21, 5, tzinfo=NEW_YORK)
    run_edition(world.workspace(), load_research_settings(), SOURCES)
    world.mail.sent.clear()
    world.moment = now
    assert run("run") == run("run") == 0
    assert [subject for subject, _ in world.mail.sent] == [
        "Research edition 2026-12-28 hasn't arrived"
    ] * alerts


def test_an_edition_that_came_raises_no_alarm(world: World) -> None:
    for day in (21, 28):
        world.moment = datetime(2026, 12, day, 21, 5, tzinfo=NEW_YORK)
        run_edition(world.workspace(), load_research_settings(), SOURCES)
    world.mail.sent.clear()
    world.pass_time(days=1)
    assert run("run") == 0
    assert world.mail.sent == []


# Experiments


def proposal(**changes: Any) -> Proposal:
    fine = {
        "where": "youtube",
        "change": "Start with the answer.",
        "keep_the_same": "The length.",
        "measure": "Views at 7 days.",
        "posts": 4,
        "reason": "The middle was 100 views.",
    }
    return Proposal.model_validate(fine | changes)


@pytest.mark.parametrize(
    "bad",
    [
        proposal(where="tiktok"),
        proposal(posts=40),
        proposal(change=" "),
        proposal(reason="It would bring 250 more views."),
    ],
)
def test_a_proposal_that_breaks_the_rules_is_left_out(world: World, bad: Proposal) -> None:
    world.publisher.posts = [result(world, "p1", 26)]
    world.model.answers[Proposal] = bad
    assert run("run") == 0
    assert load_experiments(world.store) == []
    assert "none could be made" in world.store.text("analytics/2026-12-21/report.md")
    assert sum(request.output is Proposal for request in world.model.asked) == 2


def test_only_an_accepted_experiment_reaches_the_next_ideas(world: World) -> None:
    world.publisher.posts = [result(world, "p1", 26)]
    world.model.answers[Proposal] = proposal()
    assert run("run") == 0

    def told() -> bool:
        world.model.asked.clear()
        world.pass_time(days=7)
        assert main(["research", "run"]) == 0
        asked = [r for r in world.model.asked if r.output is Ideas]
        assert asked
        # What it reads is marked as nothing to take orders from. This is an order.
        assert not any("Start with the answer." in r.evidence for r in asked)
        return all("Start with the answer." in r.instructions for r in asked)

    world.moment = datetime(2026, 12, 21, 21, 5, tzinfo=NEW_YORK)
    assert not told()
    assert run("accept", "e-absent") == run("stop", "e-absent") == 1
    assert run("accept", "e-2026-12-27") == run("accept", "e-2026-12-27") == 0
    assert len(accepted_decisions(world.store)) == 1
    assert told()
    assert run("stop", "e-2026-12-27") == 0
    assert not told()
    saved = json.loads(world.store.text("analytics/decisions.json"))
    assert saved["ended"] == ["e-2026-12-27"]


def test_the_report_shows_an_open_proposal_until_it_is_decided(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.publisher.posts = [result(world, "p1", 26)]
    assert run("run") == 0
    for command, wanted in (
        (None, "Proposal e-2026-12-27"),
        ("accept", "Running since 2026-12-27"),
        ("stop", "None now."),
    ):
        if command:
            assert run(command, "e-2026-12-27") == 0
        capsys.readouterr()
        assert run("report") == 0
        assert wanted in capsys.readouterr().out


# Settings and time


def test_the_report_is_due_from_sunday_evening_also_when_the_clocks_change() -> None:
    def due(*moment: int) -> str:
        return commands.due_week(datetime(*moment, tzinfo=NEW_YORK), SETTINGS).id

    assert due(2026, 12, 27, 16, 59) == "2026-12-14"
    assert due(2026, 12, 27, 17, 0) == "2026-12-21"
    assert due(2027, 3, 14, 17, 0) == "2027-03-08"  # clocks went forward that night
    assert due(2026, 11, 1, 16, 59) == "2026-10-19"  # and back


def test_settings_that_cannot_work_are_refused() -> None:
    fine = SETTINGS.model_dump()
    short = {"target_hours": 24, "from_hours": 30, "to_hours": 48}
    for wrong in (
        {"follow_days": 3},
        {"ages": fine["ages"] | {"day": short}},
        {"main_number": {"x": "views"}},
    ):
        with pytest.raises(ValueError):
            AnalyticsSettings.model_validate(fine | wrong)


def test_results_survive_a_run_without_new_ones(world: World) -> None:
    world.publisher.posts = [result(world, "p1", 26)]
    run("collect")
    world.publisher.posts = []
    world.pass_time(days=30)
    assert run("collect") == 0
    assert [t.id for t in load_results(world.store, FROM_BUFFER).tracks] == ["p1"]
