"""Finding posts on X: what is asked, what it costs and which posts come first."""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest

from saket_os.cli import main
from saket_os.errors import OwnerError, UncertainError
from saket_os.evidence import Access
from saket_os.research import commands
from saket_os.research.answers import Discussed, Discussions, Selection
from saket_os.research.collect import GapReason
from saket_os.research.edition import run_edition
from saket_os.research.settings import (
    XOpen,
    XSources,
    XWatch,
    load_research_settings,
    load_sources,
)
from saket_os.research.steps import find_discussions
from saket_os.research.x_api import LiveX, Numbers, Post
from saket_os.research.x_discovery import (
    SAVED,
    as_candidate,
    as_source,
    best_posts,
    checked,
    discover,
    numbers_line,
    posts_between,
)
from saket_os.research.x_ranking import parts_of, rank, score
from saket_os.settings import Job, RunMode
from saket_os.spending import Account, load_spending_settings
from tests.test_providers import Service
from tests.world import World, paid_x

SETTINGS = paid_x(load_research_settings())
RANKING = SETTINGS.x
NOW = World().now()
WATCH = XWatch(name="Labs", every_days=7, posts=10, handles=("lab", "boss"))
OPEN = XOpen(name="Tools", every_days=3, posts=10, query='("AI tool" OR LLM) min_likes:100')
SOURCES = XSources(watch=(WATCH,), open=(OPEN,))


def post(name: str, text: str = "An AI model does a thing", **more: Any) -> Post:
    given: dict[str, Any] = {
        "handle": f"user{name}",
        "followers": 1000,
        "published": NOW - timedelta(days=1),
        "observed": NOW,
        "language": "en",
        "links": [],
        "numbers": Numbers(likes=100),
    }
    return Post(id=name, text=text, **(given | more))


@dataclass
class Posts:
    """An X that answers from a list, and remembers what it was asked."""

    found: list[Post] = field(default_factory=list)
    error: Exception | None = None
    searched: list[tuple[str, datetime]] = field(default_factory=list)
    looked_up: list[str] = field(default_factory=list)

    def search(self, query: str, since: datetime, most: int) -> list[Post]:
        if self.error:
            raise self.error
        self.searched.append((query, since))
        return self.found[:most]

    def look_up(self, ids: Sequence[str]) -> list[Post]:
        self.looked_up += ids
        return [item for item in self.found if item.id in ids]


# The X API

ANSWER = {
    "data": [
        {
            "id": "11",
            "author_id": "7",
            "created_at": "2026-12-27T10:00:00.000Z",
            "text": "short…",
            "note_tweet": {"text": "The whole long text"},
            "lang": "en",
            "entities": {
                "urls": [
                    {"expanded_url": "https://lab.test/a"},
                    {"expanded_url": "https://x.com/lab/status/11/photo/1"},
                ]
            },
            "public_metrics": {"like_count": 5, "retweet_count": 0, "impression_count": 900},
        },
        {"id": "12", "author_id": "gone", "created_at": "2026-12-27T10:00:00.000Z", "text": "?"},
    ],
    "includes": {
        "users": [{"id": "7", "username": "lab", "public_metrics": {"followers_count": 40}}]
    },
}


def account(world: World, limit: str = "5") -> Account:
    settings = load_spending_settings().model_copy(update={"monthly_usd": {"x": Decimal(limit)}})
    return Account("x", settings, world.store, world.now)


def live(service: Service, money: Account) -> LiveX:
    return LiveX("token", money, load_spending_settings().x_prices, service.http)


def test_a_search_asks_for_the_most_relevant_posts_and_counts_what_came_back() -> None:
    world = World()
    service = Service(httpx.Response(200, json=ANSWER))
    found = live(service, account(world)).search("(AI)", NOW - timedelta(days=30), 10)
    asked = service.requests[0].url.params
    assert (asked["query"], asked["max_results"], asked["sort_order"]) == (
        "(AI)",
        "10",
        "relevancy",
    )
    assert asked["start_time"] == "2026-12-22T02:10:00Z"  # X refuses more than seven days
    assert service.requests[0].headers["Authorization"] == "Bearer token"
    [only] = found
    assert (only.url, only.text) == ("https://x.com/lab/status/11", "The whole long text")
    assert only.links == ["https://lab.test/a"]
    assert only.numbers == Numbers(likes=5, reposts=0, views=900)  # the others are unknown
    assert account(world).spent == Decimal("0.020")  # two posts and one author


