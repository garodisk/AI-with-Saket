"""Finds the one credential a job needs, and keeps every other one away from its provider."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

from saket_os.errors import OwnerError
from saket_os.settings import Auth, JobSettings, ProviderName

ENV_FILE = Path(".env")


@dataclass(frozen=True)
class CredentialSource:
    setting: str  # the name the owner fills in
    tool_variable: str  # the name the provider's own tool looks for


SOURCES = {
    (ProviderName.CLAUDE, Auth.SUBSCRIPTION): CredentialSource(
        "SAKET_CLAUDE_SUBSCRIPTION_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"
    ),
    (ProviderName.CLAUDE, Auth.PAID_KEY): CredentialSource(
        "SAKET_CLAUDE_API_KEY", "ANTHROPIC_API_KEY"
    ),
    (ProviderName.CODEX, Auth.SUBSCRIPTION): CredentialSource(
        "SAKET_CODEX_LOGIN_DIR", "CODEX_HOME"
    ),
    (ProviderName.CODEX, Auth.PAID_KEY): CredentialSource("SAKET_CODEX_API_KEY", "CODEX_API_KEY"),
    (ProviderName.GEMINI, Auth.FREE_KEY): CredentialSource(
        "SAKET_GEMINI_FREE_KEY", "GEMINI_API_KEY"
    ),
    (ProviderName.GEMINI, Auth.PAID_KEY): CredentialSource(
        "SAKET_GEMINI_PAID_KEY", "GEMINI_API_KEY"
    ),
    (ProviderName.GROK, Auth.PAID_KEY): CredentialSource("SAKET_GROK_API_KEY", "XAI_API_KEY"),
}

# What a command-line tool needs to start. HOME is left out on purpose: see child_environment.
SYSTEM_VARIABLES = ("PATH", "LANG", "LC_ALL", "TMPDIR", "SSL_CERT_FILE")


@dataclass(frozen=True)
class Credential:
    source: CredentialSource
    value: str = field(repr=False)


def local_environment(process: Mapping[str, str], env_file: Path = ENV_FILE) -> dict[str, str]:
    """The process's own settings, then .env for whatever they leave out. GitHub has no .env."""
    from_file = {name: value for name, value in dotenv_values(env_file).items() if value}
    return from_file | {name: value for name, value in process.items() if value}


def source_for(job: JobSettings) -> CredentialSource:
    return SOURCES[job.provider, job.auth]


def find_credential(job: JobSettings, environment: Mapping[str, str]) -> Credential:
    source = source_for(job)
    on_github = environment.get("GITHUB_ACTIONS") == "true"
    if on_github and (job.provider, job.auth) == (ProviderName.CODEX, Auth.SUBSCRIPTION):
        raise OwnerError(
            "codex can't use a ChatGPT login in GitHub Actions. Use a paid_key, or another provider"
        )
    value = environment.get(source.setting, "").strip()
    if not value:
        raise OwnerError(
            f"{source.setting} is missing. {job.provider} needs it to sign in with {job.auth}"
        )
    return Credential(source, value)


def child_environment(
    credential: Credential, environment: Mapping[str, str], home: Path
) -> dict[str, str]:
    """What a provider's command-line tool may see: one credential and an empty home folder.

    The real home folder holds the coding agent's own sign-in, which the product must never use.
    """
    allowed = {name: environment[name] for name in SYSTEM_VARIABLES if name in environment}
    return allowed | {"HOME": str(home), credential.source.tool_variable: credential.value}
