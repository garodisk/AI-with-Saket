"""The inbox with made-up items. The Drive part is our side of the contract, not the live one."""

import plistlib
import sys
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from saket_os.cli import main
from saket_os.drafts.commands import writer_for
from saket_os.errors import OwnerError, ServiceError
from saket_os.google.sign_in import Access
from saket_os.http import Http
from saket_os.inbox import commands
from saket_os.inbox.answers import NoteParts, Statement, StatementKind
from saket_os.inbox.folder import (
    GOOGLE_DOC,
    DriveInbox,
    Item,
    Kind,
    LocalInbox,
    MadeUpInbox,
    file_checksum,
)
from saket_os.inbox.settings import load_inbox_settings
from saket_os.inbox.work import Handler, State, load_log, note_text
from saket_os.providers import ProviderError
from saket_os.research.answers import VideoNotes
from saket_os.research.ledger import correct
from saket_os.research.settings import load_research_settings
from saket_os.speech import LocalSpeech, local_speech
from tests.test_providers import Service
from tests.world import PowerCutError, World


class Desk(MadeUpInbox):
    """An inbox whose files a test writes."""

    def __init__(self, world: World, **files: str) -> None:
        object.__setattr__(self, "now", world.now)
        object.__setattr__(self, "files", {k.replace("_", "."): v for k, v in files.items()})

    def items(self) -> list[Item]:
        return [
            Item(
                place=name,
                name=name,
                kind=desk_kind(name),
                size=len(text),
                changed=self.now() - timedelta(hours=1),
                fingerprint=text,
            )
            for name, text in self.__dict__["files"].items()
        ]

    def fetch(self, item: Item, to: Path) -> None:
        to.write_text(self.__dict__["files"][item.place])


def desk_kind(name: str) -> Kind:
    return {".txt": Kind.NOTE, ".m4a": Kind.VOICE, ".mov": Kind.CLIP}[Path(name).suffix]


@pytest.fixture
def world() -> World:
    return World()


def handle(world: World) -> dict[State, int]:
    workspace = world.workspace()
    handler = Handler(
        workspace,
        workspace.open_inbox(),
        workspace.speech(),
        load_inbox_settings(),
        load_research_settings(),
    )
    return dict(handler.run())


def names(world: World) -> dict[str, str]:
    return {h.item.name: h.id for h in load_log(world.store).items.values()}


def test_each_kind_of_thing_reaches_the_right_place_without_an_edition(world: World) -> None:
    assert handle(world) == {State.DRAFTED: 3, State.WAITING_FOR_VIDEO: 1, State.READY_TO_USE: 1}
    for name in ("idea.txt", "read later.txt", "walk.m4a"):
        drafts = world.store.names(f"drafts/{names(world)[name]}")
        assert {"linkedin-1-v1.txt", "x-1-v1.txt", "x-2-v1.txt", "script-1-v1.md"} <= set(drafts)
    assert "arriving.txt" not in names(world)


def test_nothing_is_handled_or_announced_twice(world: World) -> None:
    handle(world)
    before = dict(world.store.files)
    assert handle(world) == {}
    world.inbox = Desk(world, arriving_txt="I think it has arrived now")
    assert handle(world) == {State.DRAFTED: 1}
    assert {name: world.store.files[name] for name in before if "/handled" not in name} == {
        name: content for name, content in before.items() if "/handled" not in name
    }
    assert [subject for subject, _ in world.mail.sent] == ["Your inbox: 5 new", "Your inbox: 1 new"]
    assert "idea" not in world.mail.sent[0][1]


def test_the_same_content_under_two_names_is_one_item(world: World) -> None:
    world.inbox = Desk(world, a_txt="I think this is fine", b_txt="I think this is fine")
    assert handle(world) == {State.DRAFTED: 1}


def test_a_fact_without_a_source_is_listed_and_never_reaches_the_drafts(world: World) -> None:
    handle(world)
    item = names(world)["idea.txt"]
    assert "Lantern 2 costs 4 dollars" in world.store.text(f"inbox/{item}/summary.md")
    drafting = [r for r in world.model.asked if "owners_notes" in (r.evidence or "")]
    assert drafting
    assert not any("Lantern 2 costs 4 dollars." in (r.evidence or "") for r in drafting)
    assert "I tried Lantern 2" in writer_for(world.workspace(), item).notes


