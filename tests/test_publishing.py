"""Publishing: exactly what was approved, once. Buffer is a stand-in, not the live service."""

import argparse
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from saket_os.cli import main
from saket_os.drafts import commands as drafts
from saket_os.drafts.book import load_book
from saket_os.errors import OwnerError, ServiceError, UncertainError
from saket_os.evidence import REMOVED
from saket_os.made_up.media import made_up_recording
from saket_os.publishing import commands, turn
from saket_os.publishing.answers import PostText
from saket_os.publishing.buffer import (
    MOST_BYTES,
    Buffer,
    BufferState,
    Channel,
    RefusedError,
    Result,
    Seen,
    post_input,
    the_channel,
)
from saket_os.publishing.by_hand import as_page
from saket_os.publishing.outdated import out_and_true, withdraw_outdated
from saket_os.publishing.posts import Post, Public, State, load_queue, problems, save_queue
from saket_os.publishing.prepare import suggest_text
from saket_os.publishing.settings import (
    PublishingSettings,
    Send,
    Service,
    Visibility,
    load_publishing_settings,
)
from saket_os.research.edition import run_edition
from saket_os.research.ledger import batch_material, correct
from saket_os.research.settings import load_research_settings
from saket_os.settings import RunMode
from saket_os.video.commands import home, media_from, new_project, render
from saket_os.video.settings import load_video_settings
from saket_os.workspace import Workspace
from tests.test_providers import Service as Connection
from tests.test_research import SOURCES
from tests.world import MemoryStore, PowerCutError, World

X_DRAFT = "x-2026-12-28-x-1"


@dataclass
class Desk:
    """Buffer's side: what it was given and what became of it."""

    posts: dict[str, tuple[str, Public, datetime]] = field(default_factory=dict)
    lose_answer: bool = False
    problem: BaseException | None = None
    uploads: list[bytes] = field(default_factory=list)
    attached: list[str] = field(default_factory=list)  # to the last post, in order
    accounts: str = "c"  # changes when other accounts are connected
    meanwhile: Callable[[], object] = field(default=lambda: None)  # happens during a slow request
    seen: Seen = field(default_factory=lambda: Seen(BufferState.WAITING))
    connected: bool = True
    now: Callable[[], datetime] = field(default=lambda: World().now())

    def channels(self) -> list[Channel]:
        return [
            Channel(f"{self.accounts}-{service}", service, service.title(), working=self.connected)
            for service in ("instagram", "youtube", "twitter", "linkedin")
        ]

    def upload(self, name: str, film: bytes, most_wait_seconds: float) -> str:
        self.uploads.append(film)
        self.meanwhile()
        return f"asset-{len(self.uploads)}"

    def create(self, channel: str, public: Public, assets: Sequence[str]) -> str:
        self.meanwhile()
        self.attached = list(assets)
        if self.problem:
            raise self.problem
        name = f"post-{len(self.posts) + 1}"
        self.posts[name] = (channel, public, self.now())
        if self.lose_answer:
            raise UncertainError("Buffer", "didn't answer")
        return name

    def find(self, channel: str, text: str, since: datetime) -> list[str]:
        return [
            name
            for name, (where, public, made) in self.posts.items()
            if where == channel and public.text == text and made >= since
        ]

    def look(self, post: str) -> Seen:
        return self.seen

    def results(self, since: datetime) -> list[Result]:
        return []


@dataclass
class Studio:
    """The command line in a made-up world."""

    world: World
    desk: Desk

    def run(self, *arguments: str) -> int:
        return main(["publish", *arguments])

    def posts(self) -> list[Post]:
        return load_queue(self.world.store).posts

    def post(self, name: str = X_DRAFT) -> Post:
        return load_queue(self.world.store).find(name)

    def approved(self, name: str = X_DRAFT, *more: str) -> str:
        assert (
            self.run("prepare", name.split("28-")[1], "--channel", name.split("-")[0], *more) == 0
        )
        assert self.run("approve", name, "--code", self.post(name).code) == 0
        assert self.post(name).approved
        return name


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> PublishingSettings:
    """The real settings. A test can change a channel in it."""
    found = load_publishing_settings()
    monkeypatch.setattr(commands, "load_publishing_settings", lambda: found)
    return found


@pytest.fixture
def studio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: PublishingSettings) -> Studio:
    world = World(local=tmp_path)
    desk = Desk(now=world.now)
    world.publisher = desk
    run_edition(world.workspace(), load_research_settings(), SOURCES)
    for module in (commands, drafts):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: world.workspace())
    assert main(["drafts", "create"]) == 0
    return Studio(world, desk)


def rewrite(studio: Studio, draft: str, text: str) -> None:
    book = json.loads(studio.world.store.text("drafts/2026-12-28/drafts.json"))
    [file] = [d["versions"][-1]["file"] for d in book["drafts"] if d["id"] == draft]
    studio.world.store.files[f"drafts/2026-12-28/{file}"] = text.encode()


# Approval


