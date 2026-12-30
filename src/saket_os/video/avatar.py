"""Orders an avatar video from an approved script, once. It uses a plan's credits or money."""

import hashlib
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from saket_os.errors import NotSentError, OwnerError, ServiceError, UncertainError
from saket_os.evidence import Record
from saket_os.http import Http
from saket_os.spending import Account, SetAside
from saket_os.store import LocalStore, load, save
from saket_os.usage import Line, Meter, Paid
from saket_os.video.settings import AvatarSettings, Through

API = "https://api.heygen.com"
MOST_CHARACTERS = 5000
# HeyGen remembers a request's key for 24 hours. Within that time, repeating it is safe.
FOLDER = "avatars"  # orders and films, for every kind of run together
KEY_REMEMBERED = timedelta(hours=23)
SECONDS_BETWEEN_LOOKS = 15
MOST_LOOKS = 120


class Progress(StrEnum):
    WAITING = "waiting"
    READY = "ready"
    FAILED = "failed"


@dataclass(frozen=True)
class Look:
    progress: Progress
    url: str = ""


class Avatars(Protocol):
    @property
    def repeat_within(self) -> timedelta | None:
        """How long an order can be sent again without making a second video. None: never."""
        ...

    def credits_left(self) -> int | None: ...
    def find(self, key: str) -> str | None:
        """A video that an earlier order with this key made, if the service can tell."""
        ...

    def balance(self) -> str: ...
    def order(self, script: str, settings: AvatarSettings, key: str) -> str: ...
    def look(self, video: str) -> Look: ...
    def fetch(self, url: str, to: Path) -> None: ...
    def choices(self) -> list[str]: ...


@dataclass(frozen=True)
class HeyGen:
    key: str = field(repr=False)
    http: Http = field(default_factory=lambda: Http("HeyGen"))
    repeat_within: timedelta | None = KEY_REMEMBERED

    def credits_left(self) -> int | None:
        return None  # it is paid with money

    def find(self, key: str) -> str | None:
        return None  # sending the order again with its key is safe, and says the same

    @property
    def _headers(self) -> Mapping[str, str]:
        return {"X-Api-Key": self.key}

    def _data(self, method: str, path: str, **options: Any) -> dict[str, Any]:
        headers = {**self._headers, **options.pop("headers", {})}
        data = self.http.json(method, f"{API}{path}", headers=headers, **options).get("data")
        if not isinstance(data, dict):
            raise ServiceError("HeyGen", "sent an answer of the wrong shape")
        return data

    def balance(self) -> str:
        wallet = self._data("GET", "/v3/users/me").get("wallet") or {}
        return f"{wallet.get('remaining_balance', 'unknown')} {wallet.get('currency', '')}".strip()

    def order(self, script: str, settings: AvatarSettings, key: str) -> str:
        body = {
            "type": "avatar",
            "avatar_id": settings.avatar_id,
            "voice_id": settings.voice_id,
            "script": script,
            "aspect_ratio": "9:16",
            "resolution": "1080p",
        }
        data = self._data(
            "POST", "/v3/videos", json=body, headers={"Idempotency-Key": key}, repeatable=False
        )
        video = data.get("video_id")
        if not isinstance(video, str) or not video:
            raise ServiceError("HeyGen", "took the order but gave no video ID")
        return video

    def look(self, video: str) -> Look:
        data = self._data("GET", f"/v3/videos/{video}")
        match data.get("status"):
            case "completed" if data.get("video_url"):
                return Look(Progress.READY, str(data["video_url"]))
            case "failed":
                return Look(Progress.FAILED)
        return Look(Progress.WAITING)

    def fetch(self, url: str, to: Path) -> None:
        # A signed address on another host, so the key isn't sent with it.
        self.http.download(url, to)

    def choices(self) -> list[str]:
        found = []
        for kind, path in (("avatar", "/v3/avatars/looks"), ("voice", "/v3/models/audio/voices")):
            answer = self.http.json("GET", f"{API}{path}", headers=self._headers)
            items = answer.get("data")
            for item in items if isinstance(items, list) else []:
                name = item.get("id") or item.get(f"{kind}_id")
                found.append(f"{kind} {name}: {item.get('name', '')} {item.get('language', '')}")
        return [line.strip() for line in found]