def test_a_refused_search_is_free_and_a_lost_one_stays_counted() -> None:
    world = World()
    with pytest.raises(OwnerError, match="HTTP 402"):
        live(Service(httpx.Response(402)), account(world)).search("(AI)", NOW, 10)
    assert account(world).spent == 0
    with pytest.raises(UncertainError):
        live(Service(httpx.ReadTimeout("slow")), account(world)).search("(AI)", NOW, 10)
    assert account(world).spent == Decimal("0.150")


def test_a_request_over_midnight_is_corrected_in_the_month_it_began() -> None:
    world = World(moment=datetime(2026, 12, 31, 23, 59, tzinfo=UTC))
    money = account(world)
    aside = money.set_aside(Decimal(2))
    world.pass_time(minutes=2)
    money.correct(aside, Decimal("0.5"))
    assert money.spent == 0
    world.pass_time(minutes=-2)
    assert money.spent == Decimal("0.5")


def test_nothing_is_searched_when_the_months_money_would_not_cover_it() -> None:
    service = Service()
    with pytest.raises(OwnerError, match="doesn't cover"):
        live(service, account(World(), "0.10")).search("(AI)", NOW, 10)
    assert service.requests == []


# Finding


def test_each_search_runs_only_when_it_is_due_and_starts_where_it_stopped() -> None:
    world, x = World(), Posts([post("1")])
    first = discover(lambda: x, world.store, SOURCES, world.now())
    assert (first.searches, first.posts_read) == (2, 2)
    assert x.searched[0][0] == "(from:lab OR from:boss) -is:retweet -is:reply"
    assert discover(lambda: x, world.store, SOURCES, world.now()).searches == 0
    earlier = world.now()
    world.pass_time(days=3)
    assert discover(lambda: x, world.store, SOURCES, world.now()).searches == 1
    assert x.searched[-1] == (OPEN.full_query, earlier)


def test_a_limited_run_leaves_the_rest_for_the_next_one() -> None:
    world, x = World(), Posts()
    assert discover(lambda: x, world.store, SOURCES, world.now(), 1).searches == 1
    assert discover(lambda: x, world.store, SOURCES, world.now(), 1).searches == 1
    assert len({query for query, _ in x.searched}) == 2


def test_a_search_that_fails_is_a_gap_and_is_tried_again() -> None:
    world = World()
    failed = discover(lambda: Posts(error=OwnerError("no")), world.store, SOURCES, world.now())
    assert [gap.reason for gap in failed.gaps] == [GapReason.PROVIDER_FAILED] * 2
    assert discover(Posts, world.store, SOURCES, world.now()).searches == 2


def test_old_copies_of_posts_are_deleted() -> None:
    world = World()
    discover(lambda: Posts([post("1")]), world.store, SOURCES, world.now())
    world.pass_time(days=15)
    discover(Posts, world.store, SOURCES, world.now())
    assert json.loads(world.store.text(SAVED))["posts"] == {}


def test_a_post_found_after_its_edition_belongs_to_the_next_one() -> None:
    world = World()
    monday = world.now()
    world.pass_time(days=2)
    late = post("1", published=monday - timedelta(hours=5))
    discover(lambda: Posts([late]), world.store, SOURCES, world.now())
    assert posts_between(world.store, monday - timedelta(days=7), monday) == []
    assert posts_between(world.store, monday, world.now()) == [late]
    world.pass_time(days=7)  # finding it again doesn't move it
    discover(lambda: Posts([late]), world.store, SOURCES, world.now())
    assert posts_between(world.store, world.now() - timedelta(days=1), world.now()) == []


def test_an_edition_that_starts_late_can_use_what_it_paid_for() -> None:
    world = World()
    until = world.now() - timedelta(minutes=5)  # the scheduled period ends at 21:00
    x = Posts([post("1"), post("2", published=world.now() - timedelta(minutes=1))])
    discover(lambda: x, world.store, SOURCES, world.now(), counted_at=until)
    assert [p.id for p in posts_between(world.store, until - timedelta(days=7), until)] == ["1"]


