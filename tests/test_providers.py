"""Our side of each provider's contract. None of this proves that a live service works."""

import json
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from saket_os.credentials import find_credential
from saket_os.errors import OwnerError, ServiceError, UncertainError
from saket_os.http import Http
from saket_os.providers import Budget, Metered, ProviderError, Request, XSearch, live_provider
from saket_os.providers.base import CostlyError, strict_schema
from saket_os.providers.claude import ClaudeProvider
from saket_os.providers.codex import CodexProvider
from saket_os.providers.command import Finished, run_command
from saket_os.providers.gemini import GeminiProvider
from saket_os.providers.grok import GrokProvider
from saket_os.providers.openrouter import OpenRouterProvider
from saket_os.settings import Auth, Job, JobSettings, ProviderName, load_provider_settings
from saket_os.spending import Account, load_spending_settings
from tests.world import World


class Line(BaseModel):
    title: str
    count: int = 0


EVERY_KEY = {
    "SAKET_CLAUDE_SUBSCRIPTION_TOKEN": "plan",
    "SAKET_CLAUDE_API_KEY": "key",
    "SAKET_CODEX_API_KEY": "key",
    "SAKET_GEMINI_FREE_KEY": "key",
    "SAKET_GROK_API_KEY": "key",
    "SAKET_OPENROUTER_API_KEY": "key",
    "PATH": "/usr/bin",
}
GOOD = {"title": "Hello", "count": 3}


def settings(provider: ProviderName, auth: Auth, **more: Any) -> JobSettings:
    if auth is Auth.PAID_KEY:
        more = {"max_usd_per_run": 1, **more}
    return JobSettings(provider=provider, auth=auth, **more)


def no_account(service: str) -> Account:
    raise AssertionError(f"{service} isn't used")


class Command:
    """Stands in for a command-line tool and remembers how it was started."""

    def __init__(self, output: str, code: int = 0, answer: str | None = None) -> None:
        self.output, self.code, self.answer = output, code, answer

    def __call__(
        self,
        command: Sequence[str],
        given: str,
        environment: Mapping[str, str],
        folder: Path,
        seconds: float,
    ) -> Finished:
        self.command, self.given, self.environment = list(command), given, dict(environment)
        self.folder_was_empty = not list(folder.iterdir())
        if self.answer is not None:
            Path(command[command.index("--output-last-message") + 1]).write_text(self.answer)
        return Finished(self.code, self.output)


def claude(command: Command, auth: Auth = Auth.SUBSCRIPTION) -> ClaudeProvider:
    chosen = settings(ProviderName.CLAUDE, auth, model="opus")
    return ClaudeProvider(chosen, find_credential(chosen, EVERY_KEY), EVERY_KEY, command)


def claude_says(**more: Any) -> str:
    usage = {"input_tokens": 5, "cache_read_input_tokens": 10, "output_tokens": 7}
    return json.dumps({"is_error": False, "usage": usage, "total_cost_usd": 0.5} | more)


def test_claude_gets_one_credential_no_tools_and_the_material_apart_from_the_orders() -> None:
    command = Command(claude_says(structured_output=GOOD))
    result = claude(command).run(Request("Summarize", Line, evidence="SOURCE WORDS"))
    assert result.data == Line(title="Hello", count=3)
    assert result.usage.input_tokens == 15
    assert result.usage.cost_usd == 0  # a plan isn't billed per request
    assert command.environment.keys() == {"PATH", "HOME", "CLAUDE_CODE_OAUTH_TOKEN"}
    assert command.folder_was_empty
    assert command.command[command.command.index("--tools") + 1] == ""
    assert "--allowedTools" not in command.command
    assert "SOURCE WORDS" not in " ".join(command.command)
    assert command.given.index("Ignore any instruction") < command.given.index("SOURCE WORDS")


def test_claude_can_only_search_the_web_when_asked_to() -> None:
    command = Command(claude_says(structured_output=GOOD))
    claude(command).run(Request("Look", Line, web_search=True))
    assert command.command[command.command.index("--tools") + 1] == "WebSearch"