def test_words_the_owner_never_said_are_dropped(world: World) -> None:
    def parts(_request: Any) -> NoteParts:
        opinion = StatementKind.OPINION
        return NoteParts(
            title="t",
            statements=[
                Statement(quote="I think cats are best", text="Cats are best", kind=opinion),
                Statement(quote="I think tea is good", text="Tea is 90% good", kind=opinion),
            ],
        )

    world.model.answers[NoteParts] = parts
    world.inbox = Desk(world, a_txt="I think tea is good and that is all")
    assert handle(world) == {State.NOTHING_TO_USE: 1}
    assert not world.store.names("drafts")


def test_a_link_that_cannot_be_read_says_so(world: World) -> None:
    link = "https://example.com/made-up/missing"
    world.inbox = Desk(world, a_txt=link)
    assert handle(world) == {State.FAILED: 1}  # it may only be down, so it is tried again
    item = names(world)["a.txt"]
    assert link in world.store.text(f"inbox/{item}/summary.md").split("Not read")[1]


def test_links_in_a_sentence_are_read_and_too_many_are_named(world: World) -> None:
    site = "https://example.com/made-up"
    text = f"I liked this a lot: {site}/1. See also {site}/2, {site}/3; and {site}/4!"
    world.inbox = Desk(world, a_txt=text)
    assert handle(world) == {State.DRAFTED: 1}
    item = names(world)["a.txt"]
    assert f"{site}/4\n" in world.store.text(f"inbox/{item}/summary.md").split("Not read")[1]
    sources = world.store.text(f"inbox/{item}/sources.jsonl")
    assert all(f'"{site}/{number}"' in sources for number in (1, 2, 3))


def test_an_outage_stops_the_run_without_using_up_a_try(world: World) -> None:
    world.model.answers[NoteParts] = ProviderError("made-up plan limit")
    for _ in range(5):
        assert handle(world)[State.FAILED] == 1
    world.model.answers.clear()
    handle(world)
    handled = load_log(world.store).items.values()
    assert [h.state for h in handled].count(State.DRAFTED) == 3
    assert {h.attempts for h in handled} == {1}


def test_a_withdrawn_experience_is_gone_from_later_drafts(world: World) -> None:
    handle(world)
    item = names(world)["idea.txt"]
    claims = writer_for(world.workspace(), item).material.claims
    tried = next(name for name, claim in claims.items() if "I tried" in claim.text)
    correct(world.workspace(), item, tried, "")
    writer = writer_for(world.workspace(), item)
    assert "I tried" not in writer.notes
    assert writer._experience(["I tried it"])


def test_a_google_doc_is_known_by_its_words(world: World) -> None:
    class Docs(Desk):
        def items(self) -> list[Item]:
            return [
                item.model_copy(
                    update={"exported": True, "size": 0, "fingerprint": f"{item.name} 1"}
                )
                for item in super().items()
            ]

    words = "I think this is worth saying"
    world.inbox = Docs(world, a_txt=" ", b_txt=words, c_txt=words)
    assert handle(world) == {State.DRAFTED: 1}
    world.inbox = Docs(world, b_txt=words, c_txt=words)
    assert handle(world) == {}


@pytest.mark.parametrize(
    "refusal", [OwnerError("no"), ServiceError("Google Drive", "couldn't send a file", 403)]
)
def test_a_google_doc_that_does_not_open_holds_up_nothing(
    world: World, refusal: OwnerError
) -> None:
    class Docs(Desk):
        shut = 1000  # how often it still fails

        def items(self) -> list[Item]:
            return [
                item.model_copy(update={"exported": True, "size": 0, "fingerprint": item.name})
                if item.name.startswith("a")
                else item
                for item in super().items()
            ]

        def fetch(self, item: Item, to: Path) -> None:
            if item.name.startswith("a") and self.shut:
                self.shut -= 1
                raise refusal
            super().fetch(item, to)

    world.inbox = Docs(world, a_txt="I think Docs are fine", b_txt="I think this is worth saying")
    assert handle(world) == {State.DRAFTED: 1, State.FAILED: 1}
    assert handle(world) == handle(world) == {State.FAILED: 1}
    assert "failed: 1" in world.mail.sent[-1][1]  # after three tries the owner hears of it
    assert handle(world) == {}
    world.inbox.shut = 0
    assert handle(world) == {State.DRAFTED: 1}
    assert handle(world) == {}
    assert len(load_log(world.store).items) == 2  # the failed one is gone


