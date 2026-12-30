"""OpenAI models, through the Codex command-line tool. A ChatGPT plan works on a Mac only."""

import json
import re
from collections.abc import Mapping, Sequence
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
    priced,
    prompt,
    strict_schema,
)
from saket_os.providers.command import Runner, Workplace, run_command
from saket_os.settings import JobSettings

# Everything that could act instead of answer.
AGAIN_AT = re.compile(r"try again at (\w[\w:, ]{0,30}\w)")
SWITCHED_OFF = (
    "shell_tool",
    "unified_exec",
    "apps",
    "plugins",
    "browser_use",
    "computer_use",
    "image_generation",
)


class CodexProvider:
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
            raise ProviderError("codex can't watch videos or search X")

        def command(home: Path) -> Sequence[str]:
            schema = home / "schema.json"
            schema.write_text(json.dumps(strict_schema(request.output)))
            return self._command(request, schema, home / "answer.json")

        finished, answers = self.workplace.run(
            command, prompt(request), self.settings.timeout_minutes
        )
        usage = self._usage(finished.output)
        if usage is None and (until := _plan_is_used_up(finished.output)) is not None:
            raise ProviderError(
                f"The ChatGPT plan has reached its usage limit{until}. Nothing was charged, and "
                "no other provider was used. Try again then"
            )
        if usage is None:
            raise UnknownCostError(f"codex stopped with code {finished.code} and no token counts")
        if finished.code != 0 or "answer.json" not in answers:
            raise CostlyError(f"codex stopped with code {finished.code} and no answer", usage)
        return Result(checked("codex", request.output, answers["answer.json"], usage), usage)

    def _command[Output: BaseModel](
        self, request: Request[Output], schema: Path, answer: Path
    ) -> list[str]:
        command = ["codex", "exec", "-", "--json", "--output-schema", str(schema)]
        command += ["--output-last-message", str(answer), "--sandbox", "read-only"]
        command += ["--skip-git-repo-check", "--ephemeral", "--ignore-user-config"]
        command += ["--no-subagents", "--web-search", "live" if request.web_search else "disabled"]
        for feature in SWITCHED_OFF:
            command += ["--disable", feature]
        if self.settings.model:
            command += ["--model", self.settings.model]
        return command

    def _usage(self, output: str) -> Usage | None:
        """Nothing if the tool never said how much it read and wrote."""
        total, counted = Usage(calls=1), False
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") == "turn.completed":
                counts = event.get("usage") or {}
                read = int(counts.get("input_tokens") or 0)
                wrote = int(counts.get("output_tokens") or 0)
                total += Usage(0, read, wrote, priced(self.settings, read, wrote))
                counted = True
        return total if counted else None


def _plan_is_used_up(output: str) -> str | None:
    """Until when, if Codex says so. Only a time is taken from its words."""
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        said = str(event.get("message", "")) if isinstance(event, dict) else ""
        if "usage limit" in said:
            until = AGAIN_AT.search(said)
            return f" until {until[1]}" if until else ""
    return None
