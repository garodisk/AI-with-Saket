"""Gemini, over its REST API. It reads public YouTube videos.

On the free tier Google may use what is sent, so only public material goes there.
"""

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from saket_os.credentials import Credential
from saket_os.http import Http
from saket_os.providers.base import (
    CostlyError,
    ProviderError,
    Request,
    Result,
    Usage,
    checked,
    priced,
    prompt,
    strict_schema,
)
from saket_os.settings import Auth, JobSettings

ADDRESS = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.6-flash"


class GeminiProvider:
    def __init__(
        self,
        settings: JobSettings,
        credential: Credential,
        _environment: Mapping[str, str],
        http: Http | None = None,
    ) -> None:
        self.settings = settings
        self.credential = credential
        # A busy free tier can take minutes to say so, so it isn't asked four times.
        self.http = http or Http("Gemini", attempts=2)

    def run[Output: BaseModel](self, request: Request[Output]) -> Result[Output]:
        if request.web_search or request.x_search:
            raise ProviderError("gemini is only set up to read text and videos")
        parts: list[dict[str, Any]] = [{"text": prompt(request)}]
        if request.video_url:
            video: dict[str, Any] = {"fileData": {"fileUri": request.video_url}}
            if request.video_minutes:
                video["videoMetadata"] = {"endOffset": f"{request.video_minutes * 60}s"}
            parts.insert(0, video)
        body = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": strict_schema(request.output),
                "mediaResolution": "MEDIA_RESOLUTION_LOW",
            },
        }
        answer = self.http.json(
            "POST",
            ADDRESS.format(model=self.settings.model or DEFAULT_MODEL),
            repeatable=self.settings.auth is not Auth.PAID_KEY,
            headers={"x-goog-api-key": self.credential.value},
            json=body,
            timeout=self.settings.timeout_minutes * 60,
        )
        usage = self._usage(answer)
        text = _text(answer)
        if not text:
            raise CostlyError("gemini gave no answer", usage)
        return Result(checked("gemini", request.output, text, usage), usage)

    def _usage(self, answer: dict[str, Any]) -> Usage:
        counts = answer.get("usageMetadata") or {}
        read = int(counts.get("promptTokenCount") or 0)
        wrote = int(counts.get("candidatesTokenCount") or 0)
        wrote += int(counts.get("thoughtsTokenCount") or 0)
        model = str(answer.get("modelVersion") or self.settings.model or DEFAULT_MODEL)
        return Usage(1, read, wrote, priced(self.settings, read, wrote), model)


def _text(answer: dict[str, Any]) -> str:
    candidates = answer.get("candidates") or [{}]
    parts = (candidates[0].get("content") or {}).get("parts") or []
    return "".join(part.get("text", "") for part in parts if not part.get("thought"))
