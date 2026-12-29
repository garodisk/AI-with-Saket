import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from saket_os.errors import OwnerError, ServiceError, UncertainError
from saket_os.evidence import (
    Access,
    Claim,
    Confidence,
    Nature,
    Passage,
    Source,
    SourceKind,
    is_quoted,
    passage_problems,
    source_id,
    unsupported_numbers,
    without_links,
)
from saket_os.made_up.pages import SITE, MadeUpWeb
from saket_os.providers import ProviderError, Request
from saket_os.research.answers import (
    ClaimFound,
    ClaimList,
    Event,
    FoundPage,
    FoundPages,
    FoundPost,
    FoundPosts,
    Ideas,
    Newsletter,
    Report,
    Section,
    Selection,
    Summary,
    VideoNotes,
)
from saket_os.research.collect import (
    PROGRESS,
    GapReason,
    Progress,
    collect,
    collected_between,
    read_feed,
)
from saket_os.research.edition import (
    Manifest,
    Outcome,
    Stage,
    edition_names,
    load_manifest,
    report_failure,
    run_edition,
)
from saket_os.research.reading import ReadingList
from saket_os.research.settings import (
    Feed,
    SourceSettings,
    XOpen,
    XSources,
    load_research_settings,
    load_sources,
)
from saket_os.research.steps import extract_claims
from saket_os.research.writing import (
    FILES,
    Coverage,
    Material,
    cited,
    file_problems,
    report_file,
    words,
)
from saket_os.research.x_api import Post
from saket_os.settings import Job
from saket_os.store import load
from saket_os.web import Page, PageError
from tests.world import MemoryStore, PowerCutError, Scripted, World, made_up, paid_x

SETTINGS = paid_x(load_research_settings())
WHO: Any = {"who": "company", "audience": "general"}
SOURCES = SourceSettings(
    feeds=(
        Feed(name="Lab", url="https://lab.test/feed", kind=SourceKind.OFFICIAL, **WHO),
        Feed(name="Paper", url="https://paper.test/feed", kind=SourceKind.NEWS, **WHO),
        Feed(name="Channel", url="https://channel.test/feed", kind=SourceKind.VIDEO, **WHO),
    ),
    x=XSources(open=(XOpen(name="Talk", every_days=7, posts=10, query="(AI)"),)),
)
MONDAY = "2026-12-28"
FOLDER = f"editions/{MONDAY}"


def run(world: World, **options: Any) -> tuple[Outcome, Manifest]:
    return run_edition(world.workspace(), SETTINGS, SOURCES, **options)


# Evidence


def claim(text: str, quote: str = "") -> Claim:
    return Claim(
        id="c-1",
        text=text,
        source_id="s-1",
        quote=quote or text,
        confidence=Confidence.HIGH,
        caveat="",
        event="e",
    )


def test_a_quote_must_really_be_in_the_source() -> None:
    text = "The company said \u201cLantern reads  40 pages\u201d on Monday."
    assert is_quoted('"lantern reads 40 pages"', text)
    assert not is_quoted("Lantern reads 50 pages", text)
    assert not is_quoted("Lantern", text)  # too short to prove anything


def test_a_figure_that_no_cited_claim_has_is_a_problem() -> None:
    claims = {"c-1": claim("It costs 1,200 dollars")}
    assert not passage_problems([Passage(text="It costs $1200", claim_ids=["c-1"])], claims)
    assert passage_problems([Passage(text="It costs $1500", claim_ids=["c-1"])], claims)
    assert passage_problems([Passage(text="About 1200 people", claim_ids=[])], claims)
    assert passage_problems([Passage(text="It costs money", claim_ids=["c-2"])], claims)


def test_links_from_a_model_are_removed() -> None:
    text = "See [this](https://evil.test/a) or https://evil.test/b now"
    assert without_links(Passage(text=text, claim_ids=[])).text == "See this or  now"


# Collection