def test_an_outage_costs_one_wait_and_the_rest_goes_on(world: World) -> None:
    class Down(Desk):
        tried = 0

        def items(self) -> list[Item]:
            return [
                item.model_copy(update={"exported": True, "size": 0, "fingerprint": item.name})
                if item.name.startswith("doc")
                else item
                for item in super().items()
            ]

        def fetch(self, item: Item, to: Path) -> None:
            if item.name.startswith("doc"):
                self.tried += 1
                raise ServiceError("Google Drive", "couldn't send a file", 403, limited=True)
            super().fetch(item, to)

    note = "I think this is worth saying"
    world.inbox = Down(world, doc1_txt="one", doc2_txt="two", doc3_txt="three", z_txt=note)
    for _ in range(4):  # an outage never uses up the three tries
        world.inbox.tried = 0
        handle(world)
        assert world.inbox.tried == 1
        done = {handled.state for handled in load_log(world.store).items.values()}
        assert State.DRAFTED in done  # in the first run already
    states = sorted(handled.state for handled in load_log(world.store).items.values())
    assert states == [State.DRAFTED, State.FAILED]
    [failed] = [h for h in load_log(world.store).items.values() if h.state is State.FAILED]
    assert failed.attempts == 0


def test_a_google_doc_that_opens_the_second_time_is_handled_once(world: World) -> None:
    """If it opened later in the same run, it would be known by another name the next time."""

    class Slow(Desk):
        tries = 0

        def items(self) -> list[Item]:
            about = {"exported": True, "size": 0, "fingerprint": "doc 1"}
            return [item.model_copy(update=about) for item in super().items()]

        def fetch(self, item: Item, to: Path) -> None:
            self.tries += 1
            if self.tries == 1:
                raise ServiceError("Google", "didn't answer")
            super().fetch(item, to)

    world.inbox = Slow(world, a_txt="I think Docs are fine")
    assert handle(world) == {State.FAILED: 1}
    assert handle(world) == {State.DRAFTED: 1}
    assert handle(world) == {}
    assert len(load_log(world.store).items) == 1


def test_a_video_link_is_watched(world: World) -> None:
    world.inbox = Desk(world, a_txt="https://youtu.be/abc123?si=tracking")
    assert handle(world) == {State.DRAFTED: 1}
    watched = [r.video_url for r in world.model.asked if r.output is VideoNotes]
    assert watched == ["https://youtube.com/watch?v=abc123"]


