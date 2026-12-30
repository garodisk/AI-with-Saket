"""Avatar orders: approved, and at most once. HeyGen is a stand-in, not the live service."""

from dataclasses import dataclass, field, replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from saket_os.cli import main
from saket_os.drafts import commands as drafts
from saket_os.errors import NotSentError, OwnerError, ServiceError, UncertainError
from saket_os.research.edition import run_edition
from saket_os.research.settings import load_research_settings
from saket_os.spending import Account, load_spending_settings
from saket_os.store import LocalStore, save
from saket_os.usage import Meter, Paid
from saket_os.video import commands
from saket_os.video.avatar import (
    CHOICE,
    KEY_REMEMBERED,
    Choice,
    HeyGen,
    Look,
    Orders,
    Progress,
    estimate,
    with_choice,
)
from saket_os.video.commands import spoken_script
from saket_os.video.project import load_project
from saket_os.video.settings import AvatarSettings, Through, load_video_settings
from tests.test_providers import Service
from tests.test_research import SOURCES
from tests.world import World

CHOSEN = AvatarSettings(
    through=Through.API,
    avatar_id="a",
    voice_id="v",
    credits_per_minute=20,
    max_credits_per_video=30,
    usd_per_minute=2,
    max_usd_per_video=3,
    words_per_minute=150,
    codex_home=Path("absent"),
)
PLAN = CHOSEN.model_copy(update={"through": Through.PLAN})
SCRIPT = "word " * 75  # half a minute, 1 dollar


@dataclass
class Studio:
    """Counts what it is asked to make."""

    ordered: list[str] = field(default_factory=list)
    problem: Exception | None = None
    progress: list[Progress] = field(default_factory=list)
    repeat_within: timedelta | None = KEY_REMEMBERED
    credits: list[int] = field(default_factory=list)
    made: dict[str, str] = field(default_factory=dict)

    def credits_left(self) -> int | None:
        return self.credits.pop(0) if self.credits else None

    def find(self, key: str) -> str | None:
        return self.made.get(key)

    def balance(self) -> str:
        return "1"

    def order(self, script: str, settings: AvatarSettings, key: str) -> str:
        self.ordered.append(key)
        if self.problem:
            raise self.problem
        return f"video-{len(self.ordered)}"

    def look(self, video: str) -> Look:
        return Look(self.progress.pop(0) if self.progress else Progress.READY, "https://x.test/a")

    def fetch(self, url: str, to: Path) -> None:
        to.write_bytes(b"film")

    def choices(self) -> list[str]:
        return ["avatar a: A"]


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(local=tmp_path)


def money(world: World, limit: str = "100") -> Account:
    limits = load_spending_settings()
    limits = limits.model_copy(update={"monthly_usd": {"heygen": Decimal(limit)}})
    return Account("heygen", limits, world.store, world.now)


def orders(world: World, studio: Studio, settings: AvatarSettings = CHOSEN) -> Orders:
    store, account = LocalStore(world.local), money(world)
    return Orders(store, studio, settings, world.now, sleep=lambda _: None, account=account)


def test_nothing_is_ordered_without_approval_of_the_price(world: World) -> None:
    studio = Studio()
    assert estimate(SCRIPT, CHOSEN) == (30, 1)
    with pytest.raises(OwnerError, match="--approve-usd 1"):
        orders(world, studio).make(SCRIPT, None)
    with pytest.raises(OwnerError, match="more than you approved"):
        orders(world, studio).make(SCRIPT, 0.5)
    for change, reason in (
        ({"max_usd_per_video": 0.5}, "max_usd_per_video"),
        ({"usd_per_minute": 0}, "usd_per_minute"),
        ({"avatar_id": ""}, "Choose an avatar"),
    ):
        with pytest.raises(OwnerError, match=reason):
            orders(world, studio, CHOSEN.model_copy(update=change)).make(SCRIPT, 100)
    with pytest.raises(OwnerError, match="characters"):
        orders(world, studio).make("word " * 2000, 100)
    assert studio.ordered == []


def test_one_approval_makes_one_video_however_often_it_runs(world: World) -> None:
    studio = Studio(progress=[Progress.WAITING, Progress.WAITING])
    file = orders(world, studio).make(SCRIPT, 1)
    assert file.read_bytes() == b"film"
    assert orders(world, studio).make(SCRIPT, None) == file
    assert len(studio.ordered) == 1


def test_a_lost_answer_is_asked_again_with_the_same_key_and_not_after_a_day(world: World) -> None:
    studio = Studio(problem=UncertainError("HeyGen", "didn't answer"))
    with pytest.raises(UncertainError):
        orders(world, studio).make(SCRIPT, 1)
    world.pass_time(days=1)
    with pytest.raises(OwnerError, match="isn't known"):
        orders(world, studio).make(SCRIPT, 1)
    assert len(studio.ordered) == 1
    world.pass_time(days=-1, hours=1)
    studio.problem = None
    orders(world, studio).make(SCRIPT, None)
    assert len(studio.ordered) == 2
    assert len(set(studio.ordered)) == 1  # HeyGen sees the same request


