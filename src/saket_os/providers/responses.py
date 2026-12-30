"""What Grok and OpenRouter have in common: both speak the Responses API."""

import json
from typing import Any

from pydantic import BaseModel

from saket_os.providers.base import strict_schema


def text_format(output: type[BaseModel]) -> dict[str, Any]:
    return {
        "format": {
            "type": "json_schema",
            "name": "answer",
            "strict": True,
            "schema": strict_schema(output),
        }
    }


def text_and_citations(answer: dict[str, Any]) -> tuple[str, frozenset[str]]:
    """The answer, if it is JSON, and the addresses the search tool gave as its sources."""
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