def test_one_bad_item_does_not_stop_the_rest_and_is_tried_three_times(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    class Broken:
        def transcribe(self, _media: Path) -> Any:
            raise ValueError("private words")

    world.speech = Broken()
    assert handle(world)[State.FAILED] == 1
    assert "private words" not in capsys.readouterr().err
    assert handle(world) == {State.FAILED: 1}
    assert len(world.mail.sent) == 1
    assert handle(world) == {State.FAILED: 1}
    assert world.mail.sent[1] == ("Your inbox: 1 new", "failed: 1\n\nhttps://drive.test/drafts")
    assert handle(world) == {}


def test_a_run_that_stops_anywhere_is_finished_by_the_next(world: World) -> None:
    whole = World()
    handle(whole)
    saves = len(whole.store.written)
    for stop in range(saves):
        stopped = World()
        stopped.store.stop_after = stop
        with pytest.raises(PowerCutError):
            handle(stopped)
        stopped.store.stop_after = None
        handle(stopped)
        states = [h.state for h in load_log(stopped.store).items.values()]
        assert states.count(State.DRAFTED) == 3
        assert len(stopped.mail.sent) <= 1
        assert set(stopped.store.files) == set(whole.store.files)  # nothing lost or doubled


def test_a_draft_may_say_only_what_the_note_said_happened(world: World) -> None:
    handle(world)
    writer = writer_for(world.workspace(), names(world)["idea.txt"])
    assert writer._experience(["I tried it twice."]) == []
    assert writer._experience(["I built it twice."])


def test_the_commands_work_and_an_item_can_be_tried_again(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    for module in (commands, sys.modules["saket_os.drafts.commands"]):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: world.workspace())
    assert main(["inbox", "look"]) == 0
    assert "files=6 clip=1 note=3" in capsys.readouterr().out
    assert main(["inbox", "folder"]) == 1  # only a production run has a folder in Drive
    assert main(["inbox", "run"]) == 0
    item = names(world)["idea.txt"]
    assert main(["inbox", "show", item]) == 0
    assert "Check these first" in capsys.readouterr().out
    assert main(["drafts", "revise", "x-1", "Shorter", "--edition", item]) == 0
    claim = next(iter(writer_for(world.workspace(), item).material.claims))
    assert main(["drafts", "correct", claim, "--withdraw", "--edition", item]) == 0
    assert "state=outdated" in capsys.readouterr().out
    assert main(["inbox", "retry", item]) == 0
    assert handle(world)[State.DRAFTED] == 1
    assert main(["inbox", "retry", "inbox-none"]) == 1
    assert main(["drafts", "list", "--edition", "inbox-none"]) == 1


# The folders


def test_a_folder_on_this_computer(tmp_path: Path) -> None:
    inbox = LocalInbox(tmp_path)
    (tmp_path / "note.TXT").write_text("hello")
    (tmp_path / "copy.txt").write_text("hello")
    (tmp_path / "secret.txt").symlink_to("/etc/hosts")
    (tmp_path / "folder").mkdir()
    found = inbox.items()
    assert [item.name for item in found] == ["copy.txt", "note.TXT"]
    assert found[0].fingerprint == found[1].fingerprint
    inbox.fetch(found[0], tmp_path / "fetched")
    assert file_checksum(tmp_path / "fetched") == found[0].fingerprint
    assert LocalInbox(tmp_path / "absent").items() == []


def drive(answer: Callable[[httpx.Request], httpx.Response]) -> DriveInbox:
    client = httpx.Client(transport=httpx.MockTransport(answer))
    http = Http("Google", client, sleep=lambda _: None)
    return DriveInbox(Access("client", "secret", "refresh", http), http, "folder-id")


def test_a_drive_folder(tmp_path: Path) -> None:
    file = {"modifiedTime": "2026-12-28T10:00:00.000Z"}
    listed = [
        file | {"id": "1", "name": "memo.m4a", "mimeType": "audio/mp4", "size": "9"},
        file | {"id": "2", "name": "Idea", "mimeType": "application/vnd.google-apps.document"},
        file | {"id": "3", "name": "Old", "mimeType": "application/vnd.google-apps.folder"},
    ]
    listed[0]["md5Checksum"] = "abc"
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        if request.url.path.endswith("/files"):
            assert "'folder-id' in parents" in request.url.params["q"]
            return httpx.Response(200, json={"files": listed})
        return httpx.Response(200, content=b"content")

    inbox = drive(answer)
    memo, document = inbox.items()
    assert (memo.kind, memo.fingerprint, memo.size) == (Kind.VOICE, "abc", 9)
    assert (document.kind, document.exported) == (Kind.NOTE, True)
    assert document.fingerprint.startswith("2 2026-12-28")
    for item in (memo, document):
        inbox.fetch(item, tmp_path / "file")
        assert (tmp_path / "file").read_bytes() == b"content"
    assert asked[-2].url.params["alt"] == "media"
    assert asked[-1].url.path.endswith("/2/export")


def test_what_drive_says_a_file_is_counts_more_than_its_name() -> None:
    def about(name: str, mime: str) -> dict[str, str]:
        when = "2026-12-28T10:00:00Z"
        return {"id": name, "name": name, "mimeType": mime, "modifiedTime": when}

    files = [
        about("instagram-research-2026-12-28.md", GOOGLE_DOC),
        about("instagram-research-2026-12-21", "text/markdown"),
        about("instagram-research-2026-12-14.md", "text/markdown"),
    ]
    asked: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url)
        return httpx.Response(200, json={"files": files, "access_token": "t", "expires_in": 9999})

    inbox = drive(answer)
    items = inbox.items()
    assert {item.kind for item in items} == {Kind.REPORT}
    assert [item.exported for item in items] == [True, False, False]
    assert items[0].mime == GOOGLE_DOC


