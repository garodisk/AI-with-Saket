"""The one interface every model provider sits behind."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from saket_os.credentials import Credential, find_credential
from saket_os.errors import OwnerError
from saket_os.settings import Job, JobSettings, ProviderName, ProviderSettings, RunMode


@dataclass(frozen=True)
class Request:
    instructions: str
    evidence: str = ""


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)


@dataclass(frozen=True)
class Result:
    text: str
    usage: Usage


class Provider(Protocol):
    def run(self, request: Request) -> Result: ...


class FakeProvider:
    """Answers without a model, a network connection or a credential."""

    def run(self, request: Request) -> Result:
        text = f"Made-up answer to {len(request.instructions)} characters of instructions"
        return Result(text=text, usage=Usage())


ProviderFactory = Callable[[JobSettings, Credential], Provider]

# Phase 2 adds the real providers here.
LIVE_PROVIDERS: dict[ProviderName, ProviderFactory] = {}


def provider_for(
    job: Job,
    settings: ProviderSettings,
    environment: Mapping[str, str],
    mode: RunMode = RunMode.OFFLINE,
    live: Mapping[ProviderName, ProviderFactory] = LIVE_PROVIDERS,
) -> Provider:
    if mode is RunMode.OFFLINE:
        return FakeProvider()
    job_settings = settings.for_job(job)
    if job_settings.provider not in live:
        raise OwnerError(f"{job_settings.provider} isn't built yet, so only offline runs work")
    credential = find_credential(job_settings, environment)
    return live[job_settings.provider](job_settings, credential)
