"""Straight to YouTube: what was approved, once. YouTube is a stand-in, not the live service."""

import argparse
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from saket_os.analytics.results import collect
from saket_os.analytics.settings import load_analytics_settings
from saket_os.errors import MissingError
from saket_os.google.commands import run_sign_in
from saket_os.google.settings import YOUTUBE
from saket_os.google.sign_in import Access
from saket_os.http import Http
from saket_os.publishing import send
from saket_os.publishing.posts import (
    About,
    Origin,
    Post,
    Presenter,
    Public,
    Queue,
    State,
    problems,
    save_queue,
)
from saket_os.publishing.settings import (
    ChannelSettings,
    PublishingSettings,
    Route,
    Send,
    Service,
    Visibility,
)
from saket_os.publishing.youtube import YouTubeUploads, about_video
from saket_os.store import checksum
from saket_os.workspace import Workspace
from tests.test_publishing import Studio, settings, studio

__all__ = ["settings", "studio"]  # the fixtures

FILM = bytes(range(256)) * 5000
NAME = "youtube-talk"


@dataclass
class Tube:
    """YouTube's side: sessions, the bytes that arrived, and the videos they became."""

    channel: str = "UC-mine"
    videos: dict[str, dict[str, Any]] = field(default_factory=dict)
    sessions: dict[str, dict[str, Any]] = field(default_factory=dict)
    arrived: dict[str, bytes] = field(default_factory=dict)
    breaks: list[str] = field(default_factory=list)  # what goes wrong with the next pieces
    refuses: int = 0
    asked: list[httpx.Request] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        path = request.url.path
        if path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "short", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer short"
        if path.endswith("/channels"):
            about = {"id": self.channel, "snippet": {"title": "Mine"}}
            return httpx.Response(200, json={"items": [about]})
        if request.method == "GET":
            wanted = request.url.params["id"].split(",")
            found = [self.videos[name] for name in wanted if name in self.videos]
            return httpx.Response(200, json={"items": found})
        if request.method == "POST":
            address = f"https://tube.test/session/{len(self.sessions) + 1}"
            self.sessions[address] = json.loads(request.content)
            self.arrived[address] = b""
            return httpx.Response(200, headers={"Location": address})
        return self.piece(str(request.url), request)

    def piece(self, address: str, request: httpx.Request) -> httpx.Response:
        if self.refuses:
            return httpx.Response(self.refuses)
        wrong = self.breaks.pop(0) if self.breaks and request.content else ""
        if wrong == "half":
            self.arrived[address] += request.content[: len(request.content) // 2]
            raise httpx.ReadError("broken")
        first = request.headers["Content-Range"].removeprefix("bytes ").split("-")[0]
        if request.content:
            assert int(first) == len(self.arrived[address])  # no gap and nothing twice
            self.arrived[address] += request.content
        total = int(request.headers["Content-Range"].rsplit("/", 1)[1])
        if len(self.arrived[address]) < total:
            there = len(self.arrived[address])
            headers = {"Range": f"bytes=0-{there - 1}"} if there else {}
            return httpx.Response(308, headers=headers)
        name = f"video-{address.rsplit('/', 1)[1]}"
        self.videos.setdefault(name, {"id": name, **self.sessions[address]})
        if wrong == "answer":
            raise httpx.ReadError("broken")
        return httpx.Response(200, json=self.videos[name])

    def becomes(self, name: str, **status: str) -> None:
        self.videos[name]["status"] |= status
        self.videos[name]["snippet"] |= {
            "publishedAt": "2026-12-28T20:00:00Z",
            "channelId": self.channel,
        }


@pytest.fixture
def tube(
    studio: Studio, settings: PublishingSettings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Tube:
    made = Tube()
    # One attempt, so that a break is seen by the program and not only by the client.
    http = Http(
        "YouTube",
        httpx.Client(transport=httpx.MockTransport(made)),
        sleep=lambda _: None,
        attempts=1,
    )
    uploads = YouTubeUploads(Access("client", "secret", "long-lived", http), http)
    plain = Workspace.__init__

    def with_tube(self: Workspace, *given: Any, **named: Any) -> None:
        plain(self, *given, **named)
        self.uploader = lambda: uploads

    monkeypatch.setattr(Workspace, "__init__", with_tube)
    monkeypatch.setattr(send, "check_origin", lambda *_: None)  # tested with real videos elsewhere
    settings.channels["youtube"] = ChannelSettings(
        service=Service.YOUTUBE, name="", send=Send.SCHEDULE, through=Route.YOUTUBE
    )
    film = tmp_path / "film.mp4"
    film.write_bytes(FILM)
    post = Post(
        id=NAME,
        public=public(file_checksum=checksum(FILM), account="Mine", destination="UC-mine"),
        origin=Origin(name="talk", version=1, checksum="c"),
        about=About(
            audience="general", format="video", language="English", presenter=Presenter.OWNER
        ),
        made=studio.world.now(),
        file=str(film),
    )
    save_queue(studio.world.store, Queue(posts=[post]))
    return made


def public(**changes: Any) -> Public:
    given: dict[str, Any] = {
        "channel": "youtube",
        "service": Service.YOUTUBE,
        "account": "",
        "destination": "",
        "through": Route.YOUTUBE,
        "send": Send.SCHEDULE,
        "visibility": Visibility.PUBLIC,
        "title": "A talk",
        "text": "Words #AI #Work #AI",
    }
    return Public(**given | changes)


def approve(studio: Studio) -> None:
    assert studio.run("approve", NAME, "--code", studio.post(NAME).code) == 0


def test_an_approved_video_goes_straight_to_youtube_once(
    studio: Studio, tube: Tube, capsys: pytest.CaptureFixture[str]
) -> None:
    assert studio.run("show", NAME) == 0
    assert "straight to YouTube, public" in capsys.readouterr().out
    assert studio.run("send") == 0
    assert not tube.sessions  # nobody approved it
    approve(studio)
    assert studio.run("send") == 0
    assert (studio.post(NAME).state, studio.post(NAME).buffer_id) == (
        State.HANDED_OVER,
        "video-1",
    )
    assert list(tube.arrived.values()) == [FILM]
    assert studio.desk.uploads == [] and studio.desk.posts == {}
    assert studio.run("send") == 0
    assert len(tube.videos) == 1

    tube.becomes("video-1", uploadStatus="processed")
    assert studio.run("check") == 0
    done = studio.post(NAME)
    assert (done.state, done.url) == (
        State.PUBLISHED,
        "https://www.youtube.com/shorts/video-1",
    )
    assert done.published == datetime(2026, 12, 28, 20, tzinfo=UTC)
    said = capsys.readouterr()
    assert "tube.test" not in said.out + said.err  # a session's address is a key


def test_after_a_break_the_rest_is_sent_and_not_the_whole_again(studio: Studio, tube: Tube) -> None:
    approve(studio)
    tube.breaks = ["half"]
    assert studio.run("send") == 1
    assert studio.post(NAME).state is State.UNCERTAIN
    assert not tube.videos
    assert studio.run("send") == 0  # the approval still holds, because nothing was made
    assert studio.post(NAME).state is State.HANDED_OVER
    assert list(tube.arrived.values()) == [FILM]  # one session, no byte twice


def test_a_lost_answer_is_asked_for_and_never_makes_a_second_video(
    studio: Studio, tube: Tube
) -> None:
    approve(studio)
    tube.breaks = ["answer"]
    assert studio.run("send") == 1
    assert (studio.post(NAME).state, len(tube.videos)) == (State.UNCERTAIN, 1)
    assert studio.run("send") == 0
    assert (studio.post(NAME).state, studio.post(NAME).buffer_id) == (
        State.HANDED_OVER,
        "video-1",
    )
    assert (len(tube.videos), len(tube.sessions)) == (1, 1)


def test_a_session_that_is_over_leaves_the_owner_to_look(studio: Studio, tube: Tube) -> None:
    approve(studio)
    tube.breaks = ["half"]
    assert studio.run("send") == 1
    tube.refuses = 404
    assert studio.run("send") == 0  # nothing to send while it isn't known
    assert studio.post(NAME).state is State.UNCERTAIN
    assert studio.run("retry", NAME) == 0
    tube.refuses = 0
    assert not studio.post(NAME).approved
    approve(studio)
    assert studio.run("send") == 0
    assert len(tube.sessions) == 2


def test_a_refused_upload_and_a_changed_post_need_a_new_approval(
    studio: Studio, tube: Tube
) -> None:
    approve(studio)
    tube.refuses = 403
    assert studio.run("send") == 1
    assert (studio.post(NAME).state, studio.post(NAME).approved) == (State.REFUSED, False)
    tube.refuses = 0
    approve(studio)
    tube.breaks = ["half"]
    assert studio.run("send") == 1
    assert studio.run("check") == 0  # a part is there, so nothing was made
    assert studio.run("change", NAME, "--title", "Another title") == 0
    approve(studio)
    assert studio.run("send") == 0
    assert tube.videos["video-3"]["snippet"]["title"] == "Another title"  # not the old session


def test_another_channel_or_a_pause_stops_it(studio: Studio, tube: Tube) -> None:
    approve(studio)
    tube.channel = "UC-another"
    assert studio.run("send") == 1
    assert not studio.post(NAME).approved
    tube.channel = "UC-mine"
    approve(studio)  # shows the other account, so the owner would see it
    assert studio.run("send") == 1
    approve(studio)
    assert studio.run("pause", "--mode", "production") == 0
    assert studio.run("send") == 1
    assert not tube.sessions


def test_what_youtube_is_told_is_what_was_approved() -> None:
    told = about_video(public(made_with_ai=True))
    assert told["snippet"] == {
        "title": "A talk",
        "description": "Words #AI #Work #AI",
        "tags": ["AI", "Work"],
        "categoryId": "28",
    }
    assert told["status"] == {
        "privacyStatus": "public",
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True,
    }
    assert about_video(public(send=Send.DRAFT))["status"]["privacyStatus"] == "private"
    when = datetime(2026, 12, 30, 23, tzinfo=UTC)
    planned = about_video(public(when=when))["status"]
    assert (planned["privacyStatus"], planned["publishAt"]) == ("private", when.isoformat())


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"title": "a < b"}, "no < or >"),
        ({"send": Send.DRAFT, "when": datetime(2026, 12, 30, tzinfo=UTC)}, "can have a time"),
        (
            {"visibility": Visibility.UNLISTED, "when": datetime(2026, 12, 30, tzinfo=UTC)},
            "can have a time",
        ),
    ],
)
def test_what_youtube_would_not_take_is_said_before(changes: dict[str, Any], reason: str) -> None:
    assert not problems(public(file_checksum="c"))
    assert any(reason in found for found in problems(public(file_checksum="c", **changes)))


