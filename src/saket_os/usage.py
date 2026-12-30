"""What every service was used for, in each run: requests, tokens, time, errors and money.

`spending.py` decides whether a paid request may happen. This only writes down what did happen.
A figure that a service doesn't give stays unknown. Nothing here is guessed, and nothing here
holds a credential, a prompt or an answer.
"""

import os
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import Field

from saket_os.evidence import Record
from saket_os.store import Store, load, save

FOLDER = "usage"


class Paid(StrEnum):
    PLAN = "plan"  # part of a subscription. Nothing extra is charged
    FREE = "free"
    CHARGED = "charged"


class Line(Record):
    """One service, model and job in one run."""

    service: str
    model: str = ""  # empty if the service didn't say
    sign_in: str
    job: str = ""
    paid: Paid
    requests: int = 0
    errors: int = 0
    retries: int = 0  # sent again by the program, after a refusal or no answer
    seconds: float = 0
    input_tokens: int = 0
    output_tokens: int = 0
    units: dict[str, float] = Field(default_factory=dict)  # posts, video minutes, quota units
    charged_usd: Decimal = Decimal(0)
    from_prices: bool = False  # worked out from a price list, because the service doesn't say
    api_price_usd: Decimal | None = None  # what a plan's own tool says an API would have cost

    @property
    def key(self) -> tuple[str, ...]:
        return self.service, self.model, self.sign_in, self.job, self.paid

    def negative(self) -> "Line":
        price = self.api_price_usd
        return self.model_copy(
            update={
                "requests": -self.requests,
                "errors": -self.errors,
                "retries": -self.retries,
                "seconds": -self.seconds,
                "input_tokens": -self.input_tokens,
                "output_tokens": -self.output_tokens,
                "units": {name: -amount for name, amount in self.units.items()},
                "charged_usd": -self.charged_usd,
                "api_price_usd": None if price is None else -price,
            }
        )

    def plus(self, other: "Line") -> "Line":
        prices = [p for p in (self.api_price_usd, other.api_price_usd) if p is not None]
        units = {
            name: self.units.get(name, 0) + other.units.get(name, 0)
            for name in {**self.units, **other.units}
        }
        return self.model_copy(
            update={
                "requests": self.requests + other.requests,
                "errors": self.errors + other.errors,
                "retries": self.retries + other.retries,
                "seconds": round(self.seconds + other.seconds, 1),
                "input_tokens": self.input_tokens + other.input_tokens,
                "output_tokens": self.output_tokens + other.output_tokens,
                "units": units,
                "charged_usd": self.charged_usd + other.charged_usd,
                "from_prices": self.from_prices or other.from_prices,
                "api_price_usd": sum(prices, Decimal(0)) if prices else None,
            }
        )


def merged(lines: Sequence[Line]) -> list[Line]:
    by_key: dict[tuple[str, ...], Line] = {}
    for line in lines:
        earlier = by_key.get(line.key)
        by_key[line.key] = earlier.plus(line) if earlier else line
    return list(by_key.values())


def used_since(before: Sequence[Line], after: Sequence[Line]) -> list[Line]:
    """What was added to a record that only grows."""
    earlier = {line.key: line for line in before}
    return [
        line.plus(earlier[line.key].negative()) if line.key in earlier else line
        for line in after
        if line != earlier.get(line.key)
    ]


class RunRecord(Record):
    workflow: str  # the command, such as "research run"
    place: str  # "computer" or "github"
    started: datetime
    minutes: float  # of the program. GitHub's own preparation isn't in it
    finished: bool  # false if the run ended with an error
    lines: list[Line]


def place() -> str:
    return "github" if os.environ.get("GITHUB_ACTIONS") == "true" else "computer"


@dataclass
class Meter:
    """Collects one run's use, and saves it once at the end."""

    workflow: str = ""
    store: Store | None = None  # none for made-up runs, which are never saved
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    lines: list[Line] = field(default_factory=list)
    started: datetime | None = None

    def begin(self, workflow: str) -> None:
        self.workflow, self.store, self.lines, self.started = workflow, None, [], self.now()

    @property
    def writer(self) -> str:
        """The name of this kind of run's own file. GitHub never runs one kind twice at once."""
        return f"{place()}-{self.workflow.replace(' ', '-') or 'other'}"

    def add(self, line: Line) -> None:
        self.lines = merged([*self.lines, line])

    @contextmanager
    def timed(self, line: Line, retries: Callable[[], int] = lambda: 0) -> Generator[Line]:
        """Counts one request, also when it fails. The caller fills in what the answer says."""
        start, before = time.monotonic(), retries()
        line.requests += 1
        try:
            yield line
        except BaseException:
            line.errors += 1
            raise
        finally:
            line.seconds = round(time.monotonic() - start, 1)
            line.retries += retries() - before
            self.add(line)

    def finish(self, finished: bool) -> RunRecord | None:
        """Nothing is saved for a run that used no service."""
        if self.store is None or not self.lines or self.started is None:
            return None
        record = RunRecord(
            workflow=self.workflow,
            place=place(),
            started=self.started,
            minutes=round((self.now() - self.started).total_seconds() / 60, 1),
            finished=finished,
            lines=self.lines,
        )
        moment = self.started.astimezone(UTC)
        name = f"{moment:%d-%H%M%S}-{self.workflow.replace(' ', '-')}"
        # A file for each run, so that two runs at the same time can't lose each other's.
        save(self.store, f"{FOLDER}/{moment:%Y-%m}/{name}.json", record)
        return record


METER = Meter()  # the program is one run, so it has one


def runs_of(store: Store, month: str) -> list[RunRecord]:
    """A month's runs, oldest first. Months are in UTC, like the spending limits."""
    folder = f"{FOLDER}/{month}"
    found = [load(store, f"{folder}/{name}", RunRecord) for name in store.names(folder)]
    return [record for record in found if record]
