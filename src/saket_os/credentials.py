"""Finds the one credential a job needs, and keeps every other one away from its provider."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from dotenv import dotenv_values

from saket_os.errors import MissingError, OwnerError
from saket_os.settings import Auth, JobSettings, ProviderName

ENV_FILE = Path(".env")


class Setting(StrEnum):
    """The names the owner fills in, in .env or on GitHub."""

    CLAUDE_SUBSCRIPTION = "SAKET_CLAUDE_SUBSCRIPTION_TOKEN"
    CLAUDE_API_KEY = "SAKET_CLAUDE_API_KEY"
    CODEX_LOGIN_DIR = "SAKET_CODEX_LOGIN_DIR"
    CODEX_API_KEY = "SAKET_CODEX_API_KEY"
    GEMINI_FREE_KEY = "SAKET_GEMINI_FREE_KEY"
    GEMINI_PAID_KEY = "SAKET_GEMINI_PAID_KEY"
    GROK_API_KEY = "SAKET_GROK_API_KEY"
    OPENROUTER_API_KEY = "SAKET_OPENROUTER_API_KEY"
    X_BEARER_TOKEN = "SAKET_X_BEARER_TOKEN"  # noqa: S105 - a name, not a value
    YOUTUBE_API_KEY = "SAKET_YOUTUBE_API_KEY"
    GOOGLE_CLIENT_ID = "SAKET_GOOGLE_CLIENT_ID"
    GOOGLE_CLIENT_SECRET = "SAKET_GOOGLE_CLIENT_SECRET"  # noqa: S105 - a name, not a value
    GOOGLE_REFRESH_TOKEN = "SAKET_GOOGLE_REFRESH_TOKEN"  # noqa: S105 - a name, not a value
    GOOGLE_PHOTOS_TOKEN = "SAKET_GOOGLE_PHOTOS_TOKEN"  # noqa: S105 - a name, not a value
    YOUTUBE_UPLOAD_TOKEN = "SAKET_YOUTUBE_UPLOAD_TOKEN"  # noqa: S105 - a name, not a value
    ALERT_EMAIL = "SAKET_ALERT_EMAIL"
    DRIVE_INBOX_FOLDER = "SAKET_DRIVE_INBOX_FOLDER"
    RESEARCH_FOLDER = "SAKET_RESEARCH_FOLDER"
    RESEARCH_READER = "SAKET_RESEARCH_READER"
    BUFFER_API_KEY = "SAKET_BUFFER_API_KEY"
    HEYGEN_API_KEY = "SAKET_HEYGEN_API_KEY"


@dataclass(frozen=True)
class CredentialSource:
    setting: Setting
    tool_variable: str  # the name the provider's own tool looks for


SOURCES = {
    (ProviderName.CLAUDE, Auth.SUBSCRIPTION): CredentialSource(
        Setting.CLAUDE_SUBSCRIPTION, "CLAUDE_CODE_OAUTH_TOKEN"
    ),
    (ProviderName.CLAUDE, Auth.PAID_KEY): CredentialSource(
        Setting.CLAUDE_API_KEY, "ANTHROPIC_API_KEY"
    ),
    (ProviderName.CODEX, Auth.SUBSCRIPTION): CredentialSource(
        Setting.CODEX_LOGIN_DIR, "CODEX_HOME"
    ),
    (ProviderName.CODEX, Auth.PAID_KEY): CredentialSource(Setting.CODEX_API_KEY, "CODEX_API_KEY"),
    (ProviderName.GEMINI, Auth.FREE_KEY): CredentialSource(
        Setting.GEMINI_FREE_KEY, "GEMINI_API_KEY"
    ),
    (ProviderName.GEMINI, Auth.PAID_KEY): CredentialSource(
        Setting.GEMINI_PAID_KEY, "GEMINI_API_KEY"
    ),
    (ProviderName.GROK, Auth.PAID_KEY): CredentialSource(Setting.GROK_API_KEY, "XAI_API_KEY"),
    (ProviderName.OPENROUTER, Auth.PAID_KEY): CredentialSource(
        Setting.OPENROUTER_API_KEY, "OPENROUTER_API_KEY"
    ),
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


def need(setting: Setting, environment: Mapping[str, str], reason: str) -> str:
    value = environment.get(setting, "").strip()
    if not value:
        raise MissingError(f"{setting} is missing. {reason}. docs/SETUP.md says how to get it")
    return value


def x_token(environment: Mapping[str, str]) -> str:
    """Two companies have an X in their name, and an app at X has five other keys."""
    token = need(Setting.X_BEARER_TOKEN, environment, "Searching X needs it")
    if token.startswith("xai-"):
        raise OwnerError(
            f"{Setting.X_BEARER_TOKEN} holds a Grok key, which is from console.x.ai. "
            "X needs the Bearer Token of your app at console.x.com"
        )
    if not token.startswith("AAAA"):
        raise OwnerError(
            f"{Setting.X_BEARER_TOKEN} doesn't hold a Bearer Token, which starts with AAAA. "
            "Copy the Bearer Token of your app at console.x.com, without the word Bearer"
        )
    return token


def source_for(job: JobSettings) -> CredentialSource:
    return SOURCES[job.provider, job.auth]


def find_credential(job: JobSettings, environment: Mapping[str, str]) -> Credential:
    source = source_for(job)
    on_github = environment.get("GITHUB_ACTIONS") == "true"
    if on_github and (job.provider, job.auth) == (ProviderName.CODEX, Auth.SUBSCRIPTION):
        raise OwnerError(
            "codex can't use a ChatGPT login in GitHub Actions. Use a paid_key, or another provider"
        )
    value = need(source.setting, environment, f"{job.provider} needs it to sign in with {job.auth}")
    if source.setting is Setting.CODEX_LOGIN_DIR:
        value = str(_product_codex_folder(value))
    return Credential(source, value)


def _product_codex_folder(folder: str) -> Path:
    path = Path(folder).expanduser().resolve()
    if path == (Path.home() / ".codex").resolve():
        raise OwnerError(
            f"{Setting.CODEX_LOGIN_DIR} is Codex's own folder. The product needs its own sign-in"
        )
    return path


def child_environment(
    credential: Credential, environment: Mapping[str, str], home: Path
) -> dict[str, str]:
    """What a provider's command-line tool may see: one credential and an empty home folder.

    The real home folder holds the coding agent's own sign-in, which the product must never use.
    """
    allowed = {name: environment[name] for name in SYSTEM_VARIABLES if name in environment}
    return allowed | {"HOME": str(home), credential.source.tool_variable: credential.value}
