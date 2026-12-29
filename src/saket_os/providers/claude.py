"""Claude, through the Claude Code command-line tool. Works with a personal plan or an API key."""

import json
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel

from saket_os.credentials import Credential
from saket_os.providers.base import (
    CostlyError,
    ProviderError,
    Request,
    Result,
    UnknownCostError,
    Usage,
    checked,
    prompt,
    strict_schema,
)
from saket_os.providers.command import Runner, Workplace, run_command
from saket_os.settings import Auth, JobSettings

SYSTEM = "You research and write for one creator. Answer only in the shape you are asked for."


class ClaudeProvider:
    def __init__(
        self,
        settings: JobSettings,
        credential: Credential,
        environment: Mapping[str, str],
        runner: Runner = run_command,
    ) -> None:
        self.settings = settings
        self.workplace = Workplace(credential, environment, runner)

    def run[Output: BaseModel](self, request: Request[Output]) -> Result[Output]:
        if request.video_url or request.x_search:
            raise ProviderError("claude can't watch videos or search X")

        def command(_home: Path) -> Sequence[str]:
            return self._command(request)

        finished, _ = self.workplace.run(command, prompt(request), self.settings.timeout_minutes)
        try:
            answer = json.loads(finished.output)
        except ValueError:
            answer = None
        if not isinstance(answer, dict):
            raise UnknownCostError(f"claude stopped with code {finished.code} and no answer")
        if self.settings.auth is Auth.PAID_KEY and answer.get("total_cost_usd") is None:
            raise UnknownCostError("claude didn't say what its answer cost")
        usage = self._usage(answer)
        if answer.get("is_error") or "structured_output" not in answer:
            status = answer.get("api_error_status")
            reason = f" (HTTP {status})" if isinstance(status, int) else ""
            raise CostlyError(f"claude couldn't answer{reason}", usage)
        return Result(checked("claude", request.output, answer["structured_output"], usage), usage)

    def _command[Output: BaseModel](self, request: Request[Output]) -> list[str]:
        tools = "WebSearch" if request.web_search else ""
        command = ["claude", "-p", "--output-format", "json", "--system-prompt", SYSTEM]
        command += ["--json-schema", json.dumps(strict_schema(request.output))]
        command += ["--tools", tools, "--strict-mcp-config"]
        command += ["--no-session-persistence", "--disable-slash-commands"]
        if tools:
            command += ["--allowedTools", tools]
        if self.settings.model:
            command += ["--model", self.settings.model]
        if request.max_usd is not None:
            command += ["--max-budget-usd", str(request.max_usd)]
        return command

    def _usage(self, answer: dict[str, object]) -> Usage:
        counts = answer.get("usage")
        counts = counts if isinstance(counts, dict) else {}
        read = sum(
            int(counts.get(name) or 0)
            for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        )
        # On a plan the tool still reports an API price, but nothing is charged.
        paid = self.settings.auth is Auth.PAID_KEY
        cost = Decimal(str(answer.get("total_cost_usd") or 0)) if paid else Decimal(0)
        said = answer.get("total_cost_usd")
        worth = None if paid or said is None else Decimal(str(said))
        wrote = int(counts.get("output_tokens") or 0)
        return Usage(1, read, wrote, cost, _model(answer) or self.settings.model or "", worth)


def _model(answer: dict[str, object]) -> str:
    """The one that wrote the most. The tool may use a small one for its own chores."""
    models = answer.get("modelUsage")
    if not isinstance(models, dict) or not models:
        return ""
    return str(max(models, key=lambda name: (models[name] or {}).get("outputTokens") or 0))