def test_a_refusal_after_a_lost_answer_does_not_open_a_second_order(world: World) -> None:
    studio = Studio(problem=UncertainError("HeyGen", "didn't answer"))
    with pytest.raises(UncertainError):
        orders(world, studio).make(SCRIPT, 1)
    studio.problem = ServiceError("HeyGen", "wants us to slow down", 429)
    with pytest.raises(ServiceError):
        orders(world, studio).make(SCRIPT, 1)
    studio.problem = None
    orders(world, studio).make(SCRIPT, 1)
    assert len(set(studio.ordered)) == 1


def test_a_refused_order_needs_a_new_approval(world: World) -> None:
    studio = Studio(problem=ServiceError("HeyGen", "refused the request", 402))
    with pytest.raises(ServiceError):
        orders(world, studio).make(SCRIPT, 1)
    studio.problem = None
    with pytest.raises(OwnerError, match="--approve-usd"):
        orders(world, studio).make(SCRIPT, None)
    studio.progress = [Progress.FAILED]
    with pytest.raises(OwnerError, match="couldn't make"):
        orders(world, studio).make(SCRIPT, 1)
    orders(world, studio).make(SCRIPT, 1)
    assert len(set(studio.ordered)) == 3


def test_waiting_ends_and_can_be_taken_up_again(world: World) -> None:
    studio = Studio(progress=[Progress.WAITING] * 130)
    with pytest.raises(OwnerError, match="won't order twice"):
        orders(world, studio).make(SCRIPT, 1)
    orders(world, studio).make(SCRIPT, None)
    assert len(studio.ordered) == 1


# Through the owner's plan


def test_a_plans_video_needs_approval_in_credits_and_records_what_it_used(world: World) -> None:
    studio = Studio(credits=[519, 519, 510], repeat_within=None)
    with pytest.raises(OwnerError, match="--approve-credits 10"):
        orders(world, studio, PLAN).make(SCRIPT, None)
    mine = orders(world, studio, PLAN)
    mine.meter = Meter()
    studio.credits = [519, 510]
    mine.make(SCRIPT, 10)
    [line] = mine.meter.lines
    assert (line.paid, line.charged_usd, line.requests) == (Paid.PLAN, 0, 1)
    assert line.units == {"videos": 1, "credits": 9}


def test_a_plan_without_enough_credits_orders_nothing(world: World) -> None:
    studio = Studio(credits=[4], repeat_within=None)
    with pytest.raises(OwnerError, match="4 credits left"):
        orders(world, studio, PLAN).make(SCRIPT, 10)
    assert studio.ordered == []


def test_a_lost_order_on_a_plan_is_looked_up_and_never_sent_again(world: World) -> None:
    lost = UncertainError("HeyGen", "didn't answer")
    studio = Studio(problem=lost, repeat_within=None, credits=[100])
    with pytest.raises(UncertainError):
        orders(world, studio, PLAN).make(SCRIPT, 10)
    studio.problem = None
    with pytest.raises(OwnerError, match="isn't known"):
        orders(world, studio, PLAN).make(SCRIPT, 10)
    studio.made = {studio.ordered[0]: "video-1"}
    assert orders(world, studio, PLAN).make(SCRIPT, None).exists()
    assert len(studio.ordered) == 1


def test_an_order_that_never_left_can_be_approved_again(world: World) -> None:
    never = NotSentError("HeyGen", "didn't answer")
    studio = Studio(problem=never, repeat_within=None, credits=[100, 100])
    with pytest.raises(NotSentError):
        orders(world, studio, PLAN).make(SCRIPT, 10)
    studio.problem = None
    assert orders(world, studio, PLAN).make(SCRIPT, 10).exists()


def test_a_plan_that_does_not_say_what_is_left_orders_nothing(world: World) -> None:
    studio = Studio(credits=[], repeat_within=None)
    with pytest.raises(OwnerError, match="how many credits"):
        orders(world, studio, PLAN).make(SCRIPT, 10)
    assert studio.ordered == []


def test_an_open_order_is_not_made_again_another_way(world: World) -> None:
    """A lost order on the plan must not become one that costs dollars, without a new yes."""
    studio = Studio(
        problem=UncertainError("HeyGen", "didn't answer"), repeat_within=None, credits=[100]
    )
    with pytest.raises(UncertainError):
        orders(world, studio, PLAN).make(SCRIPT, 10)
    studio.problem, studio.repeat_within = None, KEY_REMEMBERED
    for approved in (None, 100):
        with pytest.raises(OwnerError, match="ordered for credits"):
            orders(world, studio, CHOSEN).make(SCRIPT, approved)
    assert len(studio.ordered) == 1


