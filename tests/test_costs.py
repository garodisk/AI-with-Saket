"""What was used and what it cost: written down once, never guessed, and never mixed up."""

from datetime import timedelta
from decimal import Decimal

import httpx
import pytest

from saket_os import cli, costs
from saket_os.cli import main
from saket_os.costs import By, Period, runs_since, since, summary, workflow_name
from saket_os.errors import OwnerError, ServiceError
from saket_os.providers import Budget, Metered, Request, live_provider, openrouter
from saket_os.providers.base import CostlyError
from saket_os.research import commands, x_api
from saket_os.research.edition import run_edition
from saket_os.research.estimate import estimate
from saket_os.research.settings import load_research_settings, load_sources
from saket_os.settings import Auth, Job, load_provider_settings
from saket_os.spending import load_spending_settings
from saket_os.usage import METER, Line, Meter, Paid, RunRecord, merged, runs_of
from saket_os.workspace import has_google
from tests.test_providers import GOOD, Command, Service, claude, claude_says
from tests.test_providers import Line as Shape
from tests.test_x import ANSWER, NOW, account, live
from tests.world import World

PLAN = Line(service="claude", model="a-model", sign_in="subscription", paid=Paid.PLAN, requests=2)
MONEY = Line(service="x", sign_in="paid_key", paid=Paid.CHARGED, from_prices=True)


def record(world: World, *lines: Line, workflow: str = "research run", days: float = 0) -> None:
    meter = Meter(now=lambda: world.now() - timedelta(days=days))
    meter.begin(workflow)
    meter.store, meter.lines = world.store, list(lines)
    assert meter.finish(True)


def shown(world: World, period: Period, by: By = By.SERVICE) -> str:
    now, accounts = world.now(), world.workspace().accounts()
    month = runs_since(world.store, since(Period.MONTH, now), now)
    records = runs_since(world.store, since(period, now), now)
    return summary("Use", records, month, accounts, by)


def test_a_plan_is_recorded_with_its_api_price_and_nothing_charged() -> None:
    answer = claude_says(
        structured_output=GOOD,
        modelUsage={"small": {"outputTokens": 2}, "claude-large": {"outputTokens": 90}},
    )
    meter = Meter()
    line = Line(service="claude", sign_in="subscription", job="write", paid=Paid.PLAN)
    Metered(claude(Command(answer)), Budget(None), line=line, meter=meter).run(
        Request("Look", Shape)
    )
    [kept] = meter.lines
    assert (kept.model, kept.requests, kept.errors) == ("claude-large", 1, 0)
    assert (kept.charged_usd, kept.api_price_usd) == (0, Decimal("0.5"))
    assert line.requests == 0  # the pattern isn't used up


def test_a_failed_request_is_counted_with_what_it_used() -> None:
    meter = Meter()
    line = Line(service="claude", sign_in="paid_key", paid=Paid.CHARGED)
    provider = claude(Command(claude_says(is_error=True)), Auth.PAID_KEY)
    with pytest.raises(CostlyError):
        Metered(provider, Budget(Decimal(1)), line=line, meter=meter).run(Request("Look", Shape))
    [kept] = meter.lines
    assert (kept.requests, kept.errors, kept.charged_usd) == (1, 1, Decimal("0.5"))


def test_a_lost_paid_answer_is_not_written_down_as_a_charge() -> None:
    meter = Meter()
    line = Line(service="claude", sign_in="paid_key", paid=Paid.CHARGED)
    provider = claude(Command("nothing readable"), Auth.PAID_KEY)
    with pytest.raises(OwnerError):
        Metered(provider, Budget(Decimal(1)), line=line, meter=meter).run(Request("Look", Shape))
    [kept] = meter.lines
    assert kept.charged_usd == 0
    assert kept.units == {"usd that may be charged": 1}


def test_a_request_that_was_sent_again_says_so() -> None:
    http = Service(httpx.Response(503), httpx.Response(200, json={"data": {}})).http
    meter = Meter()
    line = Line(service="youtube", sign_in="free_key", paid=Paid.FREE)
    with meter.timed(line, lambda: http.repeats):
        http.json("GET", "https://api.test/")
    assert (meter.lines[0].requests, meter.lines[0].retries) == (1, 1)


