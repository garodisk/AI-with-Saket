"""What paid services may cost in one month, and what they have cost so far.

This is the first lock. The second is the limit set at the service itself, which this can't see.
"""

import argparse
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from pydantic import Field

from saket_os.errors import OwnerError
from saket_os.evidence import Record
from saket_os.safe_log import Event, PublicId, log
from saket_os.settings import CONFIG, SettingsModel, load_settings
from saket_os.store import Store, load, save

SPENDING_FILE = CONFIG / "spending.toml"


class XPrices(SettingsModel):
    usd_per_post: Annotated[Decimal, Field(ge=0)]
    usd_per_author: Annotated[Decimal, Field(ge=0)]


class SpendingSettings(SettingsModel):
    warn_from: Annotated[Decimal, Field(gt=0, le=1)]
    monthly_usd: dict[str, Annotated[Decimal, Field(ge=0)]]
    x_prices: XPrices


class Month(Record):
    usd: dict[str, Decimal] = Field(default_factory=dict)


def load_spending_settings(path: Path = SPENDING_FILE) -> SpendingSettings:
    return load_settings(path, SpendingSettings)


@dataclass(frozen=True)
class SetAside:
    """Money counted before a request, and the month it was counted in."""

    usd: Decimal
    month: str


@dataclass(frozen=True)
class Account:
    """One service's money this month.

    An amount is set aside before a request and corrected after it. If the program stops in
    between, or the answer is lost, it stays counted.
    """

    service: str
    settings: SpendingSettings
    store: Store
    now: Callable[[], datetime]

    @property
    def limit(self) -> Decimal:
        limit = self.settings.monthly_usd.get(self.service)
        if limit is None:
            raise OwnerError(f"{SPENDING_FILE} has no monthly limit for {self.service}")
        return limit

    @property
    def spent(self) -> Decimal:
        return self._used(self._path)

    @property
    def is_nearly_used(self) -> bool:
        return self.spent >= self.limit * self.settings.warn_from

    def set_aside(self, wanted: Decimal) -> SetAside:
        """As much of an amount as this month still allows. Never nothing: that is an error."""
        month = self._path
        allowed = min(wanted, self.limit - self._used(month))
        if allowed <= 0:
            raise OwnerError(f"This month's limit for {self.service} is used up")
        self._add(month, allowed)
        return SetAside(allowed, month)

    def correct(self, set_aside: SetAside, cost: Decimal) -> None:
        """In the month it was set aside, even if a new one has begun since."""
        self._add(set_aside.month, cost - set_aside.usd)

    @property
    def _path(self) -> str:
        return f"spending/{self.now().astimezone(UTC):%Y-%m}.json"

    def _month(self, path: str) -> Month:
        return load(self.store, path, Month) or Month()

    def _used(self, path: str) -> Decimal:
        return self._month(path).usd.get(self.service, Decimal(0))

    def _add(self, path: str, amount: Decimal) -> None:
        month = self._month(path)
        month.usd[self.service] = month.usd.get(self.service, Decimal(0)) + amount
        save(self.store, path, month)


def show_accounts(accounts: list[Account]) -> None:
    for account in accounts:
        log(
            Event.SPENDING,
            service=PublicId(account.service),
            month_usd=round(account.spent, 2),
            limit_usd=account.limit,
            nearly_used=account.is_nearly_used,
        )


def add_command(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
    add_mode: Callable[[argparse.ArgumentParser], None],
    accounts: Callable[[argparse.Namespace], list[Account]],
) -> None:
    def show(options: argparse.Namespace) -> int:
        show_accounts(accounts(options))
        return 0

    spending = commands.add_parser("spending", help="show what paid services cost this month")
    add_mode(spending)
    spending.set_defaults(run=show)