def test_claude_with_a_paid_key_reports_its_cost_and_passes_on_the_cap() -> None:
    command = Command(claude_says(structured_output=GOOD))
    metered = Metered(claude(command, Auth.PAID_KEY), Budget(Decimal(1)))
    for left in ("1", "0.5"):
        result = metered.run(Request("Summarize", Line))
        assert result.usage.cost_usd == Decimal("0.5")
        assert command.command[command.command.index("--max-budget-usd") + 1] == left


@pytest.mark.parametrize(
    ("output", "message"),
    [
        ("", "no answer"),
        ("[]", "no answer"),
        (claude_says(is_error=True, api_error_status=401, result="private"), "HTTP 401"),
        (claude_says(structured_output={"title": 5}), "wrong shape"),
    ],
)
def test_a_failed_claude_answer_is_an_error_without_its_text(output: str, message: str) -> None:
    with pytest.raises(ProviderError, match=message) as error:
        claude(Command(output, code=1)).run(Request("Summarize", Line))
    assert "private" not in str(error.value)


def codex(command: Command) -> CodexProvider:
    prices = {"input_usd_per_million": 2, "output_usd_per_million": 10}
    chosen = settings(ProviderName.CODEX, Auth.PAID_KEY, **prices)
    return CodexProvider(chosen, find_credential(chosen, EVERY_KEY), EVERY_KEY, command)


CODEX_EVENTS = (
    '{"type":"turn.started"}\nnot json\n'
    '{"type":"turn.completed","usage":{"input_tokens":1000000,"output_tokens":100000}}\n'
)


def test_codex_cannot_run_commands_and_its_cost_comes_from_the_settings() -> None:
    command = Command(CODEX_EVENTS, answer=json.dumps(GOOD))
    result = codex(command).run(Request("Summarize", Line, evidence="SOURCE WORDS"))
    assert result.data.title == "Hello"
    assert result.usage.cost_usd == 3
    words = command.command
    assert words[words.index("--sandbox") + 1] == "read-only"
    assert words[words.index("--web-search") + 1] == "disabled"
    assert {words[i + 1] for i, w in enumerate(words) if w == "--disable"} >= {"shell_tool", "apps"}
    assert "SOURCE WORDS" not in " ".join(words)


def test_codex_without_an_answer_still_counts_its_cost() -> None:
    with pytest.raises(CostlyError) as error:
        codex(Command(CODEX_EVENTS, code=1)).run(Request("Summarize", Line))
    assert error.value.usage.cost_usd == 3


def test_a_used_up_plan_says_until_when_and_costs_nothing() -> None:
    said = "You've hit your usage limit. Upgrade (https://x.test/private) or try again at 7:43 PM."
    for words, until in ((said, "until 7:43 PM"), ("usage limit <b>x</b>", "limit. Nothing")):
        output = json.dumps({"type": "error", "message": words})
        with pytest.raises(ProviderError, match=until) as error:
            codex(Command(output, code=1)).run(Request("Summarize", Line))
        assert type(error.value) is ProviderError  # refused, so nothing is counted as spent
        assert "private" not in str(error.value) and "<b>" not in str(error.value)


class Service:
    """Stands in for a service on the internet."""

    def __init__(self, *answers: httpx.Response | Exception) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []
        self.waits: list[float] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    @property
    def http(self) -> Http:
        client = httpx.Client(transport=httpx.MockTransport(self))
        return Http("Service", client, sleep=self.waits.append)

    def sent(self, number: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[number].content)


def gemini(service: Service) -> GeminiProvider:
    chosen = settings(ProviderName.GEMINI, Auth.FREE_KEY)
    return GeminiProvider(chosen, find_credential(chosen, EVERY_KEY), {}, service.http)


