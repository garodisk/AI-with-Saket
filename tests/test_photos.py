"""Google Photos, recordings and pictures in the inbox, and large files that break off half-way.

Our side of the contract, against stand-ins. Not proof of the live service.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from saket_os.cli import main
from saket_os.errors import OwnerError, ServiceError
from saket_os.google.photos import (
    HOST,
    EndedError,
    GooglePhotos,
    Picked,
    Picking,
    PickKind,
    Readiness,
)
from saket_os.google.sign_in import Access
from saket_os.http import PIECE, Http
from saket_os.inbox import commands as inbox_commands
from saket_os.inbox import photos_commands
from saket_os.inbox.folder import DriveInbox, Item, Kind, LocalInbox
from saket_os.inbox.library import all_media, brought_here, described, mark_used, named
from saket_os.inbox.photos import begin, bring_in
from saket_os.inbox.work import Handler, State, load_log
from saket_os.made_up.media import MadeUpPhotos, made_up_recording
from saket_os.workspace import Workspace
from tests.test_providers import Service
from tests.world import World

FILES = "https://lh3.googleusercontent.com/made-up"
TOKEN = httpx.Response(200, json={"access_token": "short-lived", "expires_in": 3600})
SESSION = {
    "id": "session-1",
    "pickerUri": "https://photos.google.com/picker/1",
    "expireTime": "2026-12-30T10:00:00Z",
    "pollingConfig": {"pollInterval": "2.5s", "timeoutIn": "600s"},
}


def media(name: str, kind: str = "PHOTO", **more: Any) -> dict[str, Any]:
    return {
        "id": name,
        "createTime": "2026-12-28T09:00:00Z",
        "type": kind,
        "mediaFile": {
            "baseUrl": f"{FILES}/{name}",
            "filename": name,
            "mediaFileMetadata": {"width": 1080, "height": 1920, **more},
        },
    }


def google(*answers: httpx.Response | Exception) -> tuple[GooglePhotos, Service]:
    service = Service(TOKEN, *answers)
    http = service.http
    return GooglePhotos(Access("client", "secret", "refresh", http), http), service


def test_a_link_is_made_and_the_choice_is_read_page_by_page() -> None:
    video = media("a.mov", "VIDEO", videoMetadata={"processingStatus": "PROCESSING"})
    photos, service = google(
        httpx.Response(200, json=SESSION),
        httpx.Response(200, json=SESSION | {"mediaItemsSet": True}),
        httpx.Response(200, json={"mediaItems": [video], "nextPageToken": "more"}),
        httpx.Response(200, json={"mediaItems": [media("b.heic")]}),
        httpx.Response(200, json={}),
    )
    picking = photos.begin(3)
    assert service.sent() == {"pickingConfig": {"maxItemCount": "3"}}
    assert (picking.link, picking.look_again_seconds) == (SESSION["pickerUri"], 2.5)
    assert not picking.chosen
    assert photos.look(picking).chosen
    clip, photo = photos.picked(picking)
    assert (clip.kind, clip.readiness) == (PickKind.VIDEO, Readiness.PROCESSING)
    assert (photo.name, photo.kind, photo.readiness) == (
        "b.heic",
        PickKind.PHOTO,
        Readiness.READY,
    )
    assert service.requests[-1].url.params["pageToken"] == "more"
    photos.end(picking)
    assert service.requests[-1].method == "DELETE"
    assert {str(r.url).split("?")[0].removeprefix(HOST) for r in service.requests[1:]} == {
        "/sessions",
        "/sessions/session-1",
        "/mediaItems",
    }


def picked(name: str = "a.jpg", kind: PickKind = PickKind.PHOTO, **more: Any) -> Picked:
    taken = datetime(2026, 12, 28, 9, tzinfo=UTC)
    address = f"{FILES}/{name}"
    usual = Picked(name, name, kind, taken, 540, 960, Readiness.READY, address)
    return replace(usual, **more)


def a_picking(**more: Any) -> Picking:
    until = datetime(2027, 1, 1, tzinfo=UTC)
    return Picking(id="session-1", link="https://photos.test", until=until, most=3, **more)


def test_a_photo_comes_as_it_was_taken_and_an_old_address_is_renewed(tmp_path: Path) -> None:
    photos, service = google(
        httpx.Response(403),
        httpx.Response(200, json={"mediaItems": [media("a.jpg")]}),
        httpx.Response(200, content=b"photo"),
        httpx.Response(200, content=b"video"),
    )
    photos.fetch(a_picking(), picked(), tmp_path / "a")
    assert (tmp_path / "a").read_bytes() == b"photo"
    photos.fetch(a_picking(), picked("b.mov", PickKind.VIDEO), tmp_path / "b")
    assert str(service.requests[-2].url).endswith("a.jpg=d")
    assert str(service.requests[-1].url).endswith("b.mov=dv")


def test_the_sign_in_is_sent_only_to_google(tmp_path: Path) -> None:
    photos, service = google()
    for address in ("https://evil.test/a", "http://lh3.googleusercontent.com/a"):
        with pytest.raises(ServiceError, match="isn't Google's"):
            photos.fetch(a_picking(), picked(address=address), tmp_path / "a")
    assert service.requests == []
    assert FILES not in repr(picked())


def test_a_video_is_followed_only_to_googles_own_places(tmp_path: Path) -> None:
    def moved(to: str) -> httpx.Response:
        return httpx.Response(302, headers={"Location": to})

    clip = Picked(
        "a", "a.mov", PickKind.VIDEO, datetime.now(UTC), 1, 1, Readiness.READY, f"{FILES}/a"
    )
    picking = Picking(id="session-1", link="", until=datetime.now(UTC), most=1)
    photos, service = google(
        moved("https://video-downloads.googleusercontent.com/x"), httpx.Response(200, content=b"v")
    )
    photos.fetch(picking, clip, tmp_path / "a.mov")
    assert (tmp_path / "a.mov").read_bytes() == b"v"
    assert service.requests[-1].url.host == "video-downloads.googleusercontent.com"
    for place in (
        "https://example.com/x",
        "http://lh3.googleusercontent.com/x",
        "https://googleusercontent.com.example.com/x",
        "https://user@example.com/.googleusercontent.com",
    ):
        photos, service = google(moved(place))
        with pytest.raises(ServiceError, match="unknown address"):
            photos.fetch(picking, clip, tmp_path / "b.mov")
        assert len(service.requests) == 2  # the sign-in and the first address, and no more
    photos, service = google(*[moved(f"{FILES}/a")] * 6)
    with pytest.raises(ServiceError, match="couldn't send"):
        photos.fetch(picking, clip, tmp_path / "c.mov")


def test_what_went_wrong_is_explained() -> None:
    with pytest.raises(EndedError, match="photos pick"):
        google(httpx.Response(404))[0].look(a_picking())
    with pytest.raises(OwnerError, match="Picker API"):
        google(httpx.Response(403))[0].begin(3)


# Bringing files in


class Album(MadeUpPhotos):
    """What the owner picked, as a test decides."""

    def __init__(self, *items: Picked, asked_before: int = 0) -> None:
        self.items = list(items)
        self.asked_before = asked_before  # how often the choice isn't made yet
        self.fetched: list[str] = []
        self.ended = 0

    def look(self, picking: Picking) -> Picking:
        self.asked_before -= 1
        return picking.model_copy(update={"chosen": self.asked_before < 0})

    def picked(self, picking: Picking) -> list[Picked]:
        return self.items

    def fetch(self, picking: Picking, item: Picked, to: Path) -> None:
        self.fetched.append(item.name)
        super().fetch(picking, item, to)

    def end(self, picking: Picking) -> None:
        self.ended += 1


@pytest.fixture
def phone(tmp_path: Path) -> World:
    return World(inbox=LocalInbox(tmp_path / "inbox"), local=tmp_path / "local")


def signed_in(world: World, album: Any) -> Workspace:
    return replace(world.workspace(), photos=lambda: album)


CLIP = picked("IMG_1.mov", PickKind.VIDEO)


def test_what_was_picked_lands_on_its_shelf_once(phone: World, tmp_path: Path) -> None:
    album = Album(CLIP, picked("IMG_2.jpg"), asked_before=2)
    work = signed_in(phone, album)
    assert begin(work, 3).link == begin(work, 3).link
    begin(work, 2)
    assert album.ended == 1  # Google is told that the first link is over
    album.ended = 0
    with pytest.raises(OwnerError, match="picked files already"):
        begin(work, 3)
    done = bring_in(work)
    assert [handled.state for handled in done.new] == [
        State.WAITING_FOR_VIDEO,
        State.READY_TO_USE,
    ]
    folder = tmp_path / "inbox"
    assert (folder / "videos" / "IMG_1.mov").is_file()
    assert (folder / "pictures" / "IMG_2.jpg").is_file()
    clip = named(work, "img_1.MOV")
    assert clip.item.seconds == pytest.approx(2, abs=0.1)
    assert "not the original file" in described(clip)
    assert "0:02" in described(clip) and "awaits editing" in described(clip)
    assert album.ended == 1
    with pytest.raises(OwnerError, match="Nothing was picked"):
        bring_in(work)

    # Picked again, under another ID: nothing is fetched, and nothing is kept twice.
    album.items = [replace(CLIP, id="other"), picked("IMG_2.jpg")]
    begin(work, 3)
    again = bring_in(work)
    assert (len(again.new), len(again.known), len(album.fetched)) == (0, 2, 2)
    # The same picture under another name is fetched once, and then recognized.
    album.items = [picked("copy.jpg")]
    begin(work, 3)
    assert bring_in(work).known[0].item.name == "IMG_2.jpg"
    assert len(all_media(work)) == 2
    # The inbox itself has nothing left to do with them.
    settings = (inbox_commands.load_inbox_settings(), inbox_commands.load_research_settings())
    phone.pass_time(hours=1)
    assert not Handler(work, work.open_inbox(), work.speech(), *settings).run()


def test_an_import_waits_for_the_choice_and_for_google(phone: World) -> None:
    album = Album(CLIP, asked_before=3)
    work = signed_in(phone, album)
    begin(work, 1)
    waits: list[float] = []
    album.asked_before = 1
    assert not bring_in(work).chosen
    album.asked_before = 3
    assert bring_in(work, wait=True, sleep=waits.append).new
    assert len(waits) == 3

    album.items = [
        picked("later.mov", PickKind.VIDEO, readiness=Readiness.PROCESSING),
        picked("broken.mov", PickKind.VIDEO, readiness=Readiness.FAILED),
    ]
    begin(work, 2)
    first = bring_in(work)
    assert (first.later, first.failed) == (
        ["later.mov"],
        ["broken.mov (Google couldn't prepare it)"],
    )
    album.items = [picked("later.mov", PickKind.VIDEO)]
    again = bring_in(work)  # with the same link, and it has the content of the first one
    assert (again.later, again.known[0].item.name, album.ended) == ([], "IMG_1.mov", 2)


def test_a_stopped_import_carries_on_and_an_old_link_is_replaced(phone: World) -> None:
    class Breaks(Album):
        def fetch(self, picking: Picking, item: Picked, to: Path) -> None:
            if item.name == "b.jpg" and "b.jpg" not in self.fetched:
                self.fetched.append("b.jpg")
                raise ServiceError("Google Photos", "couldn't send a file")
            super().fetch(picking, item, to)

    second = picked("b.jpg", taken=CLIP.taken + timedelta(minutes=1))
    album = Breaks(CLIP, second)
    work = signed_in(phone, album)
    begin(work, 2)
    [missed] = bring_in(work).missed
    assert missed.startswith("b.jpg") and album.ended == 0  # the link stays open for it
    assert len(bring_in(work).new) == 1
    assert (album.fetched.count("IMG_1.mov"), album.ended) == (1, 1)

    class Ended(Album):
        def look(self, picking: Picking) -> Picking:
            raise EndedError

    begin(work, 2)
    ended = signed_in(phone, Ended())
    with pytest.raises(EndedError):
        bring_in(ended)
    with pytest.raises(OwnerError, match="Nothing was picked"):
        bring_in(ended)
    with pytest.raises(OwnerError, match="at once"):
        begin(work, 0)


def test_one_bad_file_never_stops_the_others(phone: World, tmp_path: Path) -> None:
    class Mixed(Album):
        def fetch(self, picking: Picking, item: Picked, to: Path) -> None:
            if item.name == "gone.jpg":
                raise ServiceError("Google Photos", "couldn't send a file", 404)
            super().fetch(picking, item, to)
            if item.name == "damaged.mov":
                to.write_bytes(b"not a film")

    def one(name: str, after: int, kind: PickKind = PickKind.PHOTO) -> Picked:
        return picked(name, kind, taken=CLIP.taken + timedelta(minutes=after))

    album = Mixed(
        one("raw.dng", 1),
        one("moving.GIF", 2),
        one("gone.jpg", 3),
        one("damaged.mov", 4, PickKind.VIDEO),
        one("old.avi", 5, PickKind.VIDEO),
        one("good.jpg", 6),
    )
    work = signed_in(phone, album)
    begin(work, 6)
    done = bring_in(work)
    assert [handled.item.name for handled in done.new] == ["old.avi", "good.jpg"]
    assert done.new[0].item.kind is Kind.CLIP  # FFmpeg reads it, whatever its name
    assert [name.split()[0] for name in done.failed] == [
        "raw.dng",
        "moving.GIF",
        "gone.jpg",
        "damaged.mov",
    ]
    assert album.fetched == [
        "damaged.mov",
        "old.avi",
        "good.jpg",
    ]  # no picture it can't use
    kept = [path.name for path in (tmp_path / "inbox").rglob("*") if path.is_file()]
    assert sorted(kept) == ["good.jpg", "old.avi"]
    assert album.ended == 1

    class SignedOut(Album):
        def fetch(self, picking: Picking, item: Picked, to: Path) -> None:
            raise ServiceError("Google Photos", "refused the request", 401)

    begin(work, 1)
    out = SignedOut(one("next.jpg", 7))
    with pytest.raises(ServiceError):
        bring_in(signed_in(phone, out))
    assert out.ended == 0


# The library


def test_an_unlisted_file_is_refused_before_it_is_copied(phone: World, tmp_path: Path) -> None:
    raw = tmp_path / "IMG_4.dng"
    raw.write_bytes(b"raw")
    with pytest.raises(OwnerError, match="Only recordings and pictures"):
        inbox_commands.add_file(phone.workspace(), raw)
    assert not (tmp_path / "inbox").exists()


def test_a_file_from_this_computer_and_an_iphone_photo(phone: World, tmp_path: Path) -> None:
    photo = tmp_path / "IMG_3.HEIC"
    Image.new("RGB", (64, 32), "red").save(photo, "HEIF")
    clip = made_up_recording(tmp_path / "talk.mp4", seconds=1, size="180x320")
    work = phone.workspace()
    one, new = inbox_commands.add_file(work, photo)
    assert new and (one.item.width, one.item.height) == (64, 32)
    assert inbox_commands.add_file(work, photo) == (one, False)
    usable = brought_here(work, one)
    with Image.open(usable) as opened:
        assert (opened.format, opened.size) == ("JPEG", (64, 32))
    other, _ = inbox_commands.add_file(work, clip)
    assert brought_here(work, other).read_bytes() == clip.read_bytes()
    mark_used(work, [one.id, other.id], "wrong-plan")
    assert named(work, other.id).state is State.IN_VIDEO
    assert "used in wrong-plan" in described(named(work, one.id))
    with pytest.raises(OwnerError, match="inbox media"):
        named(work, "nothing.mov")


def test_two_files_with_one_name_are_both_kept(phone: World, tmp_path: Path) -> None:
    for colour in ("red", "blue"):
        folder = tmp_path / colour
        folder.mkdir()
        Image.new("RGB", (32, 32), colour).save(folder / "IMG_1.png")
        inbox_commands.add_file(phone.workspace(), folder / "IMG_1.png")
    assert {p.name for p in (tmp_path / "inbox" / "pictures").iterdir()} == {
        "IMG_1.png",
        "IMG_1 (2).png",
    }


def test_the_commands(
    phone: World,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for module in (inbox_commands, photos_commands):
        monkeypatch.setattr(
            module, "open_workspace", lambda _mode: signed_in(phone, MadeUpPhotos())
        )
    assert main(["photos", "pick", "--most", "3"]) == 0
    assert "https://photos.google.com/made-up-picker" in capsys.readouterr().out
    assert main(["photos", "import"]) == 0
    assert "chosen=True new=2" in capsys.readouterr().out
    late = tmp_path / "inbox" / "videos" / "late.mov"
    late.write_bytes(b"still coming")
    assert main(["inbox", "media", "--awaiting"]) == 0
    shown = capsys.readouterr().out
    assert "made-up.mp4" in shown and "made-up.jpg" not in shown
    assert "recordings=1 awaiting_editing=1 pictures=1" in shown
    assert main(["inbox", "add", str(tmp_path / "absent.mov")]) == 1
    note = tmp_path / "note.txt"
    note.write_text("words")
    assert main(["inbox", "add", str(note)]) == 1
    assert main(["inbox", "add", str(tmp_path / "inbox" / "videos" / "made-up.mp4")]) == 0
    assert "new=False" in capsys.readouterr().out


# The shelves in Drive


def test_drive_shelves_are_read_and_filled(tmp_path: Path) -> None:
    folder = "application/vnd.google-apps.folder"
    when = "2026-12-28T10:00:00Z"

    def about(name: str, mime: str, **more: Any) -> dict[str, Any]:
        return {"id": name, "name": name, "mimeType": mime, "modifiedTime": when, **more}

    inside = {
        "inbox": [about("videos", folder), about("private", folder), about("a.txt", "text/plain")],
        "videos": [
            about(
                "IMG_1",
                "video/quicktime",
                size="9",
                videoMediaMetadata={"width": 1080, "height": 1920, "durationMillis": "61500"},
            )
        ],
        "private": [about("secret.mov", "video/quicktime")],
    }
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 9999})
        if request.url.host == "upload.test":
            sent = about("b.png", "image/png")
            return httpx.Response(200, json=sent)
        if "upload" in request.url.path:
            return httpx.Response(200, headers={"Location": "https://upload.test/session"})
        if request.url.path.endswith("generateIds"):
            return httpx.Response(200, json={"ids": ["pictures-id"]})
        if request.method == "GET" and "q" in request.url.params:
            place = request.url.params["q"].split("'")[1]
            return httpx.Response(200, json={"files": inside[place]})
        return httpx.Response(200, json={})

    http = Http("Google", httpx.Client(transport=httpx.MockTransport(answer)))
    inbox = DriveInbox(Access("c", "s", "r", http), http, "inbox", shelves=True)
    items = {item.name: item for item in inbox.items()}
    assert set(items) == {"a.txt", "IMG_1"}  # a folder of another name isn't looked into
    clip = items["IMG_1"]
    assert (clip.kind, clip.seconds, clip.height) == (Kind.CLIP, 61.5, 1920)
    file = tmp_path / "b.png"
    file.write_bytes(b"picture")
    added = inbox.add(file, "b.png")
    assert (added.kind, added.size) == (Kind.PICTURE, 7)
    assert added.fingerprint == inbox.fingerprint(file)
    made = [r for r in seen if r.method == "POST" and r.url.path.endswith("/drive/v3/files")]
    assert b'"pictures"' in made[0].content


# Files that break off


class Cut(httpx.SyncByteStream):
    def __iter__(self) -> Any:
        yield b"half"
        raise httpx.ReadError("the connection dropped")


def test_a_download_carries_on_where_it_stopped(tmp_path: Path) -> None:
    tag = {"ETag": '"one"'}
    service = Service(
        httpx.Response(200, stream=Cut(), headers=tag),
        httpx.Response(206, content=b" done", headers={"Content-Range": "bytes 4-8/9", **tag}),
    )
    service.http.download("https://drive.test/1", tmp_path / "a")
    assert (tmp_path / "a").read_bytes() == b"half done"
    assert service.requests[1].headers["Range"] == "bytes=4-"
    assert service.requests[1].headers["If-Range"] == '"one"'
    # A service that sends the whole file again is believed.
    whole = Service(
        httpx.Response(200, stream=Cut(), headers=tag), httpx.Response(200, content=b"new")
    )
    whole.http.download("https://drive.test/1", tmp_path / "b")
    assert (tmp_path / "b").read_bytes() == b"new"


def test_an_upload_carries_on_where_it_stopped(tmp_path: Path) -> None:
    file = tmp_path / "long.mp4"
    file.write_bytes(b"x" * (PIECE + 5))
    service = Service(
        httpx.Response(308, headers={"Range": f"bytes=0-{PIECE - 1}"}),
        httpx.ReadTimeout("lost"),
        httpx.Response(308, headers={"Range": f"bytes=0-{PIECE + 1}"}),
        httpx.Response(201, json={"id": "done"}),
    )
    assert service.http.upload("https://upload.test/1", file, dict) == {"id": "done"}
    assert [r.headers["Content-Range"] for r in service.requests] == [
        f"bytes 0-{PIECE - 1}/{PIECE + 5}",
        f"bytes {PIECE}-{PIECE + 4}/{PIECE + 5}",
        f"bytes */{PIECE + 5}",
        f"bytes {PIECE + 2}-{PIECE + 4}/{PIECE + 5}",
    ]
    # It had arrived, and only the answer was lost.
    late = Service(httpx.ReadTimeout("lost"), httpx.Response(200, json={"id": "done"}))
    file.write_bytes(b"short")
    assert late.http.upload("https://upload.test/1", file, dict) == {"id": "done"}


def test_an_upload_that_cannot_work_stops(tmp_path: Path) -> None:
    file = tmp_path / "a.mp4"
    file.write_bytes(b"short")
    with pytest.raises(ServiceError, match="refused a file") as error:
        Service(httpx.Response(403)).http.upload("https://upload.test/secret", file, dict)
    assert "secret" not in str(error.value)
    for answer in (httpx.Response(503), httpx.Response(308)):
        stuck = Service(*[answer] * 9)
        with pytest.raises(ServiceError, match="whole file"):
            stuck.http.upload("https://upload.test/1", file, dict)
        assert len(stuck.requests) <= 8


def test_an_item_can_say_when_it_was_taken() -> None:
    when = datetime(2026, 12, 28, 9, tzinfo=UTC)
    item = Item(
        place="a", name="a.mov", kind=Kind.CLIP, size=1, changed=when, fingerprint="a", taken=when
    )
    assert Item.model_validate_json(item.model_dump_json()) == item


def test_the_log_is_the_only_list(phone: World) -> None:
    assert load_log(phone.store).items == {}
    assert all_media(phone.workspace()) == []
