"""Grok, over its Responses API. It is used only to search X, and every search costs money."""

import json
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from saket_os.credentials import Credential
from saket_os.http import Http, bearer
from saket_os.providers.base import (
    CostlyError,
    ProviderError,
    Request,
    Result,
    Usage,
    checked,
    prompt,
    strict_schema,
)
from saket_os.settings import JobSettings

ADDRESS = "https://api.grok.com/v1/responses"
DEFAULT_MODEL = "grok-4.7"
TICKS_PER_USD = Decimal(10_000_000_000)
MAX_TURNS = 4
MAX_OUTPUT_TOKENS = 6000


class GrokProvider:
    def __init__(
        self,
        settings: JobSettings,
        credential: Credential,
        _environment: Mapping[str, str],
        http: Http | None = None,
    ) -> None:
        self.settings = settings
        self.credential = credential
        self.http = http or Http("Grok")

    def run[Output: BaseModel](self, request: Request[Output]) -> Result[Output]:
        search = request.x_search
        if search is None:
            raise ProviderError("grok is only set up to search X")
        tool: dict[str, Any] = {
            "type": "x_search",
            "from_date": search.since.isoformat(),
            "to_date": search.until.isoformat(),
        }
        if search.handles:
            tool["allowed_x_handles"] = list(search.handles)
        body = {
            "model": self.settings.model or DEFAULT_MODEL,
            "input": prompt(request),
            "tools": [tool],
            "max_turns": MAX_TURNS,
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "store": False,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "answer",
                    "schema": strict_schema(request.output),
                }
            },
        }
        # Never repeated by itself: a request that timed out may already have been charged.
        answer = self.http.json(
            "POST",
            ADDRESS,
            repeatable=False,
            headers=bearer(self.credential.value),
            json=body,
            timeout=self.settings.timeout_minutes * 60,
        )
        usage = self._usage(answer)
        text, cited = _text_and_citations(answer)
        if not text:
            raise CostlyError("grok gave no answer", usage)
        return Result(checked("grok", request.output, text, usage), usage, cited)

    def _usage(self, answer: dict[str, Any]) -> Usage:
        counts = answer.get("usage") or {}
        read, wrote = int(counts.get("input_tokens") or 0), int(counts.get("output_tokens") or 0)
        ticks = counts.get("cost_in_usd_ticks")
        if ticks is None:
            # Unknown cost: count the whole cap as spent, so that nothing more is asked.
            cap = self.settings.max_usd_per_run or Decimal(0)
            raise CostlyError("grok didn't report its cost", Usage(1, read, wrote, cap))
        return Usage(1, read, wrote, Decimal(ticks) / TICKS_PER_USD)


def _text_and_citations(answer: dict[str, Any]) -> tuple[str, frozenset[str]]:
    texts: list[str] = []
    cited = {url for url in answer.get("citations") or [] if isinstance(url, str)}
    for item in answer.get("output") or []:
        for part in (item.get("content") or []) if item.get("type") == "message" else []:
            if part.get("type") == "output_text":
                texts.append(part.get("text", ""))
                cited |= {note["url"] for note in part.get("annotations") or [] if "url" in note}
    text = "".join(texts)
    try:
        json.loads(text)
    except ValueError:
        return "", frozenset(cited)
    return text, frozenset(cited)