def test_old_copies_go_even_without_a_credential() -> None:
    def missing() -> Posts:
        raise OwnerError("made-up missing credential")

    world = World()
    discover(lambda: Posts([post("1")]), world.store, SOURCES, world.now())
    world.pass_time(days=15)
    discover(missing, world.store, SOURCES, world.now())
    assert json.loads(world.store.text(SAVED))["posts"] == {}


def test_an_edition_keeps_only_the_posts_it_used() -> None:
    world = World(x=Posts([post("1", "Unused words about AI")]))
    _, manifest = run_edition(world.workspace(), SETTINGS, load_sources())
    assert "Unused" not in world.store.text(f"editions/{manifest.edition}/state/main-x.json")


def test_speed_is_measured_when_x_was_asked_not_today() -> None:
    young = post("1", published=NOW - timedelta(hours=4))
    old = post("2", published=NOW - timedelta(hours=40))
    speeds = [parts_of(one, RANKING.ai_words)["speed"] for one in (young, old)]
    assert speeds[0] > speeds[1]


def test_a_practice_collection_never_pays_for_x(monkeypatch: pytest.MonkeyPatch) -> None:
    world, x = World(), Posts()
    world.x = x
    free = load_research_settings()
    off, on = (RunMode.PRODUCTION, 0, free), (RunMode.PRODUCTION, 3, paid_x(free))
    for mode, searches, settings in ((RunMode.DRY_RUN, 0, paid_x(free)), off, on):
        monkeypatch.setattr(commands, "load_research_settings", lambda chosen=settings: chosen)
        workspace = replace(world.workspace(), mode=mode)
        monkeypatch.setattr(commands, "open_workspace", lambda _mode, w=workspace: w)
        assert main(["research", "collect"]) == 0
        assert len(x.searched) == searches


def test_a_reported_post_is_replaced_by_the_real_one_or_dropped() -> None:
    world = World()
    x = Posts([post("1", "The real words about AI")])
    discover(lambda: x, world.store, SOURCES, world.now())
    x.found.append(post("2", "Also real"))
    reported = [
        as_source(post(name, "A model's words")).model_copy(update={"access": Access.CITED_POST})
        for name in ("1", "2", "3", "4")
    ]
    said = checked(lambda: x, world.store, reported, most=2)
    assert x.looked_up == ["2", "3"]  # the first is already here, and the last is over the limit
    texts = {source.url[-1]: said.get(source.id, source) for source in reported}
    assert [bool(texts[name]) for name in "1234"] == [True, True, False, True]
    assert "The real words" in (texts["1"].text if texts["1"] else "")
    assert texts["4"] and texts["4"].access is Access.CITED_POST


# The order


def test_a_missing_number_is_left_out_instead_of_counted_as_zero() -> None:
    known = post("1", numbers=Numbers(likes=500, views=10_000))
    unknown = post("2", numbers=Numbers())
    assert "reactions" not in parts_of(unknown, RANKING.ai_words)
    without_views = post("3", numbers=Numbers(likes=500))
    assert "response" not in parts_of(without_views, RANKING.ai_words)
    assert parts_of(known, RANKING.ai_words)["response"] == 1
    assert score({}, RANKING.weights) == 0
    assert numbers_line(Numbers(likes=0, views=3), NOW).endswith("0 likes, 3 views.")
    assert "no numbers" in numbers_line(Numbers(), NOW)


def test_a_small_account_with_a_useful_post_beats_a_famous_one_with_a_slogan() -> None:
    famous = post("1", "AI is the future", followers=5_000_000, numbers=Numbers(likes=900))
    small = post(
        "2",
        "I tested 3 coding agents on 40 real bugs. Claude fixed 31, and here is the repo",
        followers=600,
        links=["https://github.com/a/b"],
        numbers=Numbers(likes=900),
    )
    assert [item.post.id for item in rank([(famous, False), (small, True)], RANKING)] == [
        "2",
        "1",
    ]


def test_places_are_kept_for_accounts_nobody_listed() -> None:
    topics = ("alpha", "bravo", "delta", "gamma", "kappa", "omega")
    listed = [
        (post(f"1{n}", f"AI {word} launch", numbers=Numbers(likes=90_000)), False)
        for n, word in enumerate(topics)
    ]
    others = [(post(f"2{n}", f"LLM {word} idea"), True) for n, word in enumerate(topics)]
    settings = RANKING.model_copy(update={"most": 4, "least_from_open_search": 2})
    chosen = rank([*listed, *others], settings)
    assert [item.from_open_search for item in chosen] == [False, False, True, True]