def test_x_counts_a_post_and_an_author_once_a_day_as_x_does() -> None:
    world, meter = World(), Meter()
    x = live(Service(*[httpx.Response(200, json=ANSWER)] * 2), account(world))
    x.meter = meter
    for _ in range(2):
        x.search("(AI)", NOW - timedelta(days=3), 10)
    [kept] = meter.lines
    assert kept.units == {"posts": 4, "authors": 2}
    assert kept.charged_usd == Decimal("0.02")  # two posts and one author
    assert account(world).spent == Decimal("0.02")


def test_a_run_is_saved_once_with_nothing_private_in_it() -> None:
    world = World()
    record(world, PLAN)
    [name] = world.store.files
    assert name.startswith("usage/2026-12/29-")
    [run] = runs_of(world.store, "2026-12")
    assert (run.workflow, run.place, run.finished) == ("research run", "computer", True)
    empty = Meter()
    empty.begin("research run")
    empty.store = world.store
    assert empty.finish(True) is None
    assert set(RunRecord.model_fields) == {
        "workflow",
        "place",
        "started",
        "minutes",
        "finished",
        "lines",
    }


def test_money_plans_and_free_use_stay_apart() -> None:
    world = World()
    plan = PLAN.model_copy(update={"api_price_usd": Decimal("7.5"), "input_tokens": 1000})
    free = Line(service="gemini", sign_in="free_key", paid=Paid.FREE, units={"video minutes": 12})
    paid = MONEY.model_copy(update={"charged_usd": Decimal("0.93"), "units": {"posts": 70}})
    record(world, plan, free, paid)
    text = shown(world, Period.TODAY)
    assert "**Charged: $0.93.** $0.93 of it is worked out from price lists" in text
    assert "would have cost about $7.50 through an API" in text
    assert "| Gemini | - | free tier (free_key) |" in text
    assert "12 video minutes" in text
    assert "Their tools don't say" in text


def test_periods_and_the_most_expensive_workflow_first() -> None:
    world = World()  # Monday 21:05 in New York
    record(world, PLAN, workflow="drafts create")
    record(world, MONEY.model_copy(update={"charged_usd": Decimal(1)}), days=3)
    assert "drafts create" in shown(world, Period.TODAY, By.WORKFLOW)
    assert "research run" not in shown(world, Period.WEEK, By.WORKFLOW)
    month = shown(world, Period.MONTH, By.WORKFLOW)
    assert month.index("research run") < month.index("drafts create")
    assert "2026-12-25 21:05 research run" in shown(world, Period.MONTH, By.RUN)
    world.pass_time(days=1)
    assert "No use was recorded" in shown(world, Period.TODAY)


def test_a_budget_warns_at_80_percent_and_names_what_has_no_details() -> None:
    world = World()
    money = world.workspace().account("x")
    money.set_aside(Decimal("3.9"))
    assert "**Careful:**" not in shown(world, Period.MONTH)
    money.set_aside(Decimal("0.1"))
    text = shown(world, Period.MONTH)
    assert "X API has used $4.00 of this month's $5." in text
    assert "X API: $4.00 of this month's amount has no details" in text
    assert "| X API | $4.00 | $5 | $1.00 |" in text


def test_the_edition_and_its_email_say_what_it_used() -> None:
    world = World()
    workspace = world.workspace()
    workspace.meter.add(MONEY.model_copy(update={"charged_usd": Decimal("0.4"), "requests": 3}))
    workspace.account("x").set_aside(Decimal("4.5"))
    _, manifest = run_edition(workspace, load_research_settings(), load_sources())
    report = world.store.text(f"editions/{manifest.edition}/research.md")
    assert "## What this edition used" in report
    assert "- X API: 3 requests. Paid with: $0.40." in report
    assert manifest.services[0].charged_usd == Decimal("0.4")
    body = world.mail.sent[0][1]
    assert "Charged for it: $0.40." in body
    assert "X API has used $4.50" in body