def test_an_approved_post_is_sent_once_and_followed_up(
    studio: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    name = studio.approved()
    assert studio.run("send") == 0
    assert studio.post().state is State.HANDED_OVER
    [(channel, public, _)] = studio.desk.posts.values()
    assert channel == "c-twitter"
    assert public == studio.post().public
    assert public.send is Send.DRAFT  # what the settings start with

    assert studio.run("send") == 0
    assert studio.run("send", name) == 1
    assert studio.run("prepare", "x-1", "--channel", "x") == 1  # it went there already
    assert studio.run("change", name, "--text", "x") == 1
    assert studio.run("drop", name) == 1
    assert len(studio.desk.posts) == 1

    assert studio.run("check") == 0
    assert studio.post().state is State.HANDED_OVER
    studio.desk.seen = Seen(BufferState.PUBLISHED, "https://x.com/p/1", studio.world.now())
    assert studio.run("check") == 0
    assert (studio.post().state, studio.post().url) == (State.PUBLISHED, "https://x.com/p/1")
    capsys.readouterr()
    assert studio.run("list") == 0
    listed = capsys.readouterr().out
    assert "state=published" in listed
    assert public.text not in listed
    assert "x.com" not in listed

    assert studio.run("prepare", "x-1", "--channel", "x", "--again") == 0
    assert [post.id for post in studio.posts()] == [name, f"{name}-2"]


def test_nothing_goes_out_without_approval_of_that_exact_content(studio: Studio) -> None:
    assert studio.run("prepare", "x-1", "--channel", "x") == 0
    assert studio.run("send") == 0
    assert studio.run("send", X_DRAFT) == 1
    assert studio.run("approve", X_DRAFT, "--code", "00000000") == 1
    assert studio.run("approve", X_DRAFT) == 1  # no terminal to ask in
    old = studio.post().code
    assert studio.run("change", X_DRAFT, "--text", "Other words") == 0
    assert studio.run("approve", X_DRAFT, "--code", old) == 1
    assert studio.desk.posts == {}


@pytest.mark.parametrize(
    "change",
    [
        ("--text", "Other words"),
        ("--title", "Another title"),
        ("--at", "2026-12-30 18:00"),
        ("--no-time",),
    ],
)
def test_a_change_ends_the_approval(studio: Studio, change: tuple[str, ...]) -> None:
    studio.approved(X_DRAFT, "--at", "2026-12-29 09:00")
    assert studio.run("change", X_DRAFT, *change) == 0
    assert not studio.post().approved
    assert studio.run("send") == 0
    assert studio.desk.posts == {}


@pytest.mark.parametrize(
    "change",
    [{"send": Send.SCHEDULE}, {"visibility": Visibility.UNLISTED}, None],
)
def test_changed_channel_settings_end_the_approval(
    studio: Studio, settings: PublishingSettings, change: dict[str, Any] | None
) -> None:
    studio.approved()
    if change:
        settings.channels["x"] = settings.channels["x"].model_copy(update=change)
    else:
        del settings.channels["x"]
    assert studio.run("send") == 1
    assert studio.desk.posts == {}
    if change:
        assert not studio.post().approved
        assert studio.run("approve", X_DRAFT, "--code", studio.post().code) == 0
        assert studio.run("send") == 0


def test_another_account_in_buffer_needs_a_new_approval(
    studio: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    studio.approved()
    assert studio.post().public.account == "Twitter"
    studio.desk.accounts = "other"
    assert studio.run("send") == 1
    assert "another account" in capsys.readouterr().err
    assert studio.desk.posts == {}
    assert studio.run("approve", X_DRAFT, "--code", studio.post().code) == 0
    assert studio.run("send") == 0
    assert [where for where, _, _ in studio.desk.posts.values()] == ["other-twitter"]


def test_a_draft_that_changed_or_has_a_corrected_fact_is_not_sent(studio: Studio) -> None:
    studio.approved()
    rewrite(studio, "x-1", "The owner's new words")
    assert studio.run("send") == 1
    studio.approved()  # prepared again, from the new text
    assert studio.post().public.text == "The owner's new words"
    book = json.loads(studio.world.store.text("drafts/2026-12-28/drafts.json"))
    [claims] = [d["versions"][-1]["claims"] for d in book["drafts"] if d["id"] == "x-1"]
    # Straight in the record, as from another computer: no command took the approval back.
    correct(studio.world.workspace(), "2026-12-28", next(iter(claims)), "")
    assert studio.post().approved
    assert studio.run("send") == 1
    assert studio.run("prepare", "x-1", "--channel", "x") == 1
    assert studio.desk.posts == {}


def test_a_time_that_has_passed_needs_a_new_decision(studio: Studio) -> None:
    assert studio.run("prepare", "x-1", "--channel", "x", "--at", "2026-12-28 20:00") == 1
    studio.approved(X_DRAFT, "--at", "2026-12-29 09:00")
    when = studio.post().public.when
    assert when and when.hour == 14  # nine in New York, in UTC
    studio.world.pass_time(days=1)
    assert studio.run("send") == 1
    assert not studio.post().approved
    assert studio.run("change", X_DRAFT, "--at", "2026-12-28 09:00") == 1
    assert studio.desk.posts == {}


def test_the_owner_can_approve_at_the_keyboard(
    studio: Studio, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert studio.run("prepare", "x-1", "--channel", "x") == 0
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _question: "no")
    assert studio.run("approve", X_DRAFT) == 1
    assert not studio.post().approved
    monkeypatch.setattr("builtins.input", lambda _question: "yes")
    capsys.readouterr()
    assert studio.run("approve", X_DRAFT) == 0
    assert studio.post().public.text in capsys.readouterr().out
    assert studio.post().approved


def test_pausing_stops_all_sending(studio: Studio, capsys: pytest.CaptureFixture[str]) -> None:
    studio.approved()
    assert studio.run("pause", "--mode", "production") == 0
    assert studio.run("send") == 1
    assert studio.run("send", X_DRAFT) == 1
    assert "paused" in capsys.readouterr().err
    assert studio.desk.posts == {}
    with pytest.raises(SystemExit):
        studio.run("pause")  # pausing a made-up run by mistake would be dangerous
    assert studio.run("resume", "--mode", "production") == 0
    studio.approved("x-2026-12-28-x-2")
    studio.desk.meanwhile = lambda: studio.run("pause", "--mode", "production")
    assert studio.run("send") == 1  # paused after the first one
    assert len(studio.desk.posts) == 1


# Never twice


def test_a_lost_answer_is_found_in_buffer_and_not_sent_again(studio: Studio) -> None:
    studio.approved()
    studio.desk.lose_answer = True
    assert studio.run("send") == 1
    assert studio.post().state is State.UNCERTAIN
    assert studio.run("prepare", "x-1", "--channel", "x") == 1
    assert studio.run("send") == 0
    assert (studio.post().state, studio.post().buffer_id) == (State.HANDED_OVER, "post-1")
    assert len(studio.desk.posts) == 1


def test_the_attempt_is_saved_before_the_request(studio: Studio) -> None:
    studio.approved()
    states: list[State] = []
    studio.desk.meanwhile = lambda: states.append(studio.post().state)
    assert studio.run("send") == 0
    assert states == [State.SENDING]


def test_no_other_command_changes_the_queue_during_a_send(studio: Studio) -> None:
    studio.approved()
    second = studio.approved("x-2026-12-28-x-2")
    results: list[int] = []

    def others() -> None:
        code = studio.post(second).code
        for command in (
            ("send",),
            ("send", second),
            ("drop", second),
            ("change", second, "--text", "New words"),
            ("approve", second, "--code", code),
            ("prepare", "x-3", "--channel", "x"),
            ("check",),
            ("retry", second),
            ("done", second, "--url", "https://x.test"),
        ):
            results.append(studio.run(*command))

    studio.desk.meanwhile = others
    assert studio.run("send") == 0
    assert set(results) == {1}
    assert len(studio.desk.posts) == 2
    studio.desk.meanwhile = lambda: None
    assert studio.run("send") == 0  # and the lock is gone again


def test_a_power_cut_while_sending_does_not_send_twice(studio: Studio) -> None:
    studio.approved()
    studio.desk.problem = PowerCutError()
    with pytest.raises(PowerCutError):
        studio.run("send")
    assert studio.post().state is State.SENDING
    studio.desk.problem = None
    assert studio.run("send") == 0
    assert studio.post().state is State.UNCERTAIN
    assert studio.desk.posts == {}  # it isn't there, and only the owner may decide to try again
    assert studio.run("check") == 1

    assert studio.run("retry", X_DRAFT) == 0
    assert not studio.post().approved
    assert studio.run("retry", X_DRAFT) == 1
    assert studio.run("approve", X_DRAFT, "--code", studio.post().code) == 0
    assert studio.run("send") == 0
    assert len(studio.desk.posts) == 1


@pytest.mark.parametrize("a_day_later", [True, False])
def test_an_older_post_with_the_same_words_is_not_taken_for_a_lost_one(
    studio: Studio, a_day_later: bool
) -> None:
    studio.approved()
    studio.run("send")
    if a_day_later:
        studio.world.pass_time(days=1)
        queue = load_queue(studio.world.store)
        queue.posts[0].buffer_id = "forgotten"
        save_queue(studio.world.store, queue)
    assert studio.run("prepare", "x-1", "--channel", "x", "--again") == 0
    again = f"{X_DRAFT}-2"
    assert studio.run("approve", again, "--code", studio.post(again).code) == 0
    studio.desk.problem = UncertainError("Buffer", "didn't answer")
    assert studio.run("send") == 1
    assert studio.run("check") == 1
    assert studio.post(again).state is State.UNCERTAIN
    # The owner finds it there, and says so.
    assert studio.run("done", again, "--url", "https://x.com/2") == 0
    assert studio.post(again).state is State.PUBLISHED


def test_a_refusal_needs_a_new_approval_and_waiting_does_not(
    studio: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    studio.approved()
    for problem in (
        ServiceError("Buffer", "wants us to slow down", 429),
        ServiceError("Buffer", "couldn't be reached"),
    ):
        studio.desk.problem = problem
        assert studio.run("send") == 1
        assert studio.post().approved
    studio.desk.problem = RefusedError("a private reason")
    assert studio.run("send") == 1
    shown = capsys.readouterr()
    assert "a private reason" not in shown.out + shown.err
    assert studio.post().state is State.REFUSED
    assert not studio.post().approved
    assert studio.run("show", X_DRAFT) == 0
    assert "a private reason" in capsys.readouterr().out
    studio.desk.problem = None
    assert studio.run("send") == 0
    assert studio.desk.posts == {}
    assert studio.run("approve", X_DRAFT, "--code", studio.post().code) == 0
    assert studio.run("send") == 0
    assert len(studio.desk.posts) == 1


def test_one_post_that_fails_does_not_stop_the_others(studio: Studio) -> None:
    studio.approved()
    second = studio.approved("x-2026-12-28-x-2")
    rewrite(studio, "x-1", "Changed")
    assert studio.run("send") == 1
    assert studio.post(second).state is State.HANDED_OVER
    assert studio.post().state is State.PREPARED


def test_a_failed_or_deleted_post_is_noticed(studio: Studio) -> None:
    studio.approved()
    studio.run("send")
    studio.desk.seen = Seen(BufferState.FAILED, problem="The account was signed out")
    assert studio.run("check") == 1
    assert studio.post().problem == "The account was signed out"
    assert not studio.post().approved
    second = studio.approved("x-2026-12-28-x-2")
    studio.run("send", second)
    studio.desk.seen = Seen(BufferState.GONE)
    assert studio.run("check") == 0
    assert studio.post(second).state is State.REMOVED
    assert studio.run("prepare", "x-2", "--channel", "x") == 0  # so it may go again


def test_a_channel_to_be_connected_again_keeps_the_approval(studio: Studio) -> None:
    studio.approved()
    studio.desk.connected = False
    assert studio.run("send") == 1
    assert studio.post().approved
    assert studio.run("prepare", "x-2", "--channel", "x") == 1


# What may be published


def public(**changes: Any) -> Public:
    fine = {
        "channel": "youtube",
        "service": Service.YOUTUBE,
        "account": "Me",
        "destination": "c-youtube",
        "send": Send.DRAFT,
        "visibility": Visibility.PUBLIC,
        "title": "T",
        "text": "Words",
        "file_checksum": "x",
    }
    return Public.model_validate(fine | changes)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({}, None),
        ({"text": "I think [Your take: what?]"}, "fill in"),
        ({"text": f"It costs {REMOVED}"}, "fill in"),
        ({"title": f"Save {REMOVED}"}, "fill in"),
        ({"text": " "}, "no text"),
        ({"title": ""}, "title"),
        ({"title": "x" * 101}, "title"),
        ({"file_checksum": ""}, "needs a video"),
        ({"service": Service.X, "text": "x" * 281}, "281 characters"),
        ({"service": Service.X, "text": "x" * 250 + " https://example.com/" + "y" * 99}, None),
    ],
)
def test_what_a_post_must_have(change: dict[str, Any], reason: str | None) -> None:
    found = problems(public(**change))
    assert bool(found) == bool(reason)
    assert reason is None or reason in found[0]


def test_a_piece_goes_only_where_it_fits(studio: Studio) -> None:
    for piece, channel in (
        ("x-1", "youtube"),
        ("substack", "x"),
        ("absent", "x"),
        ("x-1", "absent"),
        ("../x", "x"),
    ):
        assert studio.run("prepare", piece, "--channel", channel) == 1
    assert studio.posts() == []


def test_a_dry_run_publishes_nothing(studio: Studio, monkeypatch: pytest.MonkeyPatch) -> None:
    studio.approved()
    workspace = studio.world.workspace()
    workspace.mode = RunMode.DRY_RUN
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: workspace)
    assert studio.run("send") == 1
    workspace.publisher = lambda: pytest.fail("a dry run needs no Buffer key to prepare")
    assert studio.run("prepare", "x-2", "--channel", "x") == 0
    assert studio.desk.posts == {}