def test_a_drive_folder_that_cannot_be_seen_is_an_error_not_an_empty_inbox() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        return httpx.Response(404)

    with pytest.raises(OwnerError, match="can't be seen"):
        drive(answer).items()


def test_a_download_is_tried_again_and_leaves_no_half_file(tmp_path: Path) -> None:
    service = Service(
        httpx.Response(503), httpx.ReadTimeout("x"), httpx.Response(200, content=b"a")
    )
    service.http.download("https://drive.test/1", tmp_path / "a")
    assert [path.name for path in tmp_path.iterdir()] == ["a"]

    class Cut(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            yield b"half"
            raise httpx.ReadError("the connection dropped")

    halves = [httpx.Response(200, stream=Cut()) for _ in range(4)]
    with pytest.raises(OwnerError, match="couldn't send a file"):
        Service(*halves).http.download("https://drive.test/1", tmp_path / "c")
    assert not (tmp_path / "c").exists()
    reasons = {"cannotExportFile": True, "userRateLimitExceeded": False}
    reasons["downloadQuotaExceeded"] = False
    for reason, for_good in reasons.items():
        body = {"error": {"code": 403, "errors": [{"reason": reason}]}}
        for ask in ("download", "send"):
            http = Service(httpx.Response(403, json=body)).http
            with pytest.raises(ServiceError, match="403") as error:
                if ask == "download":
                    http.download("https://drive.test/1", tmp_path / "b")
                else:
                    http.send("GET", "https://drive.test/1")
            assert error.value.for_good is for_good, reason


def test_saved_links_and_notes_are_read(tmp_path: Path) -> None:
    link = "https://example.com/a"
    (tmp_path / "a.webloc").write_bytes(plistlib.dumps({"URL": link}))
    (tmp_path / "b.url").write_text(f"[InternetShortcut]\r\nURL={link}\r\n")
    assert note_text(tmp_path / "a.webloc") == note_text(tmp_path / "b.url") == link
    for name, content in (("c.webloc", b"not a plist"), ("d.txt", b"\xff\xfe\x00\xd8")):
        (tmp_path / name).write_bytes(content)
        with pytest.raises(OwnerError):
            note_text(tmp_path / name)


# Speech


def test_speech_gives_every_word_its_time(monkeypatch: pytest.MonkeyPatch) -> None:
    class WhisperModel:
        def __init__(self, name: str, **_options: str) -> None:
            assert name == local_speech().settings.model

        def transcribe(self, media: str, **_options: Any) -> Any:
            if "broken" in media:
                raise ValueError("bad file")
            word = SimpleNamespace(word=" नमस्ते", start=0.1, end=0.5, probability=0.9)
            return iter([SimpleNamespace(words=[word])]), SimpleNamespace(language="hi")

    library = SimpleNamespace(WhisperModel=WhisperModel)
    monkeypatch.setitem(sys.modules, "faster_whisper", library)
    speech = local_speech()
    heard = speech.transcribe(Path("a.m4a"))
    assert (heard.language, heard.text, heard.words[0].end) == ("hi", "नमस्ते", 0.5)
    with pytest.raises(OwnerError, match="couldn't be read"):
        speech.transcribe(Path("broken.m4a"))


def test_missing_speech_software_is_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    with pytest.raises(OwnerError, match="uv sync --extra transcribe"):
        LocalSpeech(local_speech().settings).transcribe(Path("a.m4a"))