def test_spam_copies_and_a_third_post_by_one_person_are_left_out() -> None:
    texts = {
        "1": "AI giveaway, retweet now",
        "2": "My cat slept well today",
        "3": "Claude wrote my tax letter in Hindi",
        "4": "Claude wrote my tax letter in hindi!",
        "5": "Gemini reads whiteboards now",
        "6": "Codex renamed every file overnight",
        "7": "ChatGPT planned our school trip",
    }
    posts = [
        (post(name, text, handle="same" if name in "567" else name), True)
        for name, text in texts.items()
    ]
    assert {item.post.id for item in rank(posts, RANKING)} == {"3", "5", "6"}


def test_who_is_listed_is_decided_by_the_account_not_by_the_search() -> None:
    world = World()
    x = Posts([post("1", handle="LAB"), post("2", "Someone new made an LLM", handle="stranger")])
    discover(lambda: x, world.store, SOURCES, world.now())
    since = world.now() - timedelta(days=7)
    best = best_posts(world.store, SOURCES, RANKING, since, world.now())
    assert {item.post.handle: item.from_open_search for item in best} == {
        "LAB": False,
        "stranger": True,
    }


# In an edition


def test_posts_are_found_before_the_stories_are_chosen_and_can_become_one() -> None:
    world = World(x=Posts([post("77", "I built an AI agent that sorts 40 receipts a day")]))

    def only_posts(request: Any) -> Selection:
        shown = json.loads(request.evidence)["headlines"]
        assert shown[0]["kind"] == "x_post"
        assert "100 likes" in shown[0]["snippet"]
        event = {"title": "Receipts", "why_it_matters": "", "headline_ids": [shown[0]["id"]]}
        return Selection.model_validate({"events": [event]})

    world.model.answers[Selection] = only_posts
    _, manifest = run_edition(world.workspace(), SETTINGS, load_sources())
    ledger = world.store.text(f"editions/{manifest.edition}/sources.jsonl")
    assert "https://x.com/user77/status/77" in ledger
    assert '"access":"api_post"' in ledger


def test_without_x_the_edition_is_still_made_and_says_so() -> None:
    def missing() -> Posts:
        raise OwnerError("made-up missing credential")

    world = World(missing={Job.SEARCH_X})
    workspace = replace(world.workspace(), x=missing)
    _, manifest = run_edition(workspace, SETTINGS, load_sources())
    reasons = {gap.source: gap.reason for gap in manifest.gaps}
    assert reasons["X"] is reasons["Discussions on X"] is GapReason.NO_CREDENTIAL


def test_a_discussion_we_already_have_is_not_reported_twice() -> None:
    known = as_source(post("1"))
    world = World()
    found = [
        Discussed(url=known.url, published="", text="Known", about=""),
        Discussed(url="https://x.com/new/status/2", published="", text="New", about=""),
        Discussed(url="https://x.com/new/status/2", published="", text="New", about=""),
        Discussed(url="https://evil.test/status/3", published="", text="Bad", about=""),
    ]
    world.model.answers[Discussions] = Discussions(posts=found)
    got = find_discussions(world.model, [known], 12, NOW - timedelta(days=7), NOW)
    assert [source.url for source in got] == ["https://x.com/new/status/2"]


def test_a_candidate_keeps_xs_numbers_out_of_its_title() -> None:
    shown = as_candidate(as_source(post("1", "Words about AI")))
    assert shown.title == "@user1: Words about AI"
    assert "100 likes" in shown.snippet


# The tracked settings


def test_the_tracked_searches_fit_the_months_money() -> None:
    sources, spending = load_sources().x, load_spending_settings()
    prices = spending.x_prices
    monthly = sum(
        plan.posts * Decimal(30) / plan.every_days * (prices.usd_per_post + prices.usd_per_author)
        for plan in sources.plans
    )
    assert monthly <= spending.monthly_usd["x"]
    assert sum(plan.posts * 7 / plan.every_days for plan in sources.open) >= 40
    handles = [handle.casefold() for watch in sources.watch for handle in watch.handles]
    assert len(set(handles)) == len(handles)


def test_a_search_that_is_too_long_for_x_is_refused() -> None:
    with pytest.raises(ValueError, match="512 characters"):
        XOpen(name="Long", every_days=7, posts=10, query="AI " * 200)
