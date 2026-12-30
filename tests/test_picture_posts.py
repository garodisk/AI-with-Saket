"""Carousels, pictures and documents as posts: the exact files, in order, once."""

import argparse
import io
import json
from contextlib import nullcontext

import pytest
from PIL import Image

from saket_os.analytics.results import place_of
from saket_os.analytics.settings import Where
from saket_os.cli import main
from saket_os.errors import OwnerError, ServiceError
from saket_os.publishing import commands
from saket_os.publishing.buffer import post_input
from saket_os.publishing.pictures import how_many, opening_of
from saket_os.publishing.posts import Picture, Post, Queue, State, load_queue, problems
from saket_os.publishing.prepare import check_facts
from saket_os.publishing.settings import PublishingSettings, Service
from saket_os.research.ledger import correct
from saket_os.research.versions import load_manifest, manifest_path
from saket_os.settings import RunMode
from saket_os.speech import Word
from saket_os.store import checksum, save
from saket_os.video.commands import _drawn
from saket_os.video.project import Insert, Media, Place, Project, Version
from saket_os.visuals import commands as visuals
from saket_os.visuals.book import load_shelf
from saket_os.visuals.commands import studio_for
from saket_os.visuals.pictures import rights
from saket_os.visuals.plan import Origin
from tests.test_publishing import Studio, public, settings, studio
from tests.test_visuals import a_photo
from tests.world import World

__all__ = ["settings", "studio"]  # fixtures

STORY = "instagram-2026-12-28-story-1"
SLIDES = 6


@pytest.fixture
def told(studio: Studio, monkeypatch: pytest.MonkeyPatch) -> Studio:
    """With a finished story of six slides."""
    monkeypatch.setattr(visuals, "open_workspace", lambda _mode: studio.world.workspace())
    assert main(["visuals", "make", "story", "--idea", "1", "--look", "warm"]) == 0
    assert main(["visuals", "draw", "story-1"]) == 0
    return studio


def approve(studio: Studio, name: str) -> None:
    assert studio.run("approve", name, "--code", studio.post(name).code) == 0


