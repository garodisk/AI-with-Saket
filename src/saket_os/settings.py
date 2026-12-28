"""Reads config/providers.toml: which provider does each job, and how it signs in."""

import tomllib
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from saket_os.errors import OwnerError

PROVIDERS_FILE = Path("config/providers.toml")


class RunMode(StrEnum):
    OFFLINE = "offline"
    DRY_RUN = "dry-run"
    PRODUCTION = "production"


class Job(StrEnum):
    WRITE = "write"
    WATCH_VIDEO = "watch_video"
    SEARCH_X = "search_x"


class ProviderName(StrEnum):
    CLAUDE = "claude"
    CODEX = "codex"
    GEMINI = "gemini"
    GROK = "grok"


class Auth(StrEnum):
    SUBSCRIPTION = "subscription"
    FREE_KEY = "free_key"
    PAID_KEY = "paid_key"


SUPPORTED_AUTH = {
    ProviderName.CLAUDE: {Auth.SUBSCRIPTION, Auth.PAID_KEY},
    ProviderName.CODEX: {Auth.SUBSCRIPTION, Auth.PAID_KEY},
    ProviderName.GEMINI: {Auth.FREE_KEY, Auth.PAID_KEY},
    ProviderName.GROK: {Auth.PAID_KEY},
}


class JobSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: ProviderName
    auth: Auth
    model: str | None = None
    max_usd_per_run: Decimal | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def sign_in_is_supported_and_spending_is_capped(self) -> Self:
        if self.auth not in SUPPORTED_AUTH[self.provider]:
            raise ValueError(f"{self.provider} can't sign in with {self.auth}")
        if self.auth is Auth.PAID_KEY and self.max_usd_per_run is None:
            raise ValueError("a paid_key needs max_usd_per_run")
        if self.auth is not Auth.PAID_KEY and self.max_usd_per_run is not None:
            raise ValueError("max_usd_per_run is only for a paid_key")
        return self


class ProviderSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    jobs: dict[Job, JobSettings]

    def for_job(self, job: Job) -> JobSettings:
        if job not in self.jobs:
            raise OwnerError(f"{PROVIDERS_FILE} has no [jobs.{job}] section")
        return self.jobs[job]


def load_provider_settings(path: Path = PROVIDERS_FILE) -> ProviderSettings:
    try:
        return ProviderSettings.model_validate(tomllib.loads(path.read_text()))
    except FileNotFoundError:
        raise OwnerError(
            f"{PROVIDERS_FILE} is missing. Run saket from the project folder"
        ) from None
    except tomllib.TOMLDecodeError:
        raise OwnerError(f"{PROVIDERS_FILE} isn't valid TOML") from None
    except ValidationError as error:
        # Only where and why: the rejected value could be a key pasted into the wrong file.
        problems = [
            f"{'.'.join(str(part) for part in problem['loc'])} ({problem['msg']})"
            for problem in error.errors(include_input=False, include_url=False)
        ]
        raise OwnerError(f"{PROVIDERS_FILE} has a problem at: {', '.join(problems)}") from None