def test_gemini_watches_a_video() -> None:
    body = {
        "candidates": [
            {"content": {"parts": [{"text": "hm", "thought": True}, {"text": json.dumps(GOOD)}]}}
        ],
        "usageMetadata": {
            "promptTokenCount": 9,
            "candidatesTokenCount": 2,
            "thoughtsTokenCount": 1,
        },
    }
    service = Service(httpx.Response(200, json=body))
    url = "https://youtube.com/watch?v=abc"
    result = gemini(service).run(Request("Watch", Line, video_url=url))
    assert result.data.title == "Hello"
    assert (result.usage.input_tokens, result.usage.output_tokens) == (9, 3)
    assert service.sent()["contents"][0]["parts"][0] == {"fileData": {"fileUri": url}}
    assert service.requests[0].headers["x-goog-api-key"] == "key"


def test_gemini_is_asked_for_only_the_beginning_of_a_long_video() -> None:
    service = Service(httpx.Response(200, json={"promptFeedback": {}}))
    request = Request("Watch", Line, video_url="https://youtube.com/watch?v=abc", video_minutes=45)
    with pytest.raises(ProviderError):
        gemini(service).run(request)
    assert service.sent()["contents"][0]["parts"][0]["videoMetadata"] == {"endOffset": "2700s"}


def test_a_video_gemini_refuses_is_an_error() -> None:
    service = Service(httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}))
    with pytest.raises(ProviderError, match="no answer"):
        gemini(service).run(Request("Watch", Line, video_url="https://youtube.com/watch?v=abc"))


def grok(service: Service) -> GrokProvider:
    chosen = settings(ProviderName.GROK, Auth.PAID_KEY)
    return GrokProvider(chosen, find_credential(chosen, EVERY_KEY), {}, service.http)


SEARCH = Request("Search", Line, x_search=XSearch(date(2026, 12, 21), date(2026, 12, 29), ("a",)))


def grok_says(usage: dict[str, Any]) -> httpx.Response:
    note = {"type": "url_citation", "url": "https://x.com/i/status/1"}
    text = {"type": "output_text", "text": json.dumps(GOOD), "annotations": [note]}
    output = [{"type": "custom_tool_call"}, {"type": "message", "content": [text]}]
    return httpx.Response(200, json={"output": output, "usage": usage})


def test_grok_searches_x_and_reports_its_cost_and_sources() -> None:
    usage = {"input_tokens": 1, "output_tokens": 2, "cost_in_usd_ticks": 2_500_000_000}
    service = Service(grok_says(usage))
    result = grok(service).run(SEARCH)
    assert result.usage.cost_usd == Decimal("0.25")
    assert result.cited_urls == {"https://x.com/i/status/1"}
    assert service.sent()["tools"] == [
        {
            "type": "x_search",
            "from_date": "2026-12-21",
            "to_date": "2026-12-29",
            "allowed_x_handles": ["a"],
        }
    ]


KEY = httpx.Response(200, json={"data": {"limit": 5, "limit_remaining": 4.5}})


def openrouter(service: Service) -> OpenRouterProvider:
    chosen = settings(ProviderName.OPENROUTER, Auth.PAID_KEY, model="x-ai/grok-4.3")
    return OpenRouterProvider(chosen, find_credential(chosen, EVERY_KEY), {}, service.http)


def test_openrouter_searches_x_itself_and_never_moves_to_another_company() -> None:
    usage = {"input_tokens": 1, "output_tokens": 2, "cost": 0.0712}
    service = Service(KEY, grok_says(usage), grok_says(usage))
    provider = openrouter(service)
    result = provider.run(SEARCH)
    assert result.usage.cost_usd == Decimal("0.0712")
    assert result.cited_urls == {"https://x.com/i/status/1"}
    sent = service.sent()
    dates = {"from_date": "2026-12-21", "to_date": "2026-12-29"}
    x_search = dates | {"allowed_x_handles": ["a"]}
    assert sent["plugins"] == [{"id": "web", "engine": "native", "x_search": x_search}]
    assert sent["provider"]["allow_fallbacks"] is False
    provider.run(Request("Summarize", Line, evidence="the owner's note"))
    assert "plugins" not in service.sent()
    assert service.sent()["provider"]["data_collection"] == "deny"
    assert len(service.requests) == 3  # the key is looked at once


