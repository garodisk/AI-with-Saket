"""Asks a model for something, checks the answer in code and gives it one chance to fix it."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from string import Template

from pydantic import BaseModel

from saket_os.errors import OwnerError
from saket_os.providers import Provider, ProviderError, Request
from saket_os.providers.base import CostlyError
from saket_os.settings import CONFIG

PROMPTS = CONFIG / "prompts"
VOICE_FILE = CONFIG / "voice.md"


@dataclass(frozen=True)
class Answer[Output: BaseModel]:
    data: Output
    problems: list[str]  # what is still wrong after the second try
    cited_urls: frozenset[str] = frozenset()


def ask[Output: BaseModel](
    provider: Provider,
    request: Request[Output],
    problems_in: Callable[[Output], list[str]] = lambda _answer: [],
) -> Answer[Output]:
    try:
        first = provider.run(request)
    except CostlyError as error:
        again = replace(request, instructions=f"{request.instructions}\n\n{WRONG_SHAPE}")
        try:
            first = provider.run(again)
        except ProviderError:
            raise error from None
    problems = problems_in(first.data)
    if not problems:
        return Answer(first.data, [], first.cited_urls)
    listed = "\n".join(f"- {problem}" for problem in problems)
    second = provider.run(
        replace(request, instructions=f"{request.instructions}\n\n{TRY_AGAIN}\n{listed}")
    )
    return Answer(second.data, problems_in(second.data), second.cited_urls)


WRONG_SHAPE = "Your last answer didn't fit the required shape. Answer again, in exactly that shape."
TRY_AGAIN = "An earlier answer to this request was rejected for the reasons below. Avoid them."


def instructions(name: str, **values: object) -> str:
    """A prompt from config/prompts, which the owner can edit."""
    path = PROMPTS / f"{name}.md"
    try:
        return Template(path.read_text()).substitute({k: str(v) for k, v in values.items()})
    except FileNotFoundError:
        raise OwnerError(f"{path} is missing") from None
    except (KeyError, ValueError):
        raise OwnerError(f"{path} has a $name that the program doesn't fill in") from None


def voice(path: Path = VOICE_FILE) -> str:
    return path.read_text() if path.exists() else ""