def test_an_estimate_never_promises_more_than_the_budget_holds() -> None:
    world = World()
    ask = (load_research_settings(), load_sources(), load_provider_settings())
    first = estimate(world.workspace(), *ask, load_spending_settings())
    assert "no finished edition yet" in first
    assert "X API: at most $1.29" in first  # 7 searches of 10 posts, and 16 to look up
    world.workspace().account("x").set_aside(Decimal("4.5"))
    run_edition(world.workspace(), load_research_settings(), load_sources())
    second = estimate(world.workspace(), *ask, load_spending_settings())
    assert "The last edition, 2026-12-28, took" in second
    assert "because only that is left" in second or "X API: at most $0.24" in second


def test_the_services_own_counts_are_shown_next_to_ours(world: World) -> None:
    key = {"usage_monthly": 0.461, "limit": 5, "limit_remaining": 4.539}
    said = openrouter.usage_report("key", Service(httpx.Response(200, json={"data": key})).http)
    assert said == "$0.46 this month, and $4.54 left of this key's limit of $5.00"
    data = {"project_usage": "70", "cap_reset_day": 5}
    said = x_api.usage_report("token", Service(httpx.Response(200, json={"data": data})).http)
    assert said.startswith("70 posts in its own month")
    for ask in (openrouter.usage_report, x_api.usage_report):
        with pytest.raises(ServiceError):
            ask("key", Service(httpx.Response(200, json={"data": {}})).http)

    def refused() -> str:
        raise ServiceError("X", "refused the request", 401)

    workspace = world.workspace()
    workspace.reports = {"openrouter": lambda: "$0.46 this month", "x": refused}
    lines = costs.compare(workspace)
    assert lines[0] == "OpenRouter: We count $0.00 this month. It says: $0.46 this month."
    assert "couldn't be asked" in lines[1]


def test_the_command_keeps_its_record_even_when_it_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    world = World()

    def fails(_mode: object) -> None:
        METER.store = world.store
        METER.add(PLAN)
        raise OwnerError("stopped")

    monkeypatch.setattr(commands, "open_workspace", fails)
    assert main(["research", "run", "--mode", "dry-run"]) == 1
    month = f"{METER.now():%Y-%m}"
    [run] = runs_of(world.store, month)
    assert (run.workflow, run.finished) == ("research run", False)
    names = [name for name in world.store.files if name.endswith(".md")]
    assert any("/week-" in name for name in names)
    assert any("/month-" in name for name in names)
    assert "a-model" not in capsys.readouterr().out
    METER.begin("")


def test_a_record_that_cannot_be_saved_does_not_fail_the_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(METER, "finish", lambda _finished: 1 / 0)
    cli.write_down(True)


def test_names_that_are_safe_to_keep() -> None:
    assert workflow_name(["inbox", "draft", "my private thought"]) == "inbox draft"
    assert workflow_name(["spending", "--mode", "production"]) == "spending"
    assert workflow_name([]) == ""
    same = merged([PLAN, PLAN, PLAN.model_copy(update={"job": "write"})])
    assert [line.requests for line in same] == [4, 2]


def test_the_shared_record_needs_the_whole_google_sign_in() -> None:
    names = ("SAKET_GOOGLE_CLIENT_ID", "SAKET_GOOGLE_CLIENT_SECRET", "SAKET_GOOGLE_REFRESH_TOKEN")
    assert has_google(dict.fromkeys(names, "made up"))
    assert not has_google(dict.fromkeys(names[:2], "made up"))


def test_every_live_provider_is_metered() -> None:
    provider = live_provider(
        Job.WRITE,
        load_provider_settings(),
        {"SAKET_CLAUDE_SUBSCRIPTION_TOKEN": "made up"},
        World().workspace().account,
        meter=Meter(),
    )
    assert isinstance(provider, Metered)
    assert provider.line is not None
    assert (provider.line.service, provider.line.paid) == ("claude", Paid.PLAN)


@pytest.fixture
def world() -> World:
    return World()
