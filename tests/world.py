"""A made-up world for whole-workflow tests: a clock, a store that can break, and alerts."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from saket_os.alerts import Attachment
from saket_os.editions import NEW_YORK
from saket_os.inbox.folder import MadeUpInbox
from saket_os.made_up.media import MadeUpAvatars, MadeUpSpeech
from saket_os.made_up.models import ANSWERS, FakeProvider
from saket_os.made_up.pages import MadeUpWeb
from saket_os.made_up.publisher import MadeUpPublisher
from saket_os.made_up.x import MadeUpX
from saket_os.made_up.youtube import MadeUpYouTube
from saket_os.providers import Budget, Metered, Provider, ProviderError, Request, Result, Usage
from saket_os.research.settings import ResearchSettings
from saket_os.settings import Job, RunMode
from saket_os.spending import Account, load_spending_settings
from saket_os.store import LocalStore
from saket_os.workspace import Workspace


class PowerCutError(BaseException):
    """The runner stopped. No `except Exception` can carry on after that."""


@dataclass
class MemoryStore:
    files: dict[str, bytes] = field(default_factory=dict)
    stop_after: int | None = None  # writes before the power goes
    written: list[str] = field(default_factory=list)

    def read(self, path: str) -> bytes | None:
        return self.files.get(path)

    def write(self, path: str, content: bytes) -> None:
        if self.stop_after is not None:
            if self.stop_after == 0:
                raise PowerCutError
            self.stop_after -= 1
        self.files[path] = content
        self.written.append(path)

    def write_file(self, path: str, file: Path) -> None:
        self.write(path, file.read_bytes())

    def fetch_file(self, path: str, to: Path) -> bool:
        if path in self.files:
            to.write_bytes(self.files[path])
        return path in self.files

    def names(self, folder: str) -> list[str]:
        inside = [
            name.removeprefix(f"{folder}/") for name in self.files if name.startswith(f"{folder}/")
        ]
        return sorted({name.split("/")[0] for name in inside})

    def link(self, folder: str) -> str:
        return f"https://drive.test/{folder}"

    def text(self, path: str) -> str:
        return self.files[path].decode()


@dataclass
class Mailbox:
    sent: list[tuple[str, str]] = field(default_factory=list)
    attached: list[Attachment | None] = field(default_factory=list)
    error: Exception | None = None

    def send(self, subject: str, body: str, attachment: Attachment | None = None) -> None:
        if self.error:
            raise self.error
        self.sent.append((subject, body))
        self.attached.append(attachment)


@dataclass
class Scripted:
    """The fake provider, with some answers replaced by a test."""

    answers: dict[type[BaseModel], Any] = field(default_factory=dict)
    asked: list[Request[Any]] = field(default_factory=list)

    def run[Output: BaseModel](self, request: Request[Output]) -> Result[Output]:
        self.asked.append(request)
        planned = self.answers.get(request.output)
        if isinstance(planned, Exception):
            raise planned
        if planned is None:
            return FakeProvider().run(request)
        answer = planned(request) if callable(planned) else planned
        return Result(answer, Usage(calls=1))


@dataclass
class World:
    moment: datetime = datetime(2026, 12, 28, 21, 5, tzinfo=NEW_YORK)
    store: MemoryStore = field(default_factory=MemoryStore)
    mail: Mailbox = field(default_factory=Mailbox)
    model: Scripted = field(default_factory=Scripted)
    missing: set[Job] = field(default_factory=set)
    web: Any = None
    inbox: Any = None
    reports: Any = None
    speech: Any = None
    avatars: Any = None
    publisher: Any = None
    x: Any = None
    youtube: Any = None
    local: Path = Path("absent")  # a test that makes videos gives a folder

    def now(self) -> datetime:
        return self.moment.astimezone(UTC)

    def pass_time(self, **time: float) -> None:
        self.moment += timedelta(**time)

    def workspace(self) -> Workspace:
        """A new one each time, like a new runner. Only the store survives."""

        def make(job: Job) -> Provider:
            if job in self.missing:
                raise ProviderError("made-up missing credential")
            return Metered(self.model, Budget(None))

        web = self.web or MadeUpWeb(self.now)
        return Workspace(
            RunMode.PRODUCTION,
            self.store,
            web,
            self.mail,
            make,
            lambda: self.inbox or MadeUpInbox(self.now),
            lambda: self.reports,
            lambda: self.speech or MadeUpSpeech(),
            lambda: self.avatars or MadeUpAvatars(),
            lambda: self.publisher or MadeUpPublisher(self.now),
            lambda: self.x or MadeUpX(self.now),
            lambda: self.youtube or MadeUpYouTube(),
            LocalStore(self.local),
            LocalStore(self.local),
            lambda service: Account(service, load_spending_settings(), self.store, self.now),
            self.now,
        )


def paid_x(settings: ResearchSettings) -> ResearchSettings:
    """With the two searches that cost money, which the tracked settings leave off."""
    use = settings.use.model_copy(update={"paid_x_api": True, "paid_x_search": True})
    return settings.model_copy(update={"use": use})


def made_up(shape: type[BaseModel], request: Request[Any]) -> Any:
    """What the fake provider would have said, for a test that changes a part of it."""
    assert shape in ANSWERS
    return FakeProvider().run(request).data
