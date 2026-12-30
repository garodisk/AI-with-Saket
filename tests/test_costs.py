"""What was used and what it cost: written down once, never guessed, and never mixed up."""

from datetime import timedelta
from decimal import Decimal

import httpx
import pytest

from saket_os import cli, costs
from saket_os import workspace as workspace_module
from saket_os.cli import main
from saket_os.costs import By, Period, runs_since, since, summary, workflow_name
from saket_os.errors import OwnerError, ServiceError
from saket_os.providers import Budget, Metered, Request, live_provider, openrouter
from saket_os.providers.base import CostlyError
from saket_os.research import commands, x_api
from saket_os.research.answers import Report
from saket_os.research.edition import run_edition
from saket_os.research.estimate import estimate
from saket_os.research.settings import load_research_settings, load_sources
from saket_os.research.versions import Component
from saket_os.settings import Auth, Job, RunMode, load_provider_settings
from saket_os.spending import Account, load_spending_settings, show_used
from saket_os.usage import METER, Line, Meter, Paid, RunRecord, merged, runs_of, used_since
from saket_os.workspace import has_google
from tests.test_providers import GOOD, Command, Service, claude, claude_says
from tests.test_providers import Line as Shape
from tests.test_x import ANSWER, NOW, account, live
from tests.world import MemoryStore, World, paid_x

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


def test_an_estimate_counts_every_search_and_names_what_is_left() -> None:
    world = World()
    free = load_research_settings()
    ask = (paid_x(free), load_sources(), load_provider_settings())
    none = estimate(world.workspace(), free, *ask[1:], load_spending_settings())
    assert "allow about $0.00" in none
    only_videos = (load_spending_settings(), [Component.YOUTUBE])
    assert "allow about $0.00" in estimate(world.workspace(), *ask, *only_videos)
    first = estimate(world.workspace(), *ask, load_spending_settings())
    assert "no finished edition yet" in first
    assert "- X API: $1.29\n" in first  # 7 searches of 10 posts, and 16 to look up
    world.workspace().account("x").set_aside(Decimal("4.5"))
    run_edition(world.workspace(), load_research_settings(), load_sources())
    second = estimate(world.workspace(), *ask, load_spending_settings())
    assert "The last edition, 2026-12-28, took" in second
    assert "- X API: $1.29, but only $" in second  # also when no search is due right now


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


GOOGLE = ("SAKET_GOOGLE_CLIENT_ID", "SAKET_GOOGLE_CLIENT_SECRET", "SAKET_GOOGLE_REFRESH_TOKEN")


@pytest.mark.parametrize("mode", [RunMode.DRY_RUN, RunMode.PRODUCTION])
def test_practice_and_real_runs_count_against_one_limit_in_drive(
    monkeypatch: pytest.MonkeyPatch, mode: RunMode
) -> None:
    drive = MemoryStore()
    monkeypatch.setattr(workspace_module, "drive_store", lambda _environment: drive)
    monkeypatch.setattr(workspace_module, "local_environment", dict)
    signed_in = dict.fromkeys((*GOOGLE, "SAKET_ALERT_EMAIL"), "made up")
    METER.begin("research run")
    workspace_module.open_workspace(mode, signed_in).account("x").set_aside(Decimal(3))
    METER.begin("research collect")
    other = workspace_module.open_workspace(RunMode.DRY_RUN, signed_in).account("x")
    assert other.spent == 3
    assert other.set_aside(Decimal(5)).usd == 2  # what is left of $5
    assert len([name for name in drive.files if name.startswith("spending/")]) == 2
    METER.begin("")


def test_two_runs_at_the_same_time_do_not_lose_each_others_money() -> None:
    world, limits = World(), load_spending_settings()

    class Slow(MemoryStore):
        """Reads what was there before the other run wrote."""

        other: Account | None = None

        def write(self, path: str, content: bytes) -> None:
            if self.other:
                other, self.other = self.other, None
                other.set_aside(Decimal(1))
            super().write(path, content)

    store = Slow()
    mine = Account("x", limits, store, world.now, "computer-research-run")
    store.other = Account("x", limits, store, world.now, "github-inbox-run")
    mine.set_aside(Decimal(1))
    assert mine.spent == 2


def test_the_record_from_before_still_counts() -> None:
    world = World()
    world.store.write("spending/2026-12.json", b'{"usd": {"x": "0.93"}}')
    x = world.workspace().account("x")
    x.set_aside(Decimal("0.07"))
    assert x.spent == 1


def test_a_request_that_the_months_limit_refused_was_never_sent() -> None:
    world, meter = World(), Meter()
    month = world.workspace().account("openrouter")
    month.set_aside(Decimal(5))
    line = Line(service="openrouter", sign_in="paid_key", paid=Paid.CHARGED)
    provider = claude(Command(claude_says(structured_output=GOOD)), Auth.PAID_KEY)
    metered = Metered(provider, Budget(Decimal(1)), month, line=line, meter=meter)
    with pytest.raises(OwnerError, match="used up"):
        metered.run(Request("Look", Shape))
    assert meter.lines == []


class Unreachable(MemoryStore):
    def names(self, folder: str) -> list[str]:
        raise ServiceError("Google Drive", "couldn't be reached")


def test_an_edition_is_finished_when_the_record_of_money_cannot_be_read() -> None:
    world = World()
    workspace = world.workspace()
    limits = load_spending_settings()
    workspace.books = Unreachable()
    workspace.account = lambda name: Account(name, limits, Unreachable(), world.now)
    outcome, manifest = run_edition(workspace, load_research_settings(), load_sources())
    assert outcome == "delivered"
    report = world.store.text(f"editions/{manifest.edition}/research.md")
    assert "record of money couldn't be read" in report
    show_used(workspace.accounts())  # says so, and doesn't fail


def test_an_edition_names_what_the_daily_collections_were_charged() -> None:
    world = World()
    paid = MONEY.model_copy(update={"charged_usd": Decimal("0.3")})
    record(world, paid, workflow="research collect", days=2)
    record(world, paid, workflow="research x", days=2)
    _, manifest = run_edition(world.workspace(), load_research_settings(), load_sources())
    report = world.store.text(f"editions/{manifest.edition}/research.md")
    assert "The daily collections before it were charged $0.30 more." in report


def test_what_a_failed_step_used_is_counted_by_the_next_run() -> None:
    world = World()
    workspace = world.workspace()

    def paid_and_failed(_request: object) -> Report:
        workspace.meter.add(MONEY.model_copy(update={"charged_usd": Decimal("0.4")}))
        raise ServiceError("Made up", "stopped")

    world.model.answers[Report] = paid_and_failed
    with pytest.raises(OwnerError):
        run_edition(workspace, load_research_settings(), load_sources())
    del world.model.answers[Report]
    _, manifest = run_edition(world.workspace(), load_research_settings(), load_sources())
    assert sum(line.charged_usd for line in manifest.services) == Decimal("0.4")


def test_only_what_was_added_is_left_after_taking_away_what_was_there() -> None:
    more = MONEY.model_copy(update={"charged_usd": Decimal("0.4"), "requests": 3})
    both = merged([PLAN, MONEY, more])
    [added] = used_since([PLAN, MONEY], both)
    assert (added.service, added.requests, added.charged_usd) == ("x", 3, Decimal("0.4"))
    assert used_since(both, both) == []


@pytest.fixture
def world() -> World:
    return World()
