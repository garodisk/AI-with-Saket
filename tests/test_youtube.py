"""Which videos are offered, how much of them is watched, and which headlines are shown."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import httpx

from saket_os.errors import OwnerError
from saket_os.evidence import Access, SourceKind, source_id
from saket_os.providers import Request
from saket_os.research.answers import VideoNote, VideoNotes
from saket_os.research.collect import Candidate, GapReason
from saket_os.research.settings import Feed, load_research_settings
from saket_os.research.shortlist import about, shortlist
from saket_os.research.steps import Reader
from saket_os.research.youtube import ChosenVideos, LiveYouTube, VideoFacts, choose_videos
from tests.test_providers import Service
from tests.world import World

SETTINGS = load_research_settings()
NOW = World().now()


def item(name: str, kind: SourceKind = SourceKind.VIDEO, **more: Any) -> Candidate:
    url = f"https://www.youtube.com/watch?v={name:0>11}"
    if kind is not SourceKind.VIDEO:
        url = f"https://news.test/{name}"
    given: dict[str, Any] = {
        "id": source_id(url),
        "url": url,
        "title": f"AI story {name}",
        "publisher": "Channel",
        "author": "",
        "published": NOW - timedelta(days=2),
        "observed": NOW,
        "kind": kind,
        "snippet": "",
    }
    return Candidate(**(given | more))


@dataclass
class Facts:
    known: dict[str, VideoFacts] = field(default_factory=dict)

    def facts(self, ids: Sequence[str]) -> dict[str, VideoFacts]:
        return {name: self.known[name] for name in ids if name in self.known}


def choose(facts: dict[str, VideoFacts], items: Sequence[Candidate]) -> ChosenVideos:
    known = {f"{name:0>11}": about for name, about in facts.items()}
    return choose_videos(lambda: Facts(known), items, SETTINGS.videos, NOW)


def test_youtube_is_asked_for_lengths_fifty_at_a_time_with_the_key_out_of_the_address() -> None:
    def video(name: str, length: str, **more: Any) -> dict[str, Any]:
        return {"id": name, "contentDetails": {"duration": length}} | more

    first = [
        video("a", "PT1H2M30S", statistics={"viewCount": "7"}),
        video("b", "P0D", snippet={"liveBroadcastContent": "upcoming"}),
    ]
    service = Service(
        httpx.Response(200, json={"items": first}), httpx.Response(200, json={"items": []})
    )
    found = LiveYouTube("secret", service.http).facts([str(number) for number in range(51)])
    assert found == {"a": VideoFacts(62.5, 7, True), "b": VideoFacts(0, None, False)}
    assert len(service.requests) == 2
    assert all("secret" not in str(request.url) for request in service.requests)


def test_the_most_watched_come_first_without_clips_streams_or_a_flood_from_one_channel() -> None:
    items = [item(name) for name in "12345"]
    items += [item("6", publisher="Other"), item("7"), item("8", publisher="Other")]
    facts = {name: VideoFacts(20, int(name) * 1000, True) for name in "1234"}
    facts |= {
        "5": VideoFacts(0.8, 9_000_000, True),
        "6": VideoFacts(20, 10, True),
        "7": VideoFacts(0, 0, False),
        "8": VideoFacts(20, None, True),
    }
    chosen = choose(facts, items)
    names = {one.id: one.url[-1] for one in items}
    assert [names[name] for name in chosen.ids] == ["4", "3", "2", "6", "8"]


def test_without_a_key_every_video_stays_and_the_gap_is_named() -> None:
    def missing() -> Facts:
        raise OwnerError("SAKET_YOUTUBE_API_KEY is missing")

    chosen = choose_videos(missing, [item("1")], SETTINGS.videos, NOW)
    assert chosen.ids == [item("1").id]
    assert [gap.reason for gap in chosen.gaps] == [GapReason.NO_CREDENTIAL]


def reader(lengths: dict[str, float], model: World) -> Reader:
    return Reader(model.workspace().web, SETTINGS, model.model, NOW, {}, lengths)


def test_only_the_beginning_of_a_long_video_is_watched_and_the_notes_say_so() -> None:
    world = World()
    asked: list[Request[Any]] = []

    def watch(request: Request[Any]) -> VideoNotes:
        asked.append(request)
        return VideoNotes(notes=[VideoNote(at="00:10", text="Something was said")])

    world.model.answers[VideoNotes] = watch
    long, short, unknown = item("1"), item("2"), item("3")
    reading = reader({long.id: 130.0, short.id: 12.0}, world)
    text = reading.read(long).text
    assert "Only the first 45 of 130 minutes were watched." in text
    assert "Only the first" not in reading.read(short).text
    assert "45 of an unknown number of minutes" in reading.read(unknown).text
    assert [request.video_minutes for request in asked] == [45, None, 45]
    assert reading.minutes_watched == 57 + 45


def test_the_minutes_and_the_number_of_videos_are_limited() -> None:
    items = [item(str(number)) for number in range(20)]
    long = reader({one.id: 45.0 for one in items}, World())
    kinds = [long.read(one).access for one in items]
    assert kinds.count(Access.MODEL_NOTES) == SETTINGS.videos.minutes_total // 45
    short = reader({one.id: 3.0 for one in items}, World())
    kinds = [short.read(one).access for one in items]
    assert kinds.count(Access.MODEL_NOTES) == SETTINGS.videos.watched


# Which headlines are shown


def feed(name: str, **more: Any) -> Feed:
    given: dict[str, Any] = {"kind": "news", "who": "news", "audience": "general"}
    return Feed(name=name, url=f"https://{name}.test/feed", **(given | more))


def test_a_busy_source_cannot_push_the_others_out() -> None:
    busy = [item(f"b{n}", SourceKind.NEWS, publisher="busy") for n in range(40)]
    quiet = item("q", SourceKind.NEWS, publisher="quiet", published=NOW - timedelta(days=6))
    feeds = [feed("busy", priority=1), feed("quiet", priority=3)]
    shown = shortlist([*busy, quiet], feeds, ChosenVideos(ids=[]), SETTINGS, 10)
    assert len(shown) == 10
    assert shown[5].id == quiet.id


def test_the_most_watched_video_is_shown_first() -> None:
    old = item("1", published=NOW - timedelta(days=6))
    new = item("2", published=NOW - timedelta(hours=2))
    shown = shortlist([new, old], [], ChosenVideos(ids=[old.id, new.id]), SETTINGS, 10)
    assert [one.id for one in shown] == [old.id, new.id]


def test_a_source_about_many_things_only_keeps_what_mentions_ai() -> None:
    items = [
        item("1", SourceKind.NEWS, publisher="wide", title="A new bridge in Pune"),
        item("2", SourceKind.NEWS, publisher="wide", title="A startup", snippet="It uses AI."),
        item("3"),
    ]
    feeds = [feed("wide", only_ai=True)]
    shown = shortlist(items, feeds, ChosenVideos(ids=[]), SETTINGS, 10)
    assert [one.id for one in shown] == [items[1].id]  # and no video that wasn't chosen


def test_the_model_is_told_who_a_source_is_and_how_long_a_video_is() -> None:
    video = item("1", publisher="Talks")
    feeds = [feed("Talks", kind="video", who="podcast", language="hindi")]
    told = about([video], feeds, ChosenVideos(ids=[video.id], minutes={video.id: 61.4}))
    assert told[video.id] == {
        "who": "podcast",
        "audience": "general",
        "language": "hindi",
        "length": "61 minutes",
    }