def test_a_carousel_goes_out_as_the_approved_pictures_in_order(
    told: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    assert told.run("prepare", "story-1", "--channel", "instagram") == 0
    said = capsys.readouterr().out
    post = told.post(STORY)
    assert len(post.public.pictures) == len(post.files) == SLIDES
    for file, picture in zip(post.files, post.public.pictures, strict=True):
        assert file in said and picture.alt_text in said
        content = told.world.store.files[file]
        assert checksum(content) == picture.checksum
        with Image.open(io.BytesIO(content)) as opened:
            assert (opened.format, opened.size) == ("JPEG", (1080, 1350))
    assert "A made-up first line" in post.public.text  # its own caption
    approve(told, STORY)
    assert told.run("send") == 0
    assert told.desk.uploads == [told.world.store.files[file] for file in post.files]
    assert told.desk.attached == [f"asset-{n}" for n in range(1, SLIDES + 1)]


def test_a_story_whose_words_are_not_confirmed_goes_nowhere(
    told: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["visuals", "make", "story", "--idea", "1"]) == 0  # story-2, only words
    assert told.run("prepare", "story-2", "--channel", "instagram") == 1
    assert "only words so far" in capsys.readouterr().err
    with pytest.raises(OwnerError, match="only words so far"):
        _drawn(told.world.workspace(), argparse.Namespace(file="story-2", page=1, edition=None))


def test_what_a_story_is_compared_by(told: Studio) -> None:
    assert told.run("prepare", "story-1", "--channel", "instagram") == 0
    about = told.post(STORY).about
    assert (about.format, about.slides, about.look) == ("carousel", "6 to 8", "warm")
    assert about.arc and about.topic and about.opening
    assert place_of(Service.INSTAGRAM, about) is Where.INSTAGRAM_POST
    video = about.model_copy(update={"format": "video"})
    assert place_of(Service.INSTAGRAM, video) is Where.INSTAGRAM
    assert [opening_of(words) for words in ("Who paid?", "13 of 13 gave in", "It gave in")] == [
        "question", "figure", "statement",
    ]  # fmt: skip
    assert [how_many(n) for n in (1, 4, 6, 10)] == ["1", "2 to 5", "6 to 8", "9 or more"]


def test_a_picture_that_changed_since_the_approval_is_not_sent(told: Studio) -> None:
    assert told.run("prepare", "story-1", "--channel", "instagram") == 0
    approve(told, STORY)
    told.world.store.files[told.post(STORY).files[2]] = b"another picture"
    assert told.run("send") == 1
    assert told.desk.posts == {}
    assert told.desk.uploads == []


def test_a_new_version_of_the_carousel_needs_a_new_approval(told: Studio) -> None:
    assert told.run("prepare", "story-1", "--channel", "instagram") == 0
    approve(told, STORY)
    old = told.post(STORY).code
    assert main(["visuals", "revise", "story-1", "Another word", "--page", "2"]) == 0
    assert told.run("send") == 1
    assert told.desk.posts == {}
    assert told.run("prepare", "story-1", "--channel", "instagram") == 0
    assert told.post(STORY).code != old
    assert not told.post(STORY).approved


def test_another_order_is_another_post(told: Studio) -> None:
    assert told.run("prepare", "story-1", "--channel", "instagram") == 0
    post = told.post(STORY)
    turned = list(reversed(post.public.pictures))
    other = post.model_copy(update={"public": post.public.model_copy(update={"pictures": turned})})
    assert other.code != post.code


@pytest.mark.parametrize("command", [("change", STORY, "--text", "New words"), ("drop", STORY)])
def test_a_post_that_is_withdrawn_during_its_upload_is_not_sent(
    told: Studio, monkeypatch: pytest.MonkeyPatch, command: tuple[str, ...]
) -> None:
    """On GitHub the other command runs on another computer, so no lock stops it."""
    assert told.run("prepare", "story-1", "--channel", "instagram") == 0
    approve(told, STORY)
    monkeypatch.setattr(commands, "alone", lambda _workspace: nullcontext())

    def other_run() -> None:
        told.desk.meanwhile = lambda: None
        assert told.run(*command) == 0

    told.desk.meanwhile = other_run
    told.run("send")
    assert told.desk.uploads
    assert not told.desk.posts
    assert not any(post.approved_code for post in told.posts())


def test_pictures_that_arrived_are_not_uploaded_again(told: Studio) -> None:
    assert told.run("prepare", "story-1", "--channel", "instagram") == 0
    approve(told, STORY)

    def lost_after_two() -> None:
        if len(told.desk.uploads) == 3:
            told.desk.uploads.pop()
            raise ServiceError("Buffer", "couldn't be reached")

    told.desk.meanwhile = lost_after_two
    assert told.run("send") == 1
    assert told.post(STORY).approved
    assert told.desk.posts == {}
    told.desk.meanwhile = lambda: None
    assert told.run("send") == 0
    assert len(told.desk.uploads) == SLIDES


def test_a_corrected_fact_stops_the_carousel(told: Studio) -> None:
    assert told.run("prepare", "story-1", "--channel", "instagram") == 0
    approve(told, STORY)
    shelf = json.loads(told.world.store.text("visuals/2026-12-28/visuals.json"))
    claim = next(iter(shelf["visuals"][0]["versions"][-1]["claims"]))
    correct(told.world.workspace(), "2026-12-28", claim, "")
    assert told.run("send") == 1
    assert told.run("prepare", "story-1", "--channel", "instagram") == 1
    assert told.desk.posts == {}


def test_linkedin_gets_a_document_in_a_folder_ready_to_post(
    told: Studio, capsys: pytest.CaptureFixture[str]
) -> None:
    assert told.run("prepare", "linkedin-1", "--channel", "linkedin", "--visual", "story-1") == 0
    name = "linkedin-2026-12-28-linkedin-1"
    post = told.post(name)
    assert post.public.document_title and not post.public.pictures
    assert post.about.format == "document"
    capsys.readouterr()
    assert told.run("copy", name) == 0
    assert "how to post them" in capsys.readouterr().out
    files = {f.rsplit("/", 1)[1] for f in told.world.store.files if f"publishing/{name}/" in f}
    assert files == {"story-1.pdf", "words.txt", "how-to-post.md"}
    assert post.public.document_title in told.world.store.text(f"publishing/{name}/how-to-post.md")
    assert told.run("send") == 0
    assert told.desk.posts == {}  # LinkedIn goes by hand


def test_a_folder_by_hand_has_the_pictures_and_their_descriptions(
    told: Studio, settings: PublishingSettings
) -> None:
    by_hand = settings.channels["linkedin"].send
    settings.channels["instagram"] = settings.channels["instagram"].model_copy(
        update={"send": by_hand}
    )
    assert told.run("prepare", "story-1", "--channel", "instagram") == 0
    assert told.run("copy", STORY) == 0
    described = told.world.store.text(f"publishing/{STORY}/alt-text.txt")
    assert all(p.alt_text in described for p in told.post(STORY).public.pictures)
    assert f"publishing/{STORY}/slide-6.jpg" in told.world.store.files


def test_what_a_channel_cannot_take_is_refused(told: Studio) -> None:
    assert told.run("prepare", "x-1", "--channel", "x", "--visual", "story-1") == 1  # six
    assert told.run("prepare", "story-1", "--channel", "youtube") == 1
    assert told.run("prepare", "newsletter", "--channel", "substack", "--visual", "story-1") == 1
    assert main(["visuals", "make", "chart", "--idea", "1"]) == 0
    assert told.run("prepare", "chart-1", "--channel", "instagram") == 1  # it has no caption
    assert told.run("prepare", "x-1", "--channel", "x", "--visual", "chart-1") == 0
    [picture] = told.post("x-2026-12-28-x-1").public.pictures
    assert picture.alt_text
    silent = public(service=Service.X, pictures=[Picture(checksum="c", alt_text="")])
    assert problems(silent) == ["A picture has no alt text"]


def test_buffer_gets_pictures_and_documents_as_its_documentation_says() -> None:
    pictures = [Picture(checksum="1", alt_text="One"), Picture(checksum="2", alt_text="Two")]
    given = post_input("c", public(service=Service.INSTAGRAM, pictures=pictures), ["a", "b"])
    assert given["assets"] == [
        {"image": {"id": "a", "metadata": {"altText": "One"}}},
        {"image": {"id": "b", "metadata": {"altText": "Two"}}},
    ]
    assert given["metadata"] == {"instagram": {"type": "post", "shouldShareToFeed": True}}
    document = public(service=Service.LINKEDIN, document_title="A guide")
    given = post_input("c", document, ["a"])
    assert given["assets"] == [{"document": {"id": "a", "title": "A guide"}}]


def test_a_queue_from_before_pictures_still_opens(told: Studio) -> None:
    assert told.run("prepare", "x-1", "--channel", "x") == 0
    path = "publishing/queue.json"
    old = json.loads(told.world.store.text(path))
    del old["posts"][0]["uploaded"]
    old["posts"][0]["asset"] = "a1"
    told.world.store.files[path] = json.dumps(old).encode()
    [post] = load_queue(told.world.store).posts
    assert isinstance(post, Post) and post.state is State.PREPARED
    assert Queue(posts=[post]).find(post.id) is post


def test_a_finished_visual_can_be_shown_in_a_video(told: Studio) -> None:
    workspace = told.world.workspace()

    def wanted(file: str, page: int = 1) -> argparse.Namespace:
        return argparse.Namespace(file=file, page=page, edition=None)

    chosen = _drawn(workspace, wanted("story-1", 3))
    assert chosen
    page = told.world.store.files["visuals/2026-12-28/story-1/v2/page-3.png"]
    assert chosen.path.read_bytes() == page
    assert chosen.basis and chosen.basis.piece == "story-1" and chosen.basis.claims
    assert chosen.rights is None  # drawn by code
    photo = rights(Origin.AI, "", "", "", "A model")
    studio_for(workspace, "2026-12-28").place_photo("story-1", 2, a_photo(), photo)
    with_photo = _drawn(workspace, wanted("story-1", 2))
    assert with_photo and with_photo.rights and with_photo.rights.origin is Origin.AI
    assert _drawn(workspace, wanted("desk.mov")) is None  # a file or a name from the inbox
    with pytest.raises(OwnerError, match="no page 9"):
        _drawn(workspace, wanted("story-1", 9))
    shelf = json.loads(told.world.store.text("visuals/2026-12-28/visuals.json"))
    claim = next(iter(shelf["visuals"][0]["versions"][-1]["claims"]))
    assert main(["drafts", "correct", claim, "--withdraw"]) == 0
    with pytest.raises(OwnerError, match="was corrected"):
        _drawn(workspace, wanted("story-1"))


def test_a_video_with_a_corrected_fact_is_not_posted(told: Studio) -> None:
    workspace = told.world.workspace()
    chosen = _drawn(workspace, argparse.Namespace(file="story-1", page=1, edition=None))
    assert chosen and chosen.basis
    basis = chosen.basis
    talk = Media(name="talk", path="t", checksum="t", seconds=5, width=1, height=1)
    page = talk.model_copy(update={"name": "story-1", "seconds": 0, "basis": basis})
    word = Word(text="Hello", start=0, end=1, sure=1)
    shown = Insert(id="p1", first=1, last=1, place=Place.FULL, media="story-1")
    versions = [
        Version(number=number, made=told.world.now(), inserts=inserts)
        for number, inserts in ((1, []), (2, [shown]))
    ]
    project = Project(
        name="talk", source="talk", language="en", media=[talk, page], words=[word],
        captions=["Hello"], versions=versions,
    )  # fmt: skip
    check_facts(workspace, project, versions[1])
    assert main(["drafts", "correct", next(iter(basis.claims)), "--withdraw"]) == 0
    check_facts(told.world.workspace(), project, versions[0])  # it doesn't show the page
    with pytest.raises(OwnerError, match="A fact in story-1 was corrected"):
        check_facts(told.world.workspace(), project, versions[1])


def test_chosen_practice_visuals_go_to_drive_and_what_is_there_never_changes(
    told: Studio, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["visuals", "make", "story", "--idea", "1"]) == 0  # story-2
    drive = World()
    manifest = load_manifest(told.world.workspace(), "2026-12-28")
    assert manifest
    there = manifest.model_copy(update={"edition": "2026-12-28-r2"})
    save(drive.store, manifest_path("2026-12-28-r2"), there)
    spaces = {RunMode.DRY_RUN: told.world.workspace(), RunMode.PRODUCTION: drive.workspace()}
    monkeypatch.setattr(visuals, "open_workspace", spaces.__getitem__)
    asked = len(told.world.model.asked)

    def copy(*names: str) -> int:
        return main(["visuals", "to-drive", "2026-12-28", *names])

    assert copy("story-9") == 1
    assert not [name for name in drive.store.files if name.startswith("visuals/")]
    assert copy("story-2") == 0
    assert "story-2: " in capsys.readouterr().out
    place = "visuals/2026-12-28-r2"
    assert not [name for name in drive.store.files if name.startswith(f"{place}/story-1/")]
    assert [made.id for made in load_shelf(drive.store, "2026-12-28-r2").visuals] == ["story-2"]
    before = dict(drive.store.files)
    assert copy("story-1") == 0
    assert [made.id for made in load_shelf(drive.store, "2026-12-28-r2").visuals] == [
        "story-1",
        "story-2",
    ]
    assert all(drive.store.files[n] == before[n] for n in before if "/story-2/" in n)
    page = "story-1/v2/page-1.png"
    assert (
        drive.store.files[f"{place}/{page}"] == told.world.store.files[f"visuals/2026-12-28/{page}"]
    )
    assert len(told.world.model.asked) == asked

    # What the owner changed in Drive isn't replaced by a newer practice version.
    editable = f"{place}/story-1/visual.json"
    drive.store.files[editable] += b"\n"
    studio_for(told.world.workspace(), "2026-12-28").use_hook("story-1", 1)
    before = dict(drive.store.files)
    assert copy("story-1") == 1
    assert "edited in Drive" in capsys.readouterr().err
    assert drive.store.files == before
