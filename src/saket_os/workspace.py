"""Everything a command may touch, chosen once by the kind of run."""

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

from saket_os.alerts import Alerts, NoAlerts
from saket_os.browser import Chrome, Printer, find_chrome
from saket_os.credentials import Setting, local_environment, need, x_token
from saket_os.google import drive_store, gmail_alerts, google_access, photo_picker
from saket_os.google.photos import PhotoPicker
from saket_os.google.reader import LentAccess
from saket_os.google.settings import DriveAccess, load_google_settings
from saket_os.http import Http
from saket_os.inbox.folder import DriveInbox, Inbox, LocalInbox, MadeUpInbox
from saket_os.made_up.media import MadeUpAvatars, MadeUpPhotos, MadeUpSpeech
from saket_os.made_up.models import FakeProvider
from saket_os.made_up.pages import MadeUpWeb
from saket_os.made_up.printer import MadeUpPrinter
from saket_os.made_up.publisher import MadeUpPublisher, MadeUpUploads
from saket_os.made_up.x import MadeUpX
from saket_os.made_up.youtube import MadeUpYouTube
from saket_os.providers import Budget, Metered, Provider, Usage, live_provider, openrouter
from saket_os.publishing.buffer import Buffer, Publisher
from saket_os.publishing.youtube import Uploader, YouTubeUploads
from saket_os.research import x_api
from saket_os.research.x_api import LiveX, XApi
from saket_os.research.youtube import LiveYouTube, YouTube
from saket_os.settings import Job, RunMode, load_provider_settings
from saket_os.speech import Speech, local_speech
from saket_os.spending import Account, load_spending_settings
from saket_os.store import LocalStore, ReadOnce, Store
from saket_os.usage import METER, Meter
from saket_os.video.avatar import Avatars, HeyGen
from saket_os.video.heygen_plan import Codex, HeyGenPlan
from saket_os.video.settings import Through, load_video_settings
from saket_os.web import Web, public_web

DATA = Path("data")
DROP_FOLDER = "drop-here"  # inside "Saket OS" in Drive


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Workspace:
    mode: RunMode
    store: Store
    web: Web
    alerts: Alerts
    make_provider: Callable[[Job], Provider]
    open_inbox: Callable[[], Inbox]
    open_reports: Callable[[], Inbox | None]  # another tool's reports, if a folder is set
    speech: Callable[[], Speech]
    avatars: Callable[[], Avatars]
    publisher: Callable[[], Publisher]
    x: Callable[[], XApi]
    youtube: Callable[[], YouTube]
    local: LocalStore  # for videos, which stay on this computer in every kind of run
    paid: LocalStore  # orders that cost money, so that no kind of run buys one twice
    account: Callable[[str], Account]  # a paid service's money this month
    now: Callable[[], datetime] = utc_now
    printer: Callable[[], Printer] = MadeUpPrinter
    photos: Callable[[], PhotoPicker] = MadeUpPhotos
    uploader: Callable[[], Uploader] = MadeUpUploads  # straight to YouTube
    meter: Meter = field(default_factory=Meter)
    books: Store | None = None  # where money and use are written down, if not with the rest
    reports: Mapping[str, Callable[[], str]] = field(default_factory=dict)  # their own counts
    _providers: dict[Job, Provider] = field(default_factory=dict)

    def provider(self, job: Job) -> Provider:
        """One provider for the whole run, so that its spending cap covers the whole run."""
        if job not in self._providers:
            self._providers[job] = self.make_provider(job)
        return self._providers[job]

    def accounts(self) -> list[Account]:
        """Every service that has a monthly limit."""
        return [self.account(name) for name in load_spending_settings().monthly_usd]

    def usage(self) -> dict[Job, Usage]:
        return {
            job: provider.usage
            for job, provider in self._providers.items()
            if isinstance(provider, Metered)
        }


def reading_once(workspace: Workspace) -> Workspace:
    """The same, for a look at many things. Not for changing what it read."""
    return replace(workspace, store=ReadOnce(workspace.store))


def open_workspace(mode: RunMode, process: Mapping[str, str] = os.environ) -> Workspace:
    if mode is RunMode.OFFLINE:
        return offline_workspace(LocalStore(DATA / mode))
    environment = local_environment(process)
    settings, limits = load_provider_settings(), load_spending_settings()
    # The cloud can only keep its record in Drive. This computer keeps one for all its dry runs.
    store = drive_store(environment) if mode is RunMode.PRODUCTION else LocalStore(DATA / mode)

    # One record of money for practice and real runs, as soon as Drive can hold it.
    books = store if mode is RunMode.PRODUCTION or not has_google(environment) else None
    books = books or drive_store(environment)
    METER.store = books

    def account(service: str) -> Account:
        return Account(service, limits, books, utc_now, METER.writer)

    @cache  # one for the whole run, because X charges a post or author once a day
    def x() -> LiveX:
        return LiveX(x_token(environment), account("x"), limits.x_prices, meter=METER)

    def make(job: Job) -> Provider:
        return live_provider(job, settings, environment, account, meter=METER)

    if mode is RunMode.DRY_RUN:
        return Workspace(
            mode,
            store,
            public_web(),
            NoAlerts(),
            make,
            lambda: LocalInbox(DATA / "inbox"),
            lambda: shared_reports(environment),
            local_speech,
            lambda: heygen(environment),
            lambda: buffer(environment),
            x,
            lambda: youtube(environment),
            LocalStore(DATA / mode),
            LocalStore(DATA),
            account,
            printer=chrome,
            photos=lambda: photo_picker(environment),
            uploader=lambda: youtube_uploads(environment),
            meter=METER,
            books=books,
            reports=own_counts(environment),
        )
    return Workspace(
        mode,
        store,
        public_web(),
        gmail_alerts(environment),
        make,
        lambda: drive_inbox(environment),
        lambda: shared_reports(environment),
        local_speech,
        lambda: heygen(environment),
        lambda: buffer(environment),
        x,
        lambda: youtube(environment),
        LocalStore(DATA / mode),
        LocalStore(DATA),
        account,
        printer=chrome,
        photos=lambda: photo_picker(environment),
        uploader=lambda: youtube_uploads(environment),
        meter=METER,
        books=books,
        reports=own_counts(environment),
    )