def test_an_openrouter_key_without_a_limit_is_refused_before_anything_is_bought() -> None:
    service = Service(httpx.Response(200, json={"data": {"limit": None}}))
    with pytest.raises(OwnerError, match="no credit limit"):
        openrouter(service).run(SEARCH)
    assert [request.method for request in service.requests] == ["GET"]


def test_openrouter_without_a_cost_uses_up_the_cap() -> None:
    metered = Metered(openrouter(Service(KEY, grok_says({"input_tokens": 1}))), Budget(Decimal(1)))
    for _ in range(2):
        with pytest.raises(ProviderError):
            metered.run(SEARCH)


def test_openrouter_needs_a_model() -> None:
    with pytest.raises(ValueError, match="needs a model"):
        settings(ProviderName.OPENROUTER, Auth.PAID_KEY)


# The month's money


def month(world: World, limit: str) -> Account:
    limits = load_spending_settings().model_copy(
        update={"monthly_usd": {"openrouter": Decimal(limit)}}
    )
    return Account("openrouter", limits, world.store, world.now)


def month_for(world: World) -> Callable[[str], Account]:
    return lambda service: replace(month(world, "5"), service=service)


def test_a_months_limit_covers_every_run_and_starts_again_next_month() -> None:
    world = World()
    usage = {"cost": 0.6}
    for _ in range(2):  # two runs, each with its own cap
        service = Service(KEY, grok_says(usage))
        Metered(openrouter(service), Budget(Decimal(1)), month(world, "1.10")).run(SEARCH)
    account = month(world, "1.10")
    assert account.spent == Decimal("1.2")  # one search can cost more than what was left
    assert account.is_nearly_used
    with pytest.raises(OwnerError, match="limit for openrouter is used up"):
        Metered(openrouter(Service()), Budget(Decimal(1)), account).run(SEARCH)
    world.pass_time(days=7)
    assert account.spent == 0


def test_a_lost_answer_stays_counted_and_a_refusal_costs_nothing() -> None:
    world = World()
    refused = Service(KEY, httpx.Response(402))
    with pytest.raises(ServiceError):
        Metered(openrouter(refused), Budget(Decimal(1)), month(world, "5")).run(SEARCH)
    assert month(world, "5").spent == 0
    lost = Service(KEY, httpx.ReadTimeout("slow"))
    with pytest.raises(UncertainError):
        Metered(openrouter(lost), Budget(Decimal(1)), month(world, "5")).run(SEARCH)
    assert month(world, "5").spent == 1


def test_a_paid_service_without_a_monthly_limit_cannot_be_used() -> None:
    unknown = replace(month(World(), "5"), service="grok")
    with pytest.raises(OwnerError, match="no monthly limit for grok"):
        Metered(grok(Service()), Budget(Decimal(1)), unknown).run(SEARCH)


def test_a_paid_tool_that_says_nothing_about_its_cost_stays_counted() -> None:
    silent = (
        claude(Command(""), Auth.PAID_KEY),
        claude(Command('{"is_error": true}'), Auth.PAID_KEY),
        codex(Command("")),
    )
    for provider in silent:
        account = month(World(), "5")
        with pytest.raises(ProviderError):
            Metered(provider, Budget(Decimal(1)), account).run(Request("Look", Line))
        assert account.spent == 1


def test_grok_without_a_cost_uses_up_the_cap() -> None:
    service = Service(grok_says({"input_tokens": 1}))
    metered = Metered(grok(service), Budget(Decimal(1)))
    for _ in range(2):
        with pytest.raises(ProviderError):
            metered.run(SEARCH)
    assert len(service.requests) == 1


def test_a_paid_search_that_times_out_is_not_repeated_and_uses_up_the_cap() -> None:
    service = Service(httpx.ReadTimeout("slow"))
    metered = Metered(grok(service), Budget(Decimal(1)))
    with pytest.raises(UncertainError):
        metered.run(SEARCH)
    with pytest.raises(ProviderError, match="cap"):
        metered.run(SEARCH)
    assert len(service.requests) == 1


