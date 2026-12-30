"""The one interface every model provider sits behind, and the only place that chooses one."""

from collections.abc import Callable, Mapping

from saket_os.credentials import Credential, find_credential
from saket_os.providers.base import (
    Budget,
    Metered,
    Provider,
    ProviderError,
    Request,
    Result,
    Usage,
    XSearch,
)
from saket_os.providers.claude import ClaudeProvider
from saket_os.providers.codex import CodexProvider
from saket_os.providers.gemini import GeminiProvider
from saket_os.providers.grok import GrokProvider
from saket_os.providers.openrouter import OpenRouterProvider
from saket_os.settings import Auth, Job, JobSettings, ProviderName, ProviderSettings
from saket_os.spending import Account
from saket_os.usage import Line, Meter, Paid

__all__ = [
    "Budget",
    "Metered",
    "Provider",
    "ProviderError",
    "Request",
    "Result",
    "Usage",
    "XSearch",
    "live_provider",
]

ProviderFactory = Callable[[JobSettings, Credential, Mapping[str, str]], Provider]

LIVE_PROVIDERS: Mapping[ProviderName, ProviderFactory] = {
    ProviderName.CLAUDE: ClaudeProvider,
    ProviderName.CODEX: CodexProvider,
    ProviderName.GEMINI: GeminiProvider,
    ProviderName.GROK: GrokProvider,
    ProviderName.OPENROUTER: OpenRouterProvider,
}


PAID_BY = {
    Auth.SUBSCRIPTION: Paid.PLAN,
    Auth.FREE_KEY: Paid.FREE,
    Auth.PAID_KEY: Paid.CHARGED,
}


def live_provider(
    job: Job,
    settings: ProviderSettings,
    environment: Mapping[str, str],
    account: Callable[[str], Account],
    live: Mapping[ProviderName, ProviderFactory] = LIVE_PROVIDERS,
    meter: Meter | None = None,
) -> Provider:
    """The provider the settings name, with its one credential and its spending limits."""
    chosen = settings.for_job(job)
    credential = find_credential(chosen, environment)
    provider = live[chosen.provider](chosen, credential, environment)
    paid = account(chosen.provider.value) if chosen.auth is Auth.PAID_KEY else None
    line = Line(
        service=chosen.provider.value,
        model=chosen.model or "",
        sign_in=chosen.auth.value,
        job=job.value,
        paid=PAID_BY[chosen.auth],
        from_prices=chosen.auth is Auth.PAID_KEY and chosen.input_usd_per_million is not None,
    )
    return Metered(provider, Budget(chosen.max_usd_per_run), paid, line=line, meter=meter)