def test_without_the_sign_in_the_other_posts_are_still_looked_at(
    studio: Studio, tube: Tube, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    approve(studio)
    assert studio.run("send") == 0

    def missing() -> YouTubeUploads:
        raise MissingError("SAKET_YOUTUBE_UPLOAD_TOKEN is missing")

    before = Workspace.__init__

    def without(self: Workspace, *given: Any, **named: Any) -> None:
        before(self, *given, **named)
        self.uploader = missing

    monkeypatch.setattr(Workspace, "__init__", without)
    assert studio.run("check") == 0
    assert studio.post(NAME).state is State.HANDED_OVER
    assert f"{NAME} wasn't looked at" in capsys.readouterr().out
    collect(studio.world.workspace(), load_analytics_settings())  # and Buffer's results are kept
    assert "youtube_uploads_left_out=1" in capsys.readouterr().out


def test_only_youtube_can_be_reached_straight() -> None:
    with pytest.raises(ValueError, match="only the service"):
        ChannelSettings(service=Service.X, name="", send=Send.DRAFT, through=Route.YOUTUBE)


@pytest.mark.parametrize(
    ("status", "state"),
    [
        ({"uploadStatus": "rejected", "rejectionReason": "duplicate"}, State.REFUSED),
        ({"uploadStatus": "deleted"}, State.REMOVED),
        ({"uploadStatus": "processed", "privacyStatus": "private"}, State.HANDED_OVER),
    ],
)
def test_what_became_of_a_video(
    studio: Studio, tube: Tube, status: dict[str, str], state: State
) -> None:
    approve(studio)
    assert studio.run("send") == 0
    tube.becomes("video-1", **status)
    studio.run("check")
    assert studio.post(NAME).state is state


def test_the_numbers_of_our_uploads_join_the_others(studio: Studio, tube: Tube) -> None:
    approve(studio)
    assert studio.run("send") == 0
    tube.becomes("video-1")
    tube.videos["video-1"]["statistics"] = {"viewCount": "120", "commentCount": "0"}
    studio.world.pass_time(hours=24)
    tracks = collect(studio.world.workspace(), load_analytics_settings()).tracks
    [track] = [track for track in tracks if track.id == "video-1"]
    [seen] = track.seen.values()
    assert (track.where, track.about and track.about.audience) == ("youtube", "general")
    assert seen.numbers == {"views": 120, "comments": 0}  # likes are hidden, so they are left out
    assert not seen.unclear


def test_youtube_has_a_sign_in_of_its_own(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("SAKET_GOOGLE_CLIENT_ID=a\nSAKET_GOOGLE_CLIENT_SECRET=b\n")
    asked = []

    def ask(_client: str, _secret: str, scopes: list[str], *_: Any) -> str:
        asked.append(scopes)
        return "uploads"

    run_sign_in(argparse.Namespace(youtube=True), ask, env_file)
    assert asked == [YOUTUBE]
    assert "SAKET_YOUTUBE_UPLOAD_TOKEN=uploads" in env_file.read_text()
    assert "SAKET_GOOGLE_REFRESH_TOKEN" not in env_file.read_text()