class Choice(Record):
    """The owner's avatar and voice. Kept with the orders, because the settings are public."""

    avatar_id: str
    voice_id: str


CHOICE = f"{FOLDER}/choice.json"


def with_choice(store: LocalStore, settings: AvatarSettings) -> AvatarSettings:
    choice = load(store, CHOICE, Choice)
    return settings.model_copy(update=choice.model_dump()) if choice else settings


class OrderState(StrEnum):
    SENDING = "sending"  # it may or may not have reached HeyGen
    ORDERED = "ordered"
    REFUSED = "refused"  # nothing was made
    READY = "ready"


class Order(Record):
    state: OrderState
    key: str
    at: datetime
    estimate: float
    unit: str  # usd or credits
    attempt: int
    video: str = ""
    credits_before: int | None = None  # in the plan, to see afterwards what was used


def estimate(script: str, settings: AvatarSettings) -> tuple[float, float]:
    """Seconds, and dollars or credits. The real price is what HeyGen charges."""
    seconds = len(script.split()) / settings.words_per_minute * 60
    return seconds, round(seconds / 60 * settings.per_minute, 2)


@dataclass
class Orders:
    store: LocalStore
    avatars: Avatars
    settings: AvatarSettings
    now: Callable[[], datetime]
    sleep: Callable[[float], None] = time.sleep
    meter: Meter | None = None
    account: Account | None = None  # this month's money, for the API

    def name_of(self, script: str) -> str:
        chosen = f"{self.settings.avatar_id}\n{self.settings.voice_id}\n{script}"
        return hashlib.sha256(chosen.encode()).hexdigest()[:12]

    def _path(self, name: str) -> str:
        return f"{FOLDER}/{name}.json"

    def file(self, name: str) -> Path:
        return self.store.root / FOLDER / f"{name}.mp4"

    def find(self, script: str) -> Order | None:
        return load(self.store, self._path(self.name_of(script)), Order)

    def make(self, script: str, approved: float | None) -> Path:
        """Orders the video if that was approved, waits for it and brings it here."""
        name = self.name_of(script)
        order = self.find(script)
        if order and order.state is OrderState.READY and not self.file(name).exists():
            # Only its copy is gone. What it used was counted when it was made.
            update = {"state": OrderState.ORDERED, "credits_before": None}
            order = order.model_copy(update=update)
        open_one = order and order.state in (OrderState.SENDING, OrderState.ORDERED)
        if order and open_one and order.unit != self.settings.unit:
            raise OwnerError(
                f"This video was ordered for {order.unit}, and `through` in config/video.toml says "
                f"{self.settings.unit} now. Set it back to finish that order first"
            )
        new, aside = order is None or order.state is OrderState.REFUSED, None
        if order is None or order.state is OrderState.REFUSED:
            self._check(script, approved)
            left, price = self.avatars.credits_left(), estimate(script, self.settings)[1]
            self._check_means(left, price)
            if self.account and self.settings.through is Through.API:
                aside = self.account.set_aside(Decimal(str(price)))
            attempt = order.attempt + 1 if order else 1
            order = Order(
                state=OrderState.SENDING,
                key=f"saket-{name}-{attempt}",
                at=self.now(),
                estimate=price,
                unit=self.settings.unit,
                attempt=attempt,
                credits_before=left,
            )
            save(self.store, self._path(name), order)
        if order.state is OrderState.SENDING:
            order = self._send(name, order, script, new, aside)
        if order.state is OrderState.ORDERED:
            order = self._wait(name, order)
        return self.file(name)

    def _check(self, script: str, approved: float | None) -> None:
        settings, unit = self.settings, self.settings.unit
        if not settings.avatar_id or not settings.voice_id:
            raise OwnerError(
                "Choose an avatar and a voice first, with `saket video avatar --choose`"
            )
        if len(script) > MOST_CHARACTERS:
            raise OwnerError(f"The script is longer than HeyGen's {MOST_CHARACTERS} characters")
        if settings.per_minute <= 0:
            raise OwnerError(
                f"Set {unit}_per_minute in config/video.toml first. "
                "Without it the price can't be estimated, so nothing is ordered"
            )
        price = estimate(script, settings)[1]
        if approved is None:
            raise OwnerError(f"Nothing was ordered. To approve this, add --approve-{unit} {price}")
        if price > approved:
            raise OwnerError(f"The estimate is {price} {unit}, more than you approved")
        if price > settings.most:
            raise OwnerError(f"The estimate is {price} {unit}, more than max_{unit}_per_video")

    def _check_means(self, left: int | None, price: float) -> None:
        """What can't be known counts as not there, so that nothing is bought by mistake."""
        if self.settings.through is Through.PLAN:
            if left is None:
                raise OwnerError(
                    "HeyGen doesn't say how many credits are left. Nothing was ordered"
                )
            if left < price:
                raise OwnerError(
                    f"Your HeyGen plan has {left} credits left, and this needs {price}"
                )
            return
        if self.account is None:
            raise OwnerError("There is no monthly limit for heygen, so nothing was ordered")
        if self.account.limit - self.account.spent < Decimal(str(price)):
            raise OwnerError("This month's limit for heygen doesn't allow this video")

    def _send(
        self, name: str, order: Order, script: str, new: bool, aside: SetAside | None
    ) -> Order:
        if not new:
            if video := self.avatars.find(order.key):
                return self._ordered(name, order, video)
            within = self.avatars.repeat_within
            if within is None or self.now() - order.at > within:
                raise OwnerError(
                    "It isn't known whether HeyGen got this order, so it isn't sent again. Look "
                    f"in HeyGen's own list. To start over, delete {self._path(name)}"
                )
        line = self._line()
        try:
            with (self.meter or Meter()).timed(line):
                try:
                    video = self.avatars.order(script, self.settings, order.key)
                except UncertainError:
                    line.units = {f"{order.unit} that may be charged": order.estimate}
                    raise
                line.units = {"videos": 1}
                if line.paid is Paid.CHARGED:
                    line.charged_usd = Decimal(str(order.estimate))
        except ServiceError as error:
            # A refusal now says nothing about an earlier send whose answer was lost.
            refused = isinstance(error, NotSentError) or (
                type(error) is ServiceError and 400 <= (error.status or 0) < 500
            )
            if new and refused:
                order = order.model_copy(update={"state": OrderState.REFUSED})
                save(self.store, self._path(name), order)
                if self.account and aside:
                    self.account.correct(aside, Decimal(0))
            raise
        return self._ordered(name, order, video)

    def _ordered(self, name: str, order: Order, video: str) -> Order:
        order = order.model_copy(update={"state": OrderState.ORDERED, "video": video})
        save(self.store, self._path(name), order)
        return order

    def _line(self) -> Line:
        if self.settings.through is Through.PLAN:
            return Line(service="heygen", sign_in="subscription", paid=Paid.PLAN)
        return Line(service="heygen", sign_in="paid_key", paid=Paid.CHARGED, from_prices=True)

    def _count_credits(self, order: Order) -> None:
        """HeyGen doesn't say what one video used, so the plan is read before and after it."""
        if order.credits_before is None or self.meter is None:
            return
        with suppress(ServiceError):
            left = self.avatars.credits_left()
            if left is not None and left <= order.credits_before:
                line = self._line()
                line.units = {"credits": order.credits_before - left}
                self.meter.add(line)

    def _wait(self, name: str, order: Order) -> Order:
        for _ in range(MOST_LOOKS):
            seen = self.avatars.look(order.video)
            if seen.progress is Progress.READY:
                self.avatars.fetch(seen.url, self.file(name))
                state = OrderState.READY
            elif seen.progress is Progress.FAILED:
                state = OrderState.REFUSED
            else:
                self.sleep(SECONDS_BETWEEN_LOOKS)
                continue
            order = order.model_copy(update={"state": state})
            save(self.store, self._path(name), order)
            self._count_credits(order)
            if state is OrderState.REFUSED:
                raise OwnerError("HeyGen couldn't make this video. Its own site says why")
            return order
        raise OwnerError(
            "HeyGen is still working. Run the same command later. It won't order twice"
        )