def chrome() -> Chrome:
    return Chrome(find_chrome())


def own_counts(environment: Mapping[str, str]) -> dict[str, Callable[[], str]]:
    """The services that can be asked what we used."""
    why = "Its own count needs it"
    router, heygen_key = Setting.OPENROUTER_API_KEY, Setting.HEYGEN_API_KEY
    counts = {
        "x": lambda: x_api.usage_report(x_token(environment)),
        "openrouter": lambda: openrouter.usage_report(need(router, environment, why)),
    }
    avatar = load_video_settings().avatar
    if avatar.through is Through.PLAN:
        usable = avatar.codex_home.expanduser().is_dir()
    else:
        usable = bool(environment.get(heygen_key, "").strip())
    if usable:
        counts["heygen"] = lambda: f"{heygen(environment).balance()} left"
    return counts


def has_google(environment: Mapping[str, str]) -> bool:
    names = (
        Setting.GOOGLE_CLIENT_ID,
        Setting.GOOGLE_CLIENT_SECRET,
        Setting.GOOGLE_REFRESH_TOKEN,
    )
    return all(environment.get(name, "").strip() for name in names)


def heygen(environment: Mapping[str, str]) -> Avatars:
    chosen = load_video_settings().avatar
    if chosen.through is Through.PLAN:
        return HeyGenPlan(Codex(chosen.codex_home))
    return HeyGen(need(Setting.HEYGEN_API_KEY, environment, "AI avatars need it"))


def youtube(environment: Mapping[str, str]) -> LiveYouTube:
    key = need(Setting.YOUTUBE_API_KEY, environment, "Video lengths need it")
    return LiveYouTube(key, meter=METER)


def buffer(environment: Mapping[str, str]) -> Buffer:
    return Buffer(need(Setting.BUFFER_API_KEY, environment, "Publishing and its results need it"))


def youtube_uploads(environment: Mapping[str, str]) -> YouTubeUploads:
    access = google_access(
        environment,
        Setting.YOUTUBE_UPLOAD_TOKEN,
        "Uploading straight to YouTube needs it",
        "saket google sign-in --youtube",
    )
    return YouTubeUploads(access)


def drive_inbox(environment: Mapping[str, str]) -> DriveInbox:
    # Another folder only if the owner names one. Ours needs no setting, and we can always see it.
    folder = environment.get(Setting.DRIVE_INBOX_FOLDER, "").strip()
    folder = folder or drive_store(environment).folder(DROP_FOLDER)
    own, http = google_access(environment), Http("Google Drive")
    if load_google_settings().drive_access is DriveAccess.SHARED_INBOX:
        why = "The inbox is read through it, because config/google.toml says shared_inbox"
        reader = LentAccess(need(Setting.RESEARCH_READER, environment, why), Http("Google sign-in"))
        return DriveInbox(reader, http, folder, shelves=True, writer=own)
    return DriveInbox(own, http, folder, shelves=True)


def shared_reports(environment: Mapping[str, str]) -> DriveInbox | None:
    folder = environment.get(Setting.RESEARCH_FOLDER, "").strip()
    if not folder:
        return None
    reader = need(Setting.RESEARCH_READER, environment, "The research folder is read through it")
    return DriveInbox(LentAccess(reader, Http("Google sign-in")), Http("Google Drive"), folder)


def offline_workspace(
    store: Store, now: Callable[[], datetime] = utc_now, local: LocalStore | None = None
) -> Workspace:
    """Made-up pages and answers. No credential is read and nothing leaves the computer."""
    local = local or LocalStore(DATA / RunMode.OFFLINE)
    return Workspace(
        RunMode.OFFLINE,
        store,
        MadeUpWeb(now),
        NoAlerts(),
        lambda _job: Metered(FakeProvider(), Budget(None)),
        lambda: MadeUpInbox(now),
        lambda: None,
        MadeUpSpeech,
        MadeUpAvatars,
        lambda: MadeUpPublisher(now),
        lambda: MadeUpX(now),
        MadeUpYouTube,
        local,
        local,
        lambda service: Account(service, load_spending_settings(), store, now),
        now,
    )