def test_the_months_limit_holds_for_orders_that_cost_money(world: World) -> None:
    studio, limited = Studio(), money(world, "1.50")
    mine = orders(world, studio)
    mine.account = limited
    studio.problem = ServiceError("HeyGen", "refused the request", 402)
    with pytest.raises(ServiceError):
        mine.make(SCRIPT, 1)
    assert limited.spent == 0  # a refusal costs nothing
    studio.problem = None
    mine.make(SCRIPT, 1)
    assert limited.spent == 1
    with pytest.raises(OwnerError, match="This month's limit"):
        mine.make(SCRIPT + "more", 2)
    mine.account = None
    with pytest.raises(OwnerError, match="no monthly limit"):
        mine.make(SCRIPT + "more", 2)
    assert len(studio.ordered) == 2


def test_a_deleted_film_is_fetched_again_and_not_ordered_again(world: World) -> None:
    studio = Studio()
    file = orders(world, studio).make(SCRIPT, 1)
    file.unlink()
    assert orders(world, studio).make(SCRIPT, None).read_bytes() == b"film"
    assert len(studio.ordered) == 1


def test_the_choice_of_avatar_stays_out_of_the_public_settings(world: World) -> None:
    store = LocalStore(world.local)
    assert with_choice(store, CHOSEN) == CHOSEN
    save(store, CHOICE, Choice(avatar_id="mine", voice_id="my voice"))
    assert with_choice(store, CHOSEN).avatar_id == "mine"
    tracked = load_video_settings().avatar
    assert (tracked.avatar_id, tracked.voice_id, tracked.through) == ("", "", Through.PLAN)


def test_only_the_spoken_part_of_a_finished_script_is_used() -> None:
    assert spoken_script("# T\n\n## Say\n\nHello there.\n\nBye?\n") == "Hello there. Bye?"
    for wrong in ("# T\n\nHello", "## x\n## Say\n\nHi [Your take: what?]"):
        with pytest.raises(OwnerError):
            spoken_script(wrong)


@pytest.mark.slow
def test_a_script_becomes_a_labelled_video(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run_edition(world.workspace(), load_research_settings(), SOURCES)
    frame = load_video_settings().frame.model_copy(update={"width": 270, "height": 480})
    small = load_video_settings().model_copy(update={"frame": frame, "avatar": CHOSEN})
    monkeypatch.setattr(commands, "load_video_settings", lambda: small)
    opened = replace(world.workspace(), account=lambda _service: money(world))
    for module in (commands, drafts):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: opened)
    assert main(["drafts", "script", "1", "--language", "english"]) == 0
    assert main(["video", "avatar", "--choices"]) == 0
    assert main(["video", "avatar", "script-1"]) == 1
    assert "Nothing was ordered" in capsys.readouterr().err
    assert main(["video", "avatar", "script-1", "--approve-usd", "3"]) == 0
    assert main(["video", "avatar", "script-1"]) == 0
    out = capsys.readouterr().out
    assert "already_made=True" in out
    name = out.split("project=")[1].split()[0]
    made = load_project(LocalStore(world.local), name)
    assert made.media[0].made_with_ai
    assert main(["video", "avatar", "x-1"]) == 1
    other = small.model_copy(update={"avatar": CHOSEN.model_copy(update={"voice_id": "w"})})
    monkeypatch.setattr(commands, "load_video_settings", lambda: other)
    assert main(["video", "avatar", "script-1", "--approve-usd", "3"]) == 0
    assert "already_made" not in capsys.readouterr().out  # another voice is another video


# Our side of HeyGen's documented contract


def test_heygen_requests_match_its_documentation(tmp_path: Path) -> None:
    service = Service(
        httpx.Response(200, json={"data": {"video_id": "v1", "status": "pending"}}),
        httpx.Response(200, json={"data": {"status": "processing"}}),
        httpx.Response(
            200, json={"data": {"status": "completed", "video_url": "https://f.test/v"}}
        ),
        httpx.Response(200, content=b"film"),
        httpx.Response(200, json={"data": {"wallet": {"currency": "usd", "remaining_balance": 4}}}),
    )
    heygen = HeyGen("secret-key", service.http)
    assert heygen.order("Hello", CHOSEN, "key-1") == "v1"
    sent = service.requests[0]
    assert str(sent.url) == "https://api.heygen.com/v3/videos"
    assert sent.headers["X-Api-Key"] == "secret-key"
    assert sent.headers["Idempotency-Key"] == "key-1"
    assert service.sent(0)["type"] == "avatar"
    assert service.sent(0)["aspect_ratio"] == "9:16"
    assert heygen.look("v1").progress is Progress.WAITING
    assert heygen.look("v1") == Look(Progress.READY, "https://f.test/v")
    heygen.fetch("https://f.test/v", tmp_path / "film.mp4")
    assert "X-Api-Key" not in service.requests[3].headers
    assert heygen.balance() == "4 usd"
    assert "secret-key" not in repr(heygen)


def test_an_order_is_never_repeated_by_the_connection() -> None:
    service = Service(httpx.ReadTimeout("lost"))
    with pytest.raises(UncertainError):
        HeyGen("k", service.http).order("Hello", CHOSEN, "key-1")
    refused = Service(httpx.Response(402))
    with pytest.raises(ServiceError, match="402"):
        HeyGen("k", refused.http).order("Hello", CHOSEN, "key-1")
    assert len(service.requests) == len(refused.requests) == 1
