from pathlib import Path

import pytest

from saket_os.credentials import Credential
from saket_os.errors import OwnerError
from saket_os.providers import FakeProvider, Provider, Request, Result, Usage, provider_for
from saket_os.settings import (
    Job,
    JobSettings,
    ProviderName,
    RunMode,
    load_provider_settings,
)

CLAUDE = '[jobs.write]\nprovider = "claude"\nauth = "subscription"\n'
CODEX = '[jobs.write]\nprovider = "codex"\nauth = "paid_key"\nmax_usd_per_run = 1\n'
ENVIRONMENT = {"SAKET_CLAUDE_SUBSCRIPTION_TOKEN": "plan", "SAKET_CODEX_API_KEY": "key"}


class NamedProvider:
    def __init__(self, job: JobSettings, credential: Credential) -> None:
        self.answer = f"{job.provider} with {credential.value}"

    def run(self, request: Request) -> Result:
        return Result(f"{self.answer}: {request.instructions}", Usage())


LIVE = {ProviderName.CLAUDE: NamedProvider, ProviderName.CODEX: NamedProvider}


def write_a_summary(provider: Provider) -> str:
    """Stands in for application code, which must not know which provider it has."""
    return provider.run(Request("Summarize")).text


@pytest.mark.parametrize(
    ("settings", "answer"),
    [(CLAUDE, "claude with plan: Summarize"), (CODEX, "codex with key: Summarize")],
)
def test_switching_provider_changes_only_the_settings(
    tmp_path: Path, settings: str, answer: str
) -> None:
    path = tmp_path / "providers.toml"
    path.write_text(settings)
    provider = provider_for(
        Job.WRITE, load_provider_settings(path), ENVIRONMENT, RunMode.DRY_RUN, LIVE
    )
    assert write_a_summary(provider) == answer


@pytest.mark.parametrize("job", Job)
def test_offline_is_the_default_and_always_uses_the_fake_provider(job: Job) -> None:
    provider = provider_for(job, load_provider_settings(), ENVIRONMENT, live=LIVE)
    assert isinstance(provider, FakeProvider)
    result = provider.run(Request("Summarize"))
    assert result.text
    assert result.usage.cost_usd == 0


@pytest.mark.parametrize("mode", [RunMode.DRY_RUN, RunMode.PRODUCTION])
def test_a_provider_that_is_not_built_is_an_error(mode: RunMode) -> None:
    with pytest.raises(OwnerError, match="isn't built yet"):
        provider_for(Job.WRITE, load_provider_settings(), ENVIRONMENT, mode, live={})