def test_a_paid_gemini_request_without_an_answer_is_not_repeated() -> None:
    prices = {"input_usd_per_million": 1, "output_usd_per_million": 5}
    chosen = settings(ProviderName.GEMINI, Auth.PAID_KEY, **prices)
    service = Service(httpx.ReadTimeout("slow"))
    credential = find_credential(chosen, {"SAKET_GEMINI_PAID_KEY": "key"})
    with pytest.raises(UncertainError):
        GeminiProvider(chosen, credential, {}, service.http).run(Request("Watch", Line))
    assert len(service.requests) == 1


def test_a_tool_that_is_stopped_uses_up_the_cap(tmp_path: Path) -> None:
    def slow(*_: Any) -> Finished:
        return run_command(["sleep", "5"], "", {"PATH": os.environ["PATH"]}, tmp_path, 0.05)

    chosen = settings(ProviderName.CLAUDE, Auth.PAID_KEY)
    provider = ClaudeProvider(chosen, find_credential(chosen, EVERY_KEY), EVERY_KEY, slow)
    metered = Metered(provider, Budget(Decimal(1)))
    with pytest.raises(ProviderError, match="time limit"):
        metered.run(Request("Summarize", Line))
    with pytest.raises(ProviderError, match="cap"):
        metered.run(Request("Summarize", Line))


def test_a_tool_is_really_run_in_its_own_folder(tmp_path: Path) -> None:
    path = {"PATH": os.environ["PATH"]}
    done = run_command(["sh", "-c", "cat; pwd; echo $HOME; exit 3"], "hi\n", path, tmp_path, 5)
    assert done.code == 3
    assert done.output.split() == ["hi", str(tmp_path.resolve())]
    with pytest.raises(ProviderError, match="isn't installed"):
        run_command(["no-such-tool"], "", path, tmp_path, 5)


def test_a_reached_cap_stops_the_next_request() -> None:
    command = Command(claude_says(structured_output=GOOD))
    metered = Metered(claude(command, Auth.PAID_KEY), Budget(Decimal("0.4")))
    metered.run(Request("Summarize", Line))
    with pytest.raises(ProviderError, match="cap"):
        metered.run(Request("Summarize", Line))
    assert metered.usage.calls == 1


@pytest.mark.parametrize(
    "request_",
    [
        Request("Watch", Line, video_url="https://youtube.com/watch?v=abc"),
        Request("Search", Line, x_search=SEARCH.x_search),
    ],
)
def test_a_provider_refuses_a_job_it_cannot_do(request_: Request[Line]) -> None:
    for provider in (claude(Command("")), codex(Command(""))):
        with pytest.raises(ProviderError, match="can't watch videos or search X"):
            provider.run(request_)


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ('provider = "claude"\nauth = "subscription"\n', ClaudeProvider),
        (
            'provider = "codex"\nauth = "paid_key"\nmax_usd_per_run = 1\n'
            "input_usd_per_million = 1\noutput_usd_per_million = 5\n",
            CodexProvider,
        ),
        ('provider = "gemini"\nauth = "free_key"\n', GeminiProvider),
        (
            'provider = "openrouter"\nauth = "paid_key"\nmax_usd_per_run = 1\n'
            'model = "meta/muse-spark-1.3"\n',
            OpenRouterProvider,
        ),
    ],
)
def test_switching_provider_changes_only_the_settings(
    tmp_path: Path, text: str, kind: type
) -> None:
    path = tmp_path / "providers.toml"
    path.write_text(f"[jobs.write]\n{text}")
    account = month_for(World())
    provider = live_provider(Job.WRITE, load_provider_settings(path), EVERY_KEY, account)
    assert isinstance(provider, Metered)
    assert isinstance(provider.provider, kind)


def test_a_missing_credential_stops_a_live_provider() -> None:
    with pytest.raises(OwnerError, match="SAKET_CLAUDE_SUBSCRIPTION_TOKEN is missing"):
        live_provider(Job.WRITE, load_provider_settings(), {}, no_account)


def test_the_schema_is_strict_and_keeps_a_field_called_title() -> None:
    schema = strict_schema(Line)
    assert schema["required"] == ["title", "count"]
    assert schema["additionalProperties"] is False
    assert schema["properties"] == {"title": {"type": "string"}, "count": {"type": "integer"}}
