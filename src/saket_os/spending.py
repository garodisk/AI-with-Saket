"""What paid services may cost in one month, and what they have cost so far.

This is the first lock. The second is the limit set at the service itself, which this can't see.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from pydantic import Field

from saket_os.errors import OwnerError
from saket_os.evidence import Record
from saket_os.safe_log import Event, PublicId, log, log_error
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

    Drive can't lock a file. So each kind of run writes a file of its own, and all are added up.
    """

    service: str
    settings: SpendingSettings
    store: Store
    now: Callable[[], datetime]
    writer: str = "other"  # such as computer-research-run

    @property
    def limit(self) -> Decimal:
        limit = self.settings.monthly_usd.get(self.service)
        if limit is None:
            raise OwnerError(f"{SPENDING_FILE} has no monthly limit for {self.service}")
        return limit

    @property
    def spent(self) -> Decimal:
        return self._used(self._now)

    @property
    def is_nearly_used(self) -> bool:
        return self.spent >= self.limit * self.settings.warn_from

    def set_aside(self, wanted: Decimal) -> SetAside:
        """As much of an amount as this month still allows. Never nothing: that is an error."""
        month = self._now
        allowed = min(wanted, self.limit - self._used(month))
        if allowed <= 0:
            raise OwnerError(f"This month's limit for {self.service} is used up")
        self._add(month, allowed)
        return SetAside(allowed, month)

    def correct(self, set_aside: SetAside, cost: Decimal) -> None:
        """In the month it was set aside, even if a new one has begun since."""
        self._add(set_aside.month, cost - set_aside.usd)

    @property
    def _now(self) -> str:
        return f"{self.now().astimezone(UTC):%Y-%m}"

    def _month(self, path: str) -> Month:
        return load(self.store, path, Month) or Month()

    def _used(self, month: str) -> Decimal:
        folder = f"spending/{month}"
        # The file next to the folder is from before each kind of run had its own.
        paths = [f"{folder}.json", *(f"{folder}/{name}" for name in self.store.names(folder))]
        return sum((self._month(p).usd.get(self.service, Decimal(0)) for p in paths), Decimal(0))

    def _add(self, month_name: str, amount: Decimal) -> None:
        path = f"spending/{month_name}/{self.writer}.json"
        month = self._month(path)
        month.usd[self.service] = month.usd.get(self.service, Decimal(0)) + amount
        save(self.store, path, month)


def show_used(accounts: list[Account]) -> None:
    """After a run. What it made is safe by now, so a record that can't be read is only named."""
    try:
        show_accounts([account for account in accounts if account.spent])
    except OwnerError as error:
        log_error(error)


def show_accounts(accounts: list[Account]) -> None:
    for account in accounts:
        log(
            Event.SPENDING,
            service=PublicId(account.service),
            month_usd=round(account.spent, 2),
            limit_usd=account.limit,
            nearly_used=account.is_nearly_used,
        )