# By hand


def test_a_newsletter_is_copied_as_a_page_and_marked_when_done(
    studio: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    assert studio.run("prepare", "substack", "--channel", "substack") == 1  # [Your take: …]
    finished = "# Big news\n\nIt is out. ([Site](https://example.com/a))\n\n- One\n- Two\n"
    rewrite(studio, "substack", finished)
    assert studio.run("prepare", "substack", "--channel", "substack") == 0
    [post] = studio.posts()
    assert not post.public.text.startswith("# ")
    assert studio.run("approve", post.id, "--code", post.code) == 1  # there is nothing to send
    capsys.readouterr()
    assert studio.run("copy", post.id) == 0
    page = Path(capsys.readouterr().out.strip().splitlines()[-1]).read_text()
    assert f"<h1>{post.public.title}</h1>" in page
    assert '<a href="https://' in page
    assert studio.run("send") == 0
    assert studio.run("done", post.id, "--url", "ftp://x") == 1
    assert studio.run("done", post.id, "--url", "https://x.test/1", "--at", "2030-01-01") == 1
    assert studio.run("done", post.id, "--url", "https://x.test/1", "--at", "2026-12-28 20:00") == 0
    assert studio.posts()[0].state is State.PUBLISHED
    assert studio.posts()[0].published == datetime.fromisoformat("2026-12-28T20:00-05:00")
    assert studio.desk.posts == {}


def test_a_post_by_hand_is_printed_ready_to_paste(
    studio: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    assert studio.run("prepare", "linkedin-1", "--channel", "linkedin") == 0
    [post] = studio.posts()
    capsys.readouterr()
    assert studio.run("copy", post.id) == 0
    assert capsys.readouterr().out == f"{post.public.text}\n"
    studio.approved()
    assert studio.run("copy", X_DRAFT) == 1
    assert studio.run("done", X_DRAFT, "--url", "https://x.com/1") == 1
    assert studio.run("drop", post.id) == 0
    assert studio.run("change", X_DRAFT) == 1


def test_a_page_never_runs_what_the_text_contains() -> None:
    text = "## A <b>\n\nOne\ntwo [a & b](https://x.test/?a=1&b=2)\n\n- <script>x</script>\n- y"
    page = as_page("<T>", text)
    assert "<script>" not in page
    assert "<h2>A &lt;b&gt;</h2>" in page
    assert 'One<br>two <a href="https://x.test/?a=1&amp;b=2">a &amp; b</a>' in page
    assert "<li>y</li>" in page
    assert "<h1>&lt;T&gt;</h1>" in page


def test_times_are_new_york_times() -> None:
    assert commands.moment("2026-12-30 18:00").isoformat() == "2026-12-30T18:00:00-05:00"
    assert commands.moment("2026-07-01 18:00").isoformat() == "2026-07-01T18:00:00-04:00"
    with pytest.raises(argparse.ArgumentTypeError, match="clocks skip"):
        commands.moment("2027-03-14 02:30")
    assert commands.moment("2026-12-30T18:00+00:00").utcoffset() == timedelta(0)
    with pytest.raises(argparse.ArgumentTypeError):
        commands.moment("tomorrow")


# Videos


@pytest.mark.slow
def test_a_video_goes_out_with_the_file_that_was_approved(
    studio: Studio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    frame = load_video_settings().frame.model_copy(update={"width": 270, "height": 480})
    small = load_video_settings().model_copy(update={"frame": frame})
    workspace = studio.world.workspace()
    recording = made_up_recording(tmp_path / "talk.mp4", size="270x480")
    source = media_from(recording, "avatar", made_with_ai=True)
    project = new_project(workspace, source, "talk", small, plain=True)
    render(workspace, project, project.latest, small)

    assert studio.run("prepare", "talk", "--channel", "substack") == 1
    assert studio.run("prepare", "talk", "--channel", "youtube", "--audience", "engineers") == 0
    [post] = studio.posts()
    assert post.public.made_with_ai
    assert (post.about.presenter, post.about.audience) == ("avatar", "engineers")
    assert studio.run("approve", post.id, "--code", post.code) == 0
    file = home(workspace, "talk") / "v1" / "captioned.mp4"
    film = file.read_bytes()
    file.write_bytes(b"another film")
    assert studio.run("send") == 1
    file.write_bytes(film)
    channels = studio.desk.channels

    def swapped() -> list[Channel]:
        file.write_bytes(b"another film")  # after the first look at the file
        return channels()

    monkeypatch.setattr(studio.desk, "channels", swapped)
    assert studio.run("send") == 1
    assert studio.desk.uploads == []
    monkeypatch.setattr(studio.desk, "channels", channels)
    file.write_bytes(film)
    studio.desk.problem = ServiceError("Buffer", "couldn't be reached")
    assert studio.run("send") == 1
    studio.desk.problem = None
    assert studio.run("send") == 0
    assert studio.desk.uploads == [film]  # once, though it was tried twice

    at = ("--at", "2026-12-28 21:30")
    assert studio.run("prepare", "talk", "--channel", "instagram", "--text", "Words", *at) == 0
    reel = studio.posts()[-1]
    assert reel.public.text == "Words"
    for change in (
        lambda: studio.run("pause", "--mode", "production"),
        lambda: studio.world.pass_time(hours=1),
    ):
        assert studio.run("approve", reel.id, "--code", studio.post(reel.id).code) == 0
        studio.desk.meanwhile = change
        assert studio.run("send") == 1  # it changed while the video was being uploaded
        studio.desk.meanwhile = lambda: None
        assert studio.run("resume", "--mode", "production") == 0
        queue = load_queue(studio.world.store)
        queue.posts[-1].uploaded = {}
        save_queue(studio.world.store, queue)
    assert len(studio.desk.posts) == 1
    listed = json.loads(studio.world.store.text("videos/talk/manifest.json"))["versions"][0][
        "posts"
    ]
    assert (listed[0]["channel"], listed[0]["state"]) == ("youtube", "handed_over")


@pytest.mark.parametrize(
    "bad",
    [
        PostText(title="T", text="It saves 90 percent"),
        PostText(title="I tested it", text="Fine words"),
        PostText(title="T", text="x" * 5000),
    ],
)
def test_suggested_text_says_only_what_the_video_says(bad: PostText) -> None:
    world = World()
    heard = ["The paid plan costs 20 dollars."]
    world.model.answers[PostText] = bad
    with pytest.raises(OwnerError, match="--text"):
        suggest_text(world.workspace(), heard, Service.YOUTUBE, "youtube", "English")
    world.model.answers[PostText] = PostText(title="20 dollars", text="See https://x.test now")
    good = suggest_text(world.workspace(), heard, Service.YOUTUBE, "youtube", "English")
    assert "https" not in good.text


# Our side of Buffer's documented contract


def answer(data: Any) -> httpx.Response:
    return httpx.Response(200, json={"data": data})


def buffer(*answers: httpx.Response | Exception) -> tuple[Buffer, Connection]:
    connection = Connection(*answers)
    return Buffer("secret-key", connection.http, lambda _: None, "org"), connection


def test_buffer_requests_match_its_documentation() -> None:
    client, sent = buffer(answer({"createPost": {"post": {"id": "p1", "status": "draft"}}}))
    when = datetime.fromisoformat("2026-12-30T23:00:00+00:00")
    assert client.create("c1", public(when=when, made_with_ai=True), ["a1"]) == "p1"
    request = sent.requests[0]
    assert (request.method, str(request.url)) == ("POST", "https://api.buffer.com")
    assert request.headers["Authorization"] == "Bearer secret-key"
    given = sent.sent(0)["variables"]["input"]
    assert given == {
        "channelId": "c1",
        "text": "Words",
        "schedulingType": "automatic",
        "saveToDraft": True,
        "needsApproval": False,
        "assets": [{"video": {"id": "a1"}}],
        "mode": "customScheduled",
        "dueAt": "2026-12-30T23:00:00+00:00",
        "metadata": {
            "youtube": {
                "title": "T",
                "categoryId": "28",
                "type": "short",
                "privacy": "public",
                "madeForKids": False,
                "isAiGenerated": True,
            }
        },
    }
    assert "secret-key" not in repr(client)
    plain = post_input("c", public(service=Service.X, send=Send.SCHEDULE), [])
    assert (plain["mode"], plain["assets"], plain["saveToDraft"]) == ("addToQueue", [], False)
    assert "metadata" not in plain
    reel = post_input("c", public(service=Service.INSTAGRAM), ["a"])
    assert reel["metadata"] == {"instagram": {"type": "reel", "shouldShareToFeed": True}}
    labelled = post_input("c", public(service=Service.X, made_with_ai=True), [])
    assert labelled["metadata"] == {"twitter": {"isAiGenerated": True}}


def failed(code: str) -> httpx.Response:
    error = {"message": "private words", "extensions": {"code": code}}
    return httpx.Response(200, json={"errors": [error], "data": None})


def said(kind: str) -> httpx.Response:
    return answer({"createPost": {"__typename": kind, "message": "private words"}})


@pytest.mark.parametrize(
    ("given", "kind"),
    [
        (httpx.ReadTimeout("lost"), UncertainError),
        (httpx.Response(502), UncertainError),
        (httpx.Response(200, content=b"<html>"), UncertainError),
        (httpx.Response(200, json={"data": None}), UncertainError),
        (answer({"createPost": {}}), UncertainError),
        (failed("UNEXPECTED"), UncertainError),
        (failed("GRAPHQL_VALIDATION_FAILED"), RefusedError),
        (failed("FORBIDDEN"), ServiceError),
        (failed("RATE_LIMIT_EXCEEDED"), ServiceError),
        (httpx.Response(429), ServiceError),
        (said("InvalidInputError"), RefusedError),
        (said("LimitReachedError"), RefusedError),
        (said("UnexpectedError"), UncertainError),
        (said("RestProxyError"), UncertainError),
        (said("SomethingNew"), UncertainError),
    ],
)
def test_only_a_clear_refusal_counts_as_not_sent(
    given: httpx.Response | Exception, kind: type[Exception]
) -> None:
    client, sent = buffer(given)
    with pytest.raises(ServiceError) as caught:
        client.create("c1", public(), ["a1"])
    assert type(caught.value) is kind
    assert "private words" not in str(caught.value)
    assert len(sent.requests) == 1  # never repeated by the connection


def test_an_upload_waits_until_buffer_can_use_it() -> None:
    client, sent = buffer(
        httpx.Response(201, json={"id": "a1", "status": "processing"}),
        answer({"assets": [{"id": "a1", "status": "processing"}]}),
        answer({"assets": [{"id": "a1", "status": "ready"}]}),
    )
    assert client.upload("captioned.mp4", b"film", 60) == "a1"
    request = sent.requests[0]
    assert str(request.url) == "https://uploads.buffer.com/uploads"
    assert request.headers["Upload-Length"] == "4"
    assert request.headers["Upload-Metadata"] == "filename Y2FwdGlvbmVkLm1wNA==,organizationId b3Jn"
    assert request.content == b"film"

    client, _ = buffer(httpx.Response(201, json={"id": "a1", "status": "failed"}))
    with pytest.raises(ServiceError, match="process"):
        client.upload("captioned.mp4", b"film", 60)
    with pytest.raises(ServiceError, match="100 MB"):
        client.upload("captioned.mp4", bytes(MOST_BYTES + 1), 60)


def page(nodes: list[dict[str, Any]], after: str | None = None) -> httpx.Response:
    info = {"hasNextPage": after is not None, "endCursor": after}
    return answer({"posts": {"edges": [{"node": node} for node in nodes], "pageInfo": info}})


def test_posts_are_found_by_their_words_and_time_across_pages() -> None:
    def node(name: str, text: str, hour: int) -> dict[str, Any]:
        return {"id": name, "text": text, "createdAt": f"2026-12-28T{hour:02d}:00:00.000Z"}

    client, sent = buffer(
        page([node("old", "Same words", 1), node("other", "Different", 12)], "next"),
        page([node("new", "Same  words\n", 12)]),
    )
    since = datetime.fromisoformat("2026-12-28T12:01:00+00:00")
    assert client.find("c1", "Same words", since) == ["new"]
    assert sent.sent(1)["variables"]["after"] == "next"
    asked = sent.sent(0)["variables"]["input"]["filter"]
    assert asked["channelIds"] == ["c1"]
    assert {"draft", "scheduled", "sent", "error"} <= set(asked["status"])


def test_what_became_of_a_post() -> None:
    client, _ = buffer(
        answer({"post": {"status": "scheduled"}}),
        answer(
            {
                "post": {
                    "status": "sent",
                    "externalLink": "https://x.com/1",
                    "sentAt": "2026-12-28T10:00:00Z",
                }
            }
        ),
        answer({"post": {"status": "error", "error": {"message": "Signed out"}}}),
        failed("NOT_FOUND"),
        failed("UNAUTHORIZED"),
    )
    assert client.look("p").state is BufferState.WAITING
    sent = client.look("p")
    assert (sent.state, sent.url) == (BufferState.PUBLISHED, "https://x.com/1")
    assert client.look("p").problem == "Signed out"
    assert client.look("p").state is BufferState.GONE
    with pytest.raises(ServiceError, match="key"):
        client.look("p")


def test_results_hold_the_numbers_buffer_has() -> None:
    node = {
        "id": "p1",
        "text": "Words",
        "channelId": "c1",
        "sentAt": "2026-12-20T10:00:00Z",
        "externalLink": None,
        "metrics": [
            {"type": "views", "value": 120},
            {"type": "saves", "value": None},
            {"type": "reach", "value": 0},
        ],
        "metricsUpdatedAt": "2026-12-27T01:00:00Z",
    }
    client, _ = buffer(page([node, node | {"sentAt": None}]))
    [result] = client.results(datetime.fromisoformat("2026-12-01T00:00:00+00:00"))
    assert result.numbers == {"views": 120}
    assert result.unclear == ("reach",)
    assert result.updated and result.updated.day == 27


def test_channels_and_the_choice_between_them() -> None:
    connection = Connection(
        answer({"account": {"organizations": [{"id": "org-1"}]}}),
        answer(
            {
                "channels": [
                    {
                        "id": "c1",
                        "name": "ai",
                        "displayName": "AI",
                        "service": "twitter",
                        "isLocked": False,
                        "isDisconnected": True,
                    }
                ]
            }
        ),
    )
    [found] = Buffer("k", connection.http).channels()
    assert found == Channel("c1", "twitter", "AI", working=False)
    assert connection.sent(1)["variables"]["input"] == {"organizationId": "org-1"}
    fine, other = (Channel(n, "twitter", n, working=True) for n in ("one", "two"))
    assert the_channel([fine, other], Service.X, "two") == other
    for channels, name, reason in (
        ([fine, other], "", "several"),
        ([fine], "absent", "no twitter channel"),
        ([found], "", "connected again"),
    ):
        with pytest.raises(ServiceError, match=reason):
            the_channel(channels, Service.X, name)


def test_the_channels_command_shows_what_buffer_has(
    studio: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    studio.desk.connected = False
    assert studio.run("channels") == 0
    assert re.search(r"twitter: Twitter \(must be connected again\)", capsys.readouterr().out)


def test_one_computer_at_a_time_publishes(
    studio: Studio, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two computers and GitHub, which share only Drive."""
    name = studio.approved()
    here = studio.world.local
    results: list[int] = []

    def elsewhere() -> None:
        studio.desk.meanwhile = lambda: None
        studio.world.local = here / "another-computer"
        results.append(studio.run("send"))
        results.append(studio.run("drop", name))
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        monkeypatch.setenv("GITHUB_JOB", "send")
        results.append(studio.run("send"))
        monkeypatch.delenv("GITHUB_ACTIONS")
        studio.world.local = here

    studio.desk.meanwhile = elsewhere
    assert studio.run("send") == 0
    assert results == [1, 1, 1]
    assert "Another computer, or GitHub, is publishing now" in capsys.readouterr().err
    assert len(studio.desk.posts) == 1
    studio.world.local = here / "another-computer"
    assert studio.run("check") == 0  # the turn was given back


def test_a_turn_that_was_never_given_back_ends_by_itself(studio: Studio) -> None:
    name = studio.approved()
    until = (studio.world.now() + turn.LONGEST).isoformat()
    left = json.dumps({"until": until}).encode()
    studio.world.store.files["publishing/turn-github-send.json"] = left
    assert studio.run("send", name) == 1
    assert not studio.desk.posts
    studio.world.pass_time(minutes=46)
    assert studio.run("send", name) == 0
    assert len(studio.desk.posts) == 1


def test_of_two_that_start_together_at_most_one_goes(
    studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each says so first and looks afterwards. The other says so in between."""
    studio.approved()
    until = (studio.world.now() + turn.LONGEST).isoformat()

    def other_starts(_seconds: float) -> None:
        path = "publishing/turn-computer-other.json"
        studio.world.store.files[path] = json.dumps({"until": until}).encode()

    monkeypatch.setattr(turn.time, "sleep", other_starts)
    assert studio.run("send") == 1
    assert not studio.desk.posts


def test_a_run_that_read_the_list_earlier_does_not_bring_an_approval_back(studio: Studio) -> None:
    """Two runs on GitHub: a command read the list, then a post went out, then it saves."""
    name = studio.approved()
    store = studio.world.store
    earlier = load_queue(store)
    assert studio.run("prepare", "x-2", "--channel", "x") == 0
    assert studio.run("send", name) == 0
    earlier.posts[0].problem = "it looked at this one"  # also if it changed the same post
    save_queue(store, earlier)
    assert [post.state for post in studio.posts()] == [State.HANDED_OVER, State.PREPARED]
    assert studio.run("send") == 0
    assert len(studio.desk.posts) == 1
    assert earlier.posts[0].state is State.HANDED_OVER  # and the run itself knows now


def test_two_runs_that_change_one_post_ask_again(studio: Studio) -> None:
    name = studio.approved()
    store = studio.world.store
    sending = load_queue(store)
    assert studio.run("change", name, "--text", "New words") == 0
    sending.find(name).uploaded["a"] = "asset-1"
    save_queue(store, sending)
    assert not studio.post(name).approved_code
    sending = load_queue(store)
    sending.find(name).uploaded["b"] = "asset-2"
    assert studio.run("drop", name) == 0
    save_queue(store, sending)
    assert studio.posts() == []


class Unreachable(MemoryStore):
    """Drive, on a day when it doesn't give one kind of file."""

    broken = ""

    def read(self, path: str) -> bytes | None:
        if self.broken and path.endswith(self.broken):
            raise ServiceError("Google Drive", "refused the request", 503)
        return super().read(path)


def test_an_outage_ends_no_approval_and_calls_nothing_wrong(
    studio: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    name = studio.approved()
    studio.world.store = store = Unreachable(studio.world.store.files)
    store.broken = "sources.jsonl"
    with pytest.raises(ServiceError):
        withdraw_outdated(studio.world.workspace())
    assert studio.run("list") == 1
    assert "has changed" not in capsys.readouterr().out
    assert studio.run("send", name) == 1  # it can't be checked, so it isn't sent
    assert not studio.desk.posts
    store.broken = ""
    book = store.files["drafts/2026-12-28/drafts.json"]
    store.files["drafts/2026-12-28/drafts.json"] = b"{"
    with pytest.raises(OwnerError, match="damaged"):
        withdraw_outdated(studio.world.workspace())
    store.files["drafts/2026-12-28/drafts.json"] = book
    assert studio.post(name).approved
    assert studio.run("send", name) == 0
    assert len(studio.desk.posts) == 1
    store.broken = "sources.jsonl"  # nor does it call a post wrong that is out already
    with pytest.raises(ServiceError):
        out_and_true(studio.world.workspace())


def test_a_correction_is_saved_even_if_the_posts_cannot_be_looked_at(
    studio: Studio, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    studio.approved()
    [claim, *_] = load_book(studio.world.store, "2026-12-28").find("x-1").latest.claims

    def refused(_workspace: Workspace) -> int:
        raise ServiceError("Google Drive", "refused the request", 503)

    seen = iter([out_and_true, refused])
    monkeypatch.setattr(drafts, "out_and_true", lambda w: next(seen)(w))
    assert main(["drafts", "correct", claim, "--withdraw"]) == 1
    said = capsys.readouterr().out
    assert "The correction is saved" in said and "Look yourself" in said
    assert claim not in batch_material(studio.world.store, "2026-12-28").claims


def test_a_post_that_is_out_is_named_even_if_another_computer_is_publishing(
    studio: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    name = studio.approved()
    assert studio.run("send") == 0
    studio.approved("x-2026-12-28-x-2")
    until = (studio.world.now() + turn.LONGEST).isoformat()
    left = json.dumps({"until": until}).encode()
    studio.world.store.files["publishing/turn-github-send.json"] = left
    [claim, *_] = load_book(studio.world.store, "2026-12-28").find("x-1").latest.claims
    main(["drafts", "correct", claim, "--withdraw"])
    said = capsys.readouterr().out
    assert f"{name} is already at its channel" in said and "The correction is saved" in said


def test_a_turn_that_ran_out_during_an_upload_is_asked_for_again(
    studio: Studio, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A laptop that slept, or a slow upload. Meanwhile GitHub began."""
    studio.approved()
    real = commands.Sender._files

    def slow(sender: Any, post: Post) -> Any:
        studio.world.pass_time(minutes=50)
        until = (studio.world.now() + turn.LONGEST).isoformat()
        files = studio.world.store.files
        files["publishing/turn-github-send.json"] = json.dumps({"until": until}).encode()
        return real(sender, post)

    monkeypatch.setattr(commands.Sender, "_files", slow)
    assert studio.run("send") == 1
    assert not studio.desk.posts
    assert "is publishing now" in capsys.readouterr().err


def test_two_computers_with_the_same_name_are_told_apart(
    studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    studio.approved()
    results: list[int] = []

    def twin() -> None:
        studio.desk.meanwhile = lambda: None
        monkeypatch.setattr(turn.uuid, "getnode", lambda: 2)
        monkeypatch.setattr(turn, "_lock", lambda _file: None)  # its own disk
        results.append(studio.run("send"))
        monkeypatch.setattr(turn.uuid, "getnode", lambda: 1)

    monkeypatch.setattr(turn.uuid, "getnode", lambda: 1)
    studio.desk.meanwhile = twin
    assert studio.run("send") == 0
    assert results == [1]
    assert len(studio.desk.posts) == 1


def test_a_long_list_reads_each_file_once(studio: Studio) -> None:
    for number in range(1, 5):
        studio.approved(f"x-2026-12-28-x-{number}")
    assert studio.run("send") == 0
    read: list[str] = []

    class Counting(MemoryStore):
        def read(self, path: str) -> bytes | None:
            read.append(path)
            return super().read(path)

    studio.world.store = Counting(studio.world.store.files)
    assert len(out_and_true(studio.world.workspace())) == 4
    assert read.count("editions/2026-12-28/sources.jsonl") == 1


def test_a_list_shows_an_approval_only_while_it_counts(
    studio: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    name = studio.approved()
    assert studio.run("list") == 0
    assert "approved=True" in capsys.readouterr().out
    rewrite(studio, "x-1", "Something else")
    assert studio.run("list") == 0
    said = capsys.readouterr().out
    assert "approved=True" not in said and f"{name}: what it was made from has changed" in said
    assert studio.post().approved  # looking changes nothing. Sending refuses


def test_a_damaged_record_is_named_without_its_content(studio: Studio) -> None:
    studio.world.store.files["publishing/queue.json"] = b'{"posts": [{"id": "my private words"'
    with pytest.raises(OwnerError, match=r"publishing/queue\.json is damaged") as error:
        studio.posts()
    assert "private words" not in str(error.value) and error.value.__cause__ is None
