"""Orders an avatar video from an approved script, once. HeyGen is always paid."""

import hashlib
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from saket_os.errors import OwnerError, ServiceError, UncertainError
from saket_os.evidence import Record
from saket_os.http import Http
from saket_os.store import LocalStore, load, save
from saket_os.usage import Line, Meter, Paid
from saket_os.video.settings import AvatarSettings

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
    def balance(self) -> str: ...
    def order(self, script: str, settings: AvatarSettings, key: str) -> str: ...
    def look(self, video: str) -> Look: ...
    def fetch(self, url: str, to: Path) -> None: ...
    def choices(self) -> list[str]: ...


@dataclass(frozen=True)
class HeyGen:
    key: str = field(repr=False)
    http: Http = field(default_factory=lambda: Http("HeyGen"))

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


class OrderState(StrEnum):
    SENDING = "sending"  # it may or may not have reached HeyGen
    ORDERED = "ordered"
    REFUSED = "refused"  # nothing was made
    READY = "ready"


class Order(Record):
    state: OrderState
    key: str
    at: datetime
    estimate_usd: float
    attempt: int
    video: str = ""


def estimate(script: str, settings: AvatarSettings) -> tuple[float, float]:
    """Seconds and dollars. The real price is what HeyGen charges."""
    seconds = len(script.split()) / settings.words_per_minute * 60
    return seconds, round(seconds / 60 * settings.usd_per_minute, 2)


@dataclass
class Orders:
    store: LocalStore
    avatars: Avatars
    settings: AvatarSettings
    now: Callable[[], datetime]
    sleep: Callable[[float], None] = time.sleep
    meter: Meter | None = None

    def name_of(self, script: str) -> str:
        chosen = f"{self.settings.avatar_id}\n{self.settings.voice_id}\n{script}"
        return hashlib.sha256(chosen.encode()).hexdigest()[:12]

    def _path(self, name: str) -> str:
        return f"{FOLDER}/{name}.json"

    def file(self, name: str) -> Path:
        return self.store.root / FOLDER / f"{name}.mp4"

    def find(self, script: str) -> Order | None:
        return load(self.store, self._path(self.name_of(script)), Order)

    def make(self, script: str, approved_usd: float | None) -> Path:
        """Orders the video if that was approved, waits for it and brings it here."""
        name = self.name_of(script)
        order = self.find(script)
        new = order is None or order.state is OrderState.REFUSED
        if order is None or order.state is OrderState.REFUSED:
            self._check(script, approved_usd)
            attempt = order.attempt + 1 if order else 1
            order = Order(
                state=OrderState.SENDING,
                key=f"saket-{name}-{attempt}",
                at=self.now(),
                estimate_usd=estimate(script, self.settings)[1],
                attempt=attempt,
            )
            save(self.store, self._path(name), order)
        if order.state is OrderState.SENDING:
            order = self._send(name, order, script, new)
        if order.state is OrderState.ORDERED:
            order = self._wait(name, order)
        return self.file(name)

    def _check(self, script: str, approved_usd: float | None) -> None:
        settings = self.settings
        if not settings.avatar_id or not settings.voice_id:
            raise OwnerError("Choose avatar_id and voice_id in config/video.toml first")
        if len(script) > MOST_CHARACTERS:
            raise OwnerError(f"The script is longer than HeyGen's {MOST_CHARACTERS} characters")
        if settings.usd_per_minute <= 0:
            raise OwnerError(
                "Set usd_per_minute in config/video.toml first, from your HeyGen plan. "
                "Without it the price can't be estimated, so nothing is ordered"
            )
        price = estimate(script, settings)[1]
        if approved_usd is None:
            raise OwnerError(f"Nothing was ordered. To approve this, add --approve-usd {price}")
        if price > approved_usd:
            raise OwnerError(f"The estimate is {price} dollars, more than you approved")
        if price > settings.max_usd_per_video:
            raise OwnerError(f"The estimate is {price} dollars, more than max_usd_per_video allows")

    def _send(self, name: str, order: Order, script: str, new: bool) -> Order:
        if self.now() - order.at > KEY_REMEMBERED:
            raise OwnerError(
                "It isn't known whether HeyGen got this order, and it's too late to ask again "
                f"safely. Look in HeyGen's own list. To start over, delete {self._path(name)}"
            )
        line = Line(service="heygen", sign_in="paid_key", paid=Paid.CHARGED, from_prices=True)
        try:
            with (self.meter or Meter()).timed(line):
                try:
                    video = self.avatars.order(script, self.settings, order.key)
                except UncertainError:
                    line.units = {"usd that may be charged": order.estimate_usd}
                    raise
                line.charged_usd = Decimal(str(order.estimate_usd))
                line.units = {"videos": 1}
        except ServiceError as error:
            # A refusal now says nothing about an earlier send whose answer was lost.
            refused = type(error) is ServiceError and 400 <= (error.status or 0) < 500
            if new and refused:
                order = order.model_copy(update={"state": OrderState.REFUSED})
                save(self.store, self._path(name), order)
            raise
        order = order.model_copy(update={"state": OrderState.ORDERED, "video": video})
        save(self.store, self._path(name), order)
        return order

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
            if state is OrderState.REFUSED:
                raise OwnerError("HeyGen couldn't make this video. Its own site says why")
            return order
        raise OwnerError(
            "HeyGen is still working. Run the same command later. It won't order twice"
        )
