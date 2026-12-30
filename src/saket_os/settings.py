"""Reads the tracked settings in config/. Each area defines its own model and loads it here."""

import os
import tomllib
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from saket_os.errors import OwnerError

CONFIG = Path("config")
PROVIDERS_FILE = CONFIG / "providers.toml"


class RunMode(StrEnum):
    OFFLINE = "offline"
    DRY_RUN = "dry-run"
    PRODUCTION = "production"


class SettingsModel(BaseModel):
    """A settings file. An unknown name is an error, so a typo can't be ignored."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Job(StrEnum):
    WRITE = "write"
    SEARCH_WEB = "search_web"
    WATCH_VIDEO = "watch_video"
    SEARCH_X = "search_x"
    DESIGN = "design"
    EDIT = "edit"


class ProviderName(StrEnum):
    CLAUDE = "claude"
    CODEX = "codex"
    GEMINI = "gemini"
    GROK = "grok"
    OPENROUTER = "openrouter"


class Auth(StrEnum):
    SUBSCRIPTION = "subscription"
    FREE_KEY = "free_key"
    PAID_KEY = "paid_key"


SUPPORTED_AUTH = {
    ProviderName.CLAUDE: {Auth.SUBSCRIPTION, Auth.PAID_KEY},
    ProviderName.CODEX: {Auth.SUBSCRIPTION, Auth.PAID_KEY},
    ProviderName.GEMINI: {Auth.FREE_KEY, Auth.PAID_KEY},
    ProviderName.GROK: {Auth.PAID_KEY},
    ProviderName.OPENROUTER: {Auth.PAID_KEY},
}

SUPPORTED_JOBS = {
    ProviderName.CLAUDE: {Job.WRITE, Job.SEARCH_WEB, Job.DESIGN, Job.EDIT},
    ProviderName.CODEX: {Job.WRITE, Job.SEARCH_WEB, Job.DESIGN, Job.EDIT},
    ProviderName.GEMINI: {Job.WRITE, Job.WATCH_VIDEO, Job.DESIGN, Job.EDIT},
    ProviderName.GROK: {Job.SEARCH_X},
    ProviderName.OPENROUTER: {Job.WRITE, Job.SEARCH_X, Job.DESIGN, Job.EDIT},
}

# These report tokens but not a price, so a cap needs the price from the settings.
NEEDS_PRICES = {ProviderName.CODEX, ProviderName.GEMINI}


class JobSettings(SettingsModel):
    provider: ProviderName
    auth: Auth
    model: str | None = None
    max_usd_per_run: Decimal | None = Field(default=None, gt=0)
    input_usd_per_million: Decimal | None = Field(default=None, gt=0)
    output_usd_per_million: Decimal | None = Field(default=None, gt=0)
    timeout_minutes: int = Field(default=15, gt=0)

    @model_validator(mode="after")
    def sign_in_is_supported_and_spending_is_capped(self) -> Self:
        if self.auth not in SUPPORTED_AUTH[self.provider]:
            raise ValueError(f"{self.provider} can't sign in with {self.auth}")
        prices = (self.input_usd_per_million, self.output_usd_per_million)
        if self.auth is not Auth.PAID_KEY:
            if self.max_usd_per_run is not None or any(prices):
                raise ValueError("max_usd_per_run and prices are only for a paid_key")
            return self
        if self.max_usd_per_run is None:
            raise ValueError("a paid_key needs max_usd_per_run")
        if self.provider is ProviderName.OPENROUTER and not self.model:
            raise ValueError("openrouter needs a model, such as x-ai/grok-4.3")
        if self.provider in NEEDS_PRICES and not all(prices):
            raise ValueError(
                f"a paid_key for {self.provider} needs input_usd_per_million "
                "and output_usd_per_million, so that the cap can be kept"
            )
        return self


class ProviderSettings(SettingsModel):
    jobs: dict[Job, JobSettings]
    cloud: dict[Job, JobSettings] = Field(default_factory=dict)  # instead of those, on GitHub

    @model_validator(mode="after")
    def every_provider_can_do_its_job(self) -> Self:
        for job, chosen in [*self.jobs.items(), *self.cloud.items()]:
            if job not in SUPPORTED_JOBS[chosen.provider]:
                raise ValueError(f"{chosen.provider} can't do {job}")
        return self

    def on_github(self) -> Self:
        return self.model_copy(update={"jobs": self.jobs | self.cloud})

    def for_job(self, job: Job) -> JobSettings:
        if job not in self.jobs:
            raise OwnerError(f"{PROVIDERS_FILE} has no [jobs.{job}] section")
        return self.jobs[job]


def load_settings[Model: SettingsModel](path: Path, model: type[Model]) -> Model:
    try:
        return model.model_validate(tomllib.loads(path.read_text()))
    except FileNotFoundError:
        raise OwnerError(f"{path} is missing. Run saket from the project folder") from None
    except tomllib.TOMLDecodeError:
        raise OwnerError(f"{path} isn't valid TOML") from None
    except ValidationError as error:
        # Only where and why: the rejected value could be a key pasted into the wrong file.
        problems = [
            f"{'.'.join(str(part) for part in problem['loc'])} ({problem['msg']})"
            for problem in error.errors(include_input=False, include_url=False)
        ]
        raise OwnerError(f"{path} has a problem at: {', '.join(problems)}") from None


def load_provider_settings(path: Path = PROVIDERS_FILE) -> ProviderSettings:
    settings = load_settings(path, ProviderSettings)
    return settings.on_github() if os.environ.get("GITHUB_ACTIONS") == "true" else settings
