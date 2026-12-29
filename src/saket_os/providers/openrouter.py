"""OpenRouter: many companies' models behind one prepaid balance. Every request costs money.

It searches X with Grok's own search, and can write with any model that supports a fixed shape.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from saket_os.credentials import Credential
from saket_os.errors import OwnerError, ServiceError
from saket_os.http import Http, bearer
from saket_os.providers.base import (
    CostlyError,
    ProviderError,
    Request,
    Result,
    Usage,
    XSearch,
    checked,
    prompt,
)
from saket_os.providers.responses import text_and_citations, text_format
from saket_os.settings import JobSettings

ADDRESS = "https://openrouter.ai/api/v1/responses"
KEY_ADDRESS = "https://openrouter.ai/api/v1/key"
MOST_TOKENS_WRITTEN = 32_000
MOST_TOKENS_FOUND = 8_000


@dataclass
class OpenRouterProvider:
    settings: JobSettings
    credential: Credential
    _environment: Mapping[str, str]
    http: Http = field(default_factory=lambda: Http("OpenRouter"))
    _key_checked: bool = False

    def run[Output: BaseModel](self, request: Request[Output]) -> Result[Output]:
        if request.video_url or request.web_search:
            raise ProviderError("openrouter is only set up to write and to search X")
        self._check_key()
        search = request.x_search
        body: dict[str, Any] = {
            "model": self.settings.model,
            "input": prompt(request),
            "max_output_tokens": MOST_TOKENS_FOUND if search else MOST_TOKENS_WRITTEN,
            "store": False,
            "text": text_format(request.output),
            "provider": {
                # Another company's version of a model can cost more or keep what it is sent.
                "allow_fallbacks": False,
                "require_parameters": True,
                # A search only sends public headlines. Writing can include the owner's notes.
                "data_collection": "allow" if search else "deny",
            },
        }
        if search:
            body["plugins"] = [_x_plugin(search)]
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
        text, cited = text_and_citations(answer)
        if not text:
            raise CostlyError("openrouter gave no answer", usage)
        return Result(checked("openrouter", request.output, text, usage), usage, cited)

    def _check_key(self) -> None:
        """Refuses a key without a limit of its own, so that a mistake here can't be expensive."""
        if self._key_checked:
            return
        about = self.http.json("GET", KEY_ADDRESS, headers=bearer(self.credential.value))
        if (about.get("data") or {}).get("limit") is None:
            raise OwnerError(
                "This OpenRouter key has no credit limit. Set one on OpenRouter's Keys page"
            )
        self._key_checked = True

    def _usage(self, answer: dict[str, Any]) -> Usage:
        counts = answer.get("usage") or {}
        read, wrote = int(counts.get("input_tokens") or 0), int(counts.get("output_tokens") or 0)
        cost = counts.get("cost")
        if cost is None:
            # Unknown cost: count the whole cap as spent, so that nothing more is asked.
            cap = self.settings.max_usd_per_run or Decimal(0)
            raise CostlyError("openrouter didn't report its cost", Usage(1, read, wrote, cap))
        return Usage(1, read, wrote, Decimal(str(cost)), self.settings.model or "")


def usage_report(key: str, http: Http | None = None) -> str:
    """OpenRouter's own amounts for this key."""
    answer = (http or Http("OpenRouter")).json("GET", KEY_ADDRESS, headers=bearer(key))
    data = answer.get("data") or {}
    if data.get("usage_monthly") is None:
        raise ServiceError("OpenRouter", "gave no amounts")
    said = f"${Decimal(str(data['usage_monthly'])):.2f} this month"
    if data.get("limit_remaining") is not None:
        left, limit = Decimal(str(data["limit_remaining"])), Decimal(str(data.get("limit") or 0))
        said += f", and ${left:.2f} left of this key's limit of ${limit:.2f}"
    return said


def _x_plugin(search: XSearch) -> dict[str, Any]:
    """Grok's own search, over X as well as the web.

    OpenRouter calls the plugin deprecated, but the newer tool quietly changes to another
    search engine, without X, when the key has a credit limit. Ours must have one.
    """
    x: dict[str, Any] = {
        "from_date": search.since.isoformat(),
        "to_date": search.until.isoformat(),
    }
    if search.handles:
        x["allowed_x_handles"] = list(search.handles)
    return {"id": "web", "engine": "native", "x_search": x}