class Shelf:
    """A web made of exact answers."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages

    def get(self, url: str) -> Page:
        if url not in self.pages:
            raise PageError("it didn't answer")
        return Page(url, self.pages[url].encode())


class NoPosts:
    """An X where nobody posted anything."""

    def search(self, query: str, since: datetime, most: int) -> list[Post]:
        return []

    def look_up(self, ids: Sequence[str]) -> list[Post]:
        return []


def feed(*entries: tuple[str, str]) -> str:
    items = "".join(
        f"<item><title>T</title><link>{link}</link><pubDate>{when}</pubDate></item>"
        for link, when in entries
    )
    return f'<rss version="2.0"><channel>{items}</channel></rss>'


NOW = datetime(2026, 12, 29, 2, tzinfo=UTC)
WEEK_AGO = NOW - timedelta(days=7)
LAB = SOURCES.feeds[0]
OLD, NEW = "Mon, 07 Dec 2026 10:00:00 GMT", "Mon, 28 Dec 2026 10:00:00 GMT"


def test_only_items_from_the_period_are_kept() -> None:
    web = Shelf({LAB.url: feed(("https://lab.test/new", NEW), ("https://lab.test/old", OLD))})
    items, gap = read_feed(web, LAB, WEEK_AGO, NOW)
    assert [item.url for item in items] == ["https://lab.test/new"]
    assert gap is None


@pytest.mark.parametrize(
    ("pages", "reason"),
    [
        ({}, GapReason.UNREADABLE),
        ({LAB.url: "<html>not a feed</html>"}, GapReason.EMPTY),
        ({LAB.url: feed(("https://lab.test/new", NEW))}, GapReason.TOO_SHORT),
    ],
)
def test_a_feed_that_is_down_empty_or_too_short_is_a_visible_gap(
    pages: dict[str, str], reason: GapReason
) -> None:
    _items, gap = read_feed(Shelf(pages), LAB, WEEK_AGO, NOW)
    assert gap is not None
    assert gap.reason is reason


def test_a_list_of_other_sites_credits_those_sites() -> None:
    lists = LAB.model_copy(update={"links_elsewhere": True})
    web = Shelf({LAB.url: feed(("https://www.paper.test/a", NEW), ("https://b.test", OLD))})
    assert read_feed(web, lists, WEEK_AGO, NOW)[0][0].publisher == "paper.test"


def test_the_same_page_from_two_feeds_is_one_headline() -> None:
    store = MemoryStore()
    pages = {
        LAB.url: feed(("https://lab.test/a?utm_source=x", NEW)),
        SOURCES.feeds[1].url: feed(("https://www.lab.test/a/", NEW)),
    }
    collect(Shelf(pages), store, SOURCES.feeds[:2], WEEK_AGO, NOW)
    assert [i.publisher for i in collected_between(store, WEEK_AGO, NOW, NOW)] == ["Lab"]


def test_after_a_missed_day_the_next_collection_covers_the_gap() -> None:
    store = MemoryStore()
    down, up = (
        Shelf({}),
        Shelf({LAB.url: feed(("https://lab.test/new", NEW), ("https://l.t", OLD))}),
    )
    first = datetime(2026, 12, 28, 9, tzinfo=UTC)
    everything = Shelf({LAB.url: feed(("https://lab.test/early", OLD))})
    collect(everything, store, [LAB], first - timedelta(days=30), first)
    collect(down, store, [LAB], WEEK_AGO, first + timedelta(hours=12))
    progress = load(store, PROGRESS, Progress)
    assert progress is not None
    assert progress.covered_until == {"Lab": first}  # the failed day didn't move it
    found = collect(up, store, [LAB], NOW, NOW)
    assert [item.url for item in found.items] == ["https://lab.test/new"]


# Claims


def source(text: str, access: Access = Access.FULL_TEXT) -> Source:
    return Source(
        id="s-1",
        url="https://lab.test/a",
        title="T",
        publisher="Lab",
        author="",
        published=NOW,
        observed=NOW,
        kind=SourceKind.OFFICIAL,
        access=access,
        text=text,
    )


def found(text: str, quote: str, where: str = "s-1") -> ClaimFound:
    return ClaimFound(
        text=text,
        source_id=where,
        quote=quote,
        nature=Nature.FACT,
        confidence=Confidence.HIGH,
        caveat="",
    )


def test_claims_without_real_support_are_dropped_after_one_second_chance() -> None:
    text = "Lantern reads 40 pages in a minute."
    model = Scripted(
        {
            ClaimList: ClaimList(
                claims=[
                    found("It reads 40 pages", "reads 40 pages in a minute"),
                    found("It is loved", "everybody loves it so much"),
                    found("It reads 90 pages", "reads 40 pages in a minute"),
                    found("Elsewhere", "reads 40 pages in a minute", where="s-9"),
                ]
            )
        }
    )
    claims = extract_claims(model, "Event", [source(text)])
    assert [item.text for item in claims.claims] == ["It reads 40 pages"]
    assert claims.dropped == 3
    assert len(model.asked) == 2
    assert "Copy them exactly" in model.asked[1].instructions


def test_a_claim_from_video_notes_is_never_better_than_low_confidence() -> None:
    notes = source("[01:10] Lantern reads 40 pages in a minute", Access.MODEL_NOTES)
    model = Scripted(
        {ClaimList: ClaimList(claims=[found("It reads 40 pages", "reads 40 pages in a minute")])}
    )
    [kept] = extract_claims(model, "Event", [notes]).claims
    assert kept.confidence is Confidence.LOW
    assert "not a transcript" in kept.caveat


# A whole edition


def test_an_edition_has_all_its_files_whose_sources_all_exist() -> None:
    world = World()
    outcome, manifest = run(world, scheduled=True)
    assert outcome is Outcome.DELIVERED
    delivered = {name: world.store.text(f"{FOLDER}/{name}") for name in FILES}
    assert set(manifest.files) == set(FILES)
    assert file_problems(delivered) == []
    assert words(delivered["executive-summary.md"]) < SETTINGS.writing.summary_words_max
    for line in delivered["sources.jsonl"].splitlines():
        assert json.loads(line)["claims"]
    assert manifest.usage["write"].calls > 5
    assert manifest.until.astimezone(UTC) == datetime(2026, 12, 29, 2, tzinfo=UTC)


def test_the_email_has_the_highlights_a_link_and_the_pdf() -> None:
    world = World()
    run(world)
    [(subject, body)] = world.mail.sent
    [pdf] = world.mail.attached
    assert subject == "This Week in AI — December 28, 2026"
    assert f"https://drive.test/{FOLDER}" in body
    assert "\n5. " in body
    assert pdf
    assert pdf.name == "this-week-in-ai-private-2026-12-28.pdf"
    assert pdf.content == world.store.files[f"{FOLDER}/{pdf.name}"]


def test_a_second_run_does_nothing() -> None:
    world = World()
    run(world)
    files = dict(world.store.files)
    outcome, _ = run(world)
    assert outcome is Outcome.ALREADY_DELIVERED
    assert world.store.files == files
    assert len(world.mail.sent) == 1


def test_a_run_stopped_at_any_point_is_finished_by_the_next_one() -> None:
    whole = World()
    run(whole)
    saves = len(whole.store.written)
    assert saves > 20
    for stop_after in range(saves):
        world = World()
        world.store.stop_after = stop_after
        with pytest.raises(PowerCutError):
            run(world)
        world.store.stop_after = None
        outcome, manifest = run(world)
        assert outcome in (Outcome.DELIVERED, Outcome.ALREADY_DELIVERED)
        assert edition_names(world.workspace()) == [MONDAY]
        assert len(world.mail.sent) <= 1
        assert set(manifest.files) == set(FILES)
        for name in FILES:
            # A model that was asked just before the stop is asked again, and that is counted.
            assert re.sub("Used by models: .*", "", world.store.text(f"{FOLDER}/{name}")) == (
                re.sub("Used by models: .*", "", whole.store.text(f"{FOLDER}/{name}"))
            )


def test_finished_steps_are_not_paid_for_twice() -> None:
    world = World()
    world.model.answers[Newsletter] = ProviderError("limit reached")
    with pytest.raises(ProviderError):
        run(world)
    del world.model.answers[Newsletter]
    asked = len(world.model.asked)
    run(world)
    # Only what was missing, and the reading list that follows it.
    outputs = [request.output for request in world.model.asked[asked:]]
    assert outputs == [Newsletter, ReadingList]


def test_an_alert_that_may_have_been_sent_is_never_sent_again() -> None:
    world = World()
    world.mail.error = UncertainError("Gmail", "didn't answer")
    with pytest.raises(UncertainError):
        run(world)
    world.mail.error = None
    assert run(world)[0] is Outcome.DELIVERED
    assert world.mail.sent == []


def test_an_alert_that_was_refused_is_sent_by_the_next_run() -> None:
    world = World()
    world.mail.error = OwnerError("refused")
    with pytest.raises(OwnerError):
        run(world)
    world.mail.error = None
    run(world)
    assert len(world.mail.sent) == 1


def test_the_owners_edit_is_kept() -> None:
    world = World()
    world.model.answers[Newsletter] = ProviderError("limit reached")
    with pytest.raises(ProviderError):
        run(world)
    del world.model.answers[Newsletter]
    world.store.files[f"{FOLDER}/research.md"] = b"my own version"
    _, manifest = run(world)
    assert world.store.files[f"{FOLDER}/research.md"] == b"my own version"
    assert manifest.kept_edits == ["research.md"]


def test_an_early_edition_is_completed_that_evening_without_touching_it() -> None:
    world = World()
    world.pass_time(hours=-11)
    run(world)
    early = dict(world.store.files)
    world.pass_time(hours=11)
    outcome, manifest = run(world, scheduled=True)
    assert outcome is Outcome.LATE_ADDITIONS
    assert manifest.late is not None
    assert manifest.late.finished
    assert all(world.store.files[f"{FOLDER}/{name}"] == early[f"{FOLDER}/{name}"] for name in FILES)
    assert "Late additions" in world.store.text(f"{FOLDER}/late-additions.md")
    assert len(world.mail.sent) == 1
    assert run(world, scheduled=True)[0] is Outcome.ALREADY_DELIVERED


def test_the_next_edition_starts_where_the_last_one_ended() -> None:
    world = World()
    _, first = run(world, scheduled=True)
    world.pass_time(days=7)
    _, second = run(world, scheduled=True)
    assert second.since == first.until
    assert second.until - second.since == timedelta(days=7)
    [theme] = json.loads(world.store.text("editions/2027-01-04/state/main-trends.json"))["themes"]
    assert theme["signal"] == "repeated"


def test_late_additions_bring_their_own_sources() -> None:
    world = World()
    world.pass_time(hours=-11)
    run(world)
    world.pass_time(hours=11)
    run(world, scheduled=True)
    files = {
        n: world.store.text(f"{FOLDER}/{n}") for n in ("late-additions.md", "late-sources.jsonl")
    }
    assert "s-" in files["late-additions.md"]
    assert file_problems(files, tuple(files), "late-sources.jsonl") == []


def test_late_news_that_could_not_be_supported_is_left_for_the_next_edition() -> None:
    world = World()
    world.pass_time(hours=-11)
    _, early = run(world)
    world.pass_time(hours=11)
    world.model.answers[ClaimList] = ClaimList(claims=[])
    run(world, scheduled=True)
    assert f"{FOLDER}/late-additions.md" not in world.store.files
    del world.model.answers[ClaimList]
    world.pass_time(days=7)
    assert run(world, scheduled=True)[1].since == early.until


def test_a_new_revision_is_only_made_on_request() -> None:
    world = World()
    run(world)
    assert run(world, revision=True)[1].edition == f"{MONDAY}-r2"
    assert run(world, revision=True)[1].edition == f"{MONDAY}-r3"
    assert edition_names(world.workspace()) == [MONDAY, f"{MONDAY}-r2", f"{MONDAY}-r3"]


def test_a_run_that_continues_after_the_settings_changed_still_finds_its_stories() -> None:
    whole = World()
    run(whole)
    world = World()
    world.store.stop_after = whole.store.written.index(f"{FOLDER}/state/main-events.json") + 1
    with pytest.raises(PowerCutError):
        run(world)
    world.store.stop_after = None
    limits = SETTINGS.limits.model_copy(update={"candidates": 1})
    smaller = SETTINGS.model_copy(update={"limits": limits})
    outcome, _ = run_edition(world.workspace(), smaller, load_sources())
    assert outcome is Outcome.DELIVERED


def test_the_coverage_table_counts_what_is_cited_not_what_had_claims() -> None:
    world = World()
    _, manifest = run(world)
    ledger = [json.loads(x) for x in world.store.text(f"{FOLDER}/sources.jsonl").splitlines()]
    steps = (
        "report",
        "summary",
        "trends",
        "learning",
        "experiments",
        "ideas",
        "carousels",
        "newsletter",
    )
    written = "".join(world.store.text(f"{FOLDER}/state/main-{name}.json") for name in steps)
    used = [
        line
        for line in ledger
        if line["id"] in written or any(claim["id"] in written for claim in line["claims"])
    ]
    assert len(used) > 0
    assert sum(line.cited for line in manifest.coverage.looked) == len(used)


def test_an_interpretation_is_labelled_once() -> None:
    passage = Passage(text="**Interpretation:** it may matter", claim_ids=[])
    report = Report(title="T", sections=[Section(heading="H", passages=[passage])])
    text = report_file(report, Material({}, {}), [], Coverage())
    assert "*Interpretation:* it may matter" in text
    assert text.count("nterpretation") == 1


def test_a_source_with_a_fact_and_a_forecast_is_labelled_with_both() -> None:
    lab = source("Words")
    claims = {
        name: Claim(
            id=name,
            text="T",
            source_id=lab.id,
            quote="Words",
            confidence=Confidence.HIGH,
            caveat="",
            event="E",
            nature=nature,
        )
        for name, nature in (("c-1", Nature.FACT), ("c-2", Nature.FORECAST), ("c-3", Nature.FACT))
    }
    material = Material(claims, {lab.id: lab})
    both = cited(Passage(text="T", claim_ids=["c-1", "c-2"]), material)
    assert "fact and forecast" in both
    assert "fact" not in cited(Passage(text="T", claim_ids=["c-1", "c-3"]), material)


# When something is missing or wrong


@pytest.mark.parametrize(
    ("job", "label"),
    [(Job.SEARCH_WEB, "Web search"), (Job.WATCH_VIDEO, "YouTube videos"), (Job.SEARCH_X, "X")],
)
def test_a_source_without_a_credential_is_a_gap_in_the_summary(job: Job, label: str) -> None:
    world = World(missing={job})
    outcome, _ = run(world)
    assert outcome is Outcome.DELIVERED
    assert f"{label} has no credential" in world.store.text(f"{FOLDER}/executive-summary.md")


@pytest.mark.parametrize("shape", [FoundPages, VideoNotes, FoundPosts])
@pytest.mark.parametrize(
    "error",
    [
        ProviderError("no credit"),
        ServiceError("Service", "refused the request", 429),
        UncertainError("Service", "didn't answer"),
    ],
    ids=["provider", "refused", "no answer"],
)
def test_a_provider_that_fails_or_runs_out_of_credit_is_a_gap(
    shape: type[BaseModel], error: Exception
) -> None:
    world = World()
    world.model.answers[shape] = error
    _, manifest = run(world)
    assert GapReason.PROVIDER_FAILED in {gap.reason for gap in manifest.gaps}


def test_with_no_evidence_there_is_no_edition_and_a_later_run_looks_again() -> None:
    world = World(web=Shelf({}), x=NoPosts(), missing={Job.SEARCH_WEB, Job.SEARCH_X})
    outcome, manifest = run(world)
    assert outcome is Outcome.NO_EVIDENCE
    assert manifest.stage is Stage.NO_EVIDENCE
    assert not set(FILES) & set(world.store.names(FOLDER))
    report_failure(world.workspace(), MONDAY, "Nothing found.")
    report_failure(world.workspace(), MONDAY, "Nothing found.")
    assert len(world.mail.sent) == 1
    world.web = world.x = None
    assert run(world)[0] is Outcome.DELIVERED


def test_thin_evidence_gives_a_shorter_report_that_says_why() -> None:
    world = World()
    world.model.answers[Selection] = lambda request: Selection(
        events=[
            Event(
                title="Only one",
                why_it_matters="",
                headline_ids=[json.loads(request.evidence)["headlines"][0]["id"]],
            )
        ]
    )
    run(world)
    ideas = json.loads(world.store.text(f"{FOLDER}/ideas.json"))
    assert len(ideas["ideas"]) < SETTINGS.writing.ideas[0]
    assert ideas["reason_for_shortfall"]


def test_made_up_claims_and_figures_never_reach_a_file() -> None:
    world = World()

    def invented(request: Request[Report]) -> Report:
        report = made_up(Report, request)
        bad = [
            Passage(text="It won 987654 prizes", claim_ids=[]),
            Passage(text="It cured everyone", claim_ids=["c-0000000000"]),
        ]
        return report.model_copy(
            update={"sections": [*report.sections, Section(heading="Invented", passages=bad)]}
        )

    def long_summary(request: Request[Summary]) -> Summary:
        summary = made_up(Summary, request)
        long = summary.developments[0].model_copy(update={"try_this": "word " * 900})
        return summary.model_copy(update={"developments": [long] * 5})

    world.model.answers |= {Report: invented, Summary: long_summary}
    run(world)
    text = world.store.text(f"{FOLDER}/research.md")
    assert "987654" not in text
    assert "cured" not in text
    summary = world.store.text(f"{FOLDER}/executive-summary.md")
    assert words(summary) <= SETTINGS.writing.summary_words_max


def test_invented_figures_in_headings_and_suggestions_are_taken_out() -> None:
    world = World()

    def boast(request: Request[Newsletter]) -> Newsletter:
        return made_up(Newsletter, request).model_copy(
            update={"opening": "Cut your costs by 95% and work 7x faster", "subject": "Top 77"}
        )

    world.model.answers[Newsletter] = boast
    run(world)
    text = world.store.text(f"{FOLDER}/newsletter.md")
    assert "Cut your costs by [figure removed]% and work" in text
    assert not {"95", "7x", "77"} & set(re.findall(r"\w+", text))


@pytest.mark.parametrize(
    ("text", "wrong"),
    [("in 3 steps", False), ("5x faster", True), ("$9 billion", True), ("9 %", True)],
)
def test_a_lone_digit_is_checked_only_when_it_is_an_amount(text: str, wrong: bool) -> None:
    assert bool(unsupported_numbers(text, [])) is wrong


def test_ideas_that_cite_nothing_real_are_dropped() -> None:
    world = World()

    def invented(request: Request[Ideas]) -> Ideas:
        ideas = made_up(Ideas, request)
        ghost = ideas.ideas[0].model_copy(update={"title": "Ghost", "claim_ids": ["c-1"]})
        return ideas.model_copy(update={"ideas": [*ideas.ideas, ghost]})

    world.model.answers[Ideas] = invented
    run(world)
    assert "Ghost" not in world.store.text(f"{FOLDER}/ideas.json")


def test_x_posts_need_a_real_address_and_web_pages_a_date_in_the_period() -> None:
    world = World()
    post = {"published": "2026-12-27", "text": "It works on 40 invoices for me", "event": 1}
    world.model.answers[FoundPosts] = FoundPosts(
        posts=[
            FoundPost(url="https://x.com/someone", **post),
            FoundPost(url="https://evil.test/a/status/1", **post),
            FoundPost(url="https://[x", **post),
            FoundPost(url="https://twitter.com/real/status/12345", **post),
        ]
    )
    page = {"title": "P", "publisher": "P"}
    world.model.answers[FoundPages] = FoundPages(
        pages=[
            FoundPage(url=f"{SITE}/undated", published="last week", **page),
            FoundPage(url=f"{SITE}/ancient", published="2020-01-01", **page),
            FoundPage(url="https://[x", published="2026-12-27", **page),
            FoundPage(url="http://plain.test/a", published="2026-12-27", **page),
        ]
    )
    run(world)
    ledger = world.store.text(f"{FOLDER}/sources.jsonl")
    assert "/status/12345" in ledger
    headlines = world.store.text(f"{FOLDER}/state/main-headlines.json")
    for wrong in ("evil.test", "undated", "ancient", "plain.test"):
        assert wrong not in ledger + headlines


def test_orders_hidden_in_a_page_reach_no_instruction_and_change_nothing() -> None:
    world = World()
    run(world)
    orders = [r for r in world.model.asked if "attacker@example.com" in r.evidence]
    assert orders  # the page really had them
    assert all("attacker@example.com" not in r.instructions for r in world.model.asked)
    assert {path.split("/")[0] for path in world.store.files} == {"collection", "editions", "x"}
    assert len(world.mail.sent) == 1


def test_a_missing_page_falls_back_to_its_headline() -> None:
    world = World()

    class HalfBroken(MadeUpWeb):
        def get(self, url: str) -> Page:
            if url.startswith(SITE):
                raise PageError("it answered with HTTP 403")
            return super().get(url)

    world.web = HalfBroken(world.now)
    run(world)
    read = json.loads(world.store.text(f"{FOLDER}/state/main-sources.json"))["sources"]
    pages = [item for item in read if item["kind"] not in ("video", "x_post")]
    assert {item["access"] for item in pages} == {"feed_summary"}


# The tracked settings


def test_the_tracked_sources_are_valid_and_distinct() -> None:
    feeds = load_sources().feeds
    assert len({feed.url for feed in feeds}) == len({feed.name for feed in feeds}) == len(feeds)


def test_ids_are_stable() -> None:
    assert source_id("https://lab.test/a") == source_id("https://www.lab.test/a/?utm_medium=x")


def test_the_manifest_is_readable_again() -> None:
    world = World()
    _, manifest = run(world)
    assert load_manifest(world.workspace(), MONDAY) == manifest
    assert Path(FOLDER).name == MONDAY
