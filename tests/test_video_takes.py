"""Takes, zooms, transitions, lengths, and projects that move between computers."""

import subprocess
import sys
from array import array
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from saket_os.cli import main
from saket_os.errors import OwnerError
from saket_os.inbox import commands as inbox_commands
from saket_os.inbox.folder import LocalInbox
from saket_os.inbox.library import add_file
from saket_os.made_up.media import made_up_recording
from saket_os.speech import Transcript, Word, evenly_timed
from saket_os.store import load
from saket_os.video import commands
from saket_os.video.answers import Action, Changes, Moment, Shorter, Take, Takes, Visuals
from saket_os.video.changes import ChangeError
from saket_os.video.deliver import Manifest, manifest_path, note_approvals, opened
from saket_os.video.ffmpeg import look_at, run
from saket_os.video.plan import first_version, length_cuts, version_timeline
from saket_os.video.project import Cut, CutReason, Media, Project, Transition, Version, load_project
from saket_os.video.render import Render, review_file
from saket_os.video.settings import VideoSettings
from saket_os.video.takes import (
    Recording,
    Strip,
    choose_takes,
    cut_into_strips,
    cuts_for,
    ended,
    forward_runs,
    put_together,
    story_order,
)
from saket_os.video.timing import as_asked, captions
from tests.test_video import RULES, SETTINGS, apply, change, project, words
from tests.world import World


@pytest.fixture
def small() -> VideoSettings:
    frame = SETTINGS.frame.model_copy(update={"width": 270, "height": 480})
    return SETTINGS.model_copy(update={"frame": frame})


@pytest.fixture
def world(tmp_path: Path, small: VideoSettings, monkeypatch: pytest.MonkeyPatch) -> World:
    made = World(local=tmp_path / "mac")
    for module in (commands, inbox_commands, sys.modules["saket_os.publishing.commands"]):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: made.workspace())
    monkeypatch.setattr(commands, "load_video_settings", lambda: small)
    return made


def take(first: int, last: int, kept_first: int, kept_last: int) -> Take:
    return Take(first=first, last=last, kept_first=kept_first, kept_last=kept_last, why="complete")


# Which take


@pytest.mark.parametrize(
    ("text", "wanted", "reason"),
    [
        ("Try the free. Try the free plan first.", take(1, 3, 4, 8), None),
        ("Try the free plan. Water boils at noon.", take(1, 4, 5, 8), "don't say the same"),
        ("Usually try the free plan. Try the free plan.", take(1, 5, 6, 9), "usually"),
        ("It costs 20 dollars now. It costs dollars now.", take(1, 5, 6, 9), "20"),
        ("Try the free plan. Try the free plan.", take(1, 3, 5, 8), "whole sentences"),
        ("Try the free plan. Try the free plan.", take(1, 4, 1, 8), "replace itself"),
    ],
)
def test_a_take_goes_only_if_nothing_is_lost(
    world: World, text: str, wanted: Take, reason: str | None
) -> None:
    world.model.answers[Takes] = Takes(takes=[wanted])
    chosen, remarks = choose_takes(world.model, words(text), RULES)
    assert chosen == ([] if reason else [wanted])
    assert reason is None or reason in remarks[0]


def test_a_kept_take_is_never_dropped_for_another(world: World) -> None:
    spoken = words("Try the free plan. " * 3)
    world.model.answers[Takes] = Takes(takes=[take(1, 4, 5, 8), take(5, 8, 9, 12)])
    chosen, _ = choose_takes(world.model, spoken, RULES)
    assert len(chosen) == 1


# Where it belongs


def media(seconds: float, name: str = "take") -> Media:
    return Media(
        name=name, path="/absent", checksum=name, seconds=seconds, width=270, height=480, sound=True
    )


def test_a_part_that_was_said_again_later_moves_to_its_place() -> None:
    """Hook, point, ending. Then only the point again, in a second recording."""
    first = words("This is the hook. This is the pont. This is the ending.")
    again = ended(words("This is the point"))
    order = story_order([*first, *again], [take(5, 8, 13, 16)])
    assert [(b.first, b.last) for b in order] == [(1, 4), (5, 8), (13, 16), (9, 12)]
    recordings = [Recording(media(4, "one"), first), Recording(media(2, "two"), again)]
    strips, retimed = cut_into_strips(recordings, order, 30)
    assert [strip.recording for strip in strips] == [0, 1, 0]
    assert strips[0].last_frame == strips[2].first_frame  # nothing is lost or used twice
    assert " ".join(word.text for word in retimed) == (
        "This is the hook. This is the pont. This is the point. This is the ending."
    )
    assert all(one.start <= two.start for one, two in pairwise(retimed))
    assert [(c.first, c.last, c.reason) for c in cuts_for([take(5, 8, 13, 16)], order)] == [
        (5, 8, CutReason.TAKE)
    ]


def test_whole_new_takes_stay_as_they_were_recorded() -> None:
    spoken = words("One two three. Four five six. One two three. Four five six.")
    order = story_order(spoken, [take(1, 3, 7, 9), take(4, 6, 10, 12)])
    assert [block.first for block in order] == [1, 4, 7, 10]


@pytest.mark.slow
def test_three_recordings_become_one_video_and_stay_as_they_were(
    world: World, tmp_path: Path
) -> None:
    said = iter(["The hook is here. The point is weak.", "The point is strong.", ""])

    class Speech:
        def transcribe(self, media: Path) -> Transcript:
            return evenly_timed(next(said))

    world.speech = Speech()
    files = [
        made_up_recording(tmp_path / f"{n}.mp4", seconds=3, size=size)
        for n, size in enumerate(("270x480", "480x270", "300x300"))
    ]
    before = [file.read_bytes() for file in files]
    world.model.answers[Takes] = Takes(takes=[take(5, 8, 9, 12)])
    assert main(["video", "new", *map(str, files), "--name", "three"]) == 0
    made = load_project(world.workspace().local, "three")
    assert [m.name for m in made.recordings] == ["take 1", "take 2"]
    assert [m.name for m in made.media] == ["recording", "take 3"]  # nobody speaks in the third
    assert [word.text for word in made.words[8:]] == ["The", "point", "is", "strong."]
    assert made.latest.cut_words >= {5, 6, 7, 8}
    assert any("complete" in remark for remark in made.latest.changes)
    film = look_at(Path(made.media[0].path))
    assert film.seconds == pytest.approx(6, abs=0.1)
    assert (film.width, film.height, film.sound) == (270, 480, True)
    assert [file.read_bytes() for file in files] == before
    review = (tmp_path / "mac" / "video" / "three" / "v1" / "review.md").read_text()
    assert "2 recordings" in review
    assert "another take is used" in review


@pytest.mark.slow
def test_recordings_without_words_or_sound_are_joined_in_order(
    small: VideoSettings, tmp_path: Path
) -> None:
    loud = made_up_recording(tmp_path / "loud.mp4", seconds=1, size="270x480")
    silent = tmp_path / "silent.mp4"
    run("x", ["-i", str(loud), "-an", "-c:v", "copy", str(silent)], tmp_path)
    recordings = [commands.media_from(file, file.stem) for file in (loud, silent)]
    order = story_order(words("a. b."), [])
    parts = [Recording(m, [Word(text="a.", start=0.2, end=0.5, sure=1)]) for m in recordings]
    strips, _ = cut_into_strips(parts, order, 30)
    put_together(recordings, strips, small, tmp_path / "both.mp4")
    assert look_at(tmp_path / "both.mp4").seconds == pytest.approx(2, abs=0.1)


PEAK = """
import resource, sys
from pathlib import Path
from saket_os.video.commands import media_from
from saket_os.video.settings import load_video_settings
from saket_os.video.takes import Strip, put_together
given = load_video_settings()
frame = given.frame.model_copy(update={"width": 540, "height": 960})
strips = [Strip(0, *map(int, part.split("-"))) for part in sys.argv[3:]]
film = media_from(Path(sys.argv[1]), "film")
put_together([film], strips, given.model_copy(update={"frame": frame}), Path(sys.argv[2]))
print(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
"""


@pytest.mark.slow
def test_a_take_that_moves_to_the_front_needs_no_more_memory(tmp_path: Path) -> None:
    """FFmpeg once kept every raw picture before the moved part: 3 GB for 30 seconds."""
    film = made_up_recording(tmp_path / "film.mp4", seconds=20)

    def peak(name: str, *strips: str) -> int:
        given = [str(film), str(tmp_path / name), *strips]
        done = subprocess.run(
            [sys.executable, "-c", PEAK, *given], capture_output=True, text=True, check=True
        )
        return int(done.stdout)

    in_order = peak("a.mp4", "0-600")
    assert peak("b.mp4", "500-600", "0-500") < 1.3 * in_order


@pytest.mark.slow
def test_parts_in_another_order_keep_every_picture_and_their_sound(
    small: VideoSettings, tmp_path: Path
) -> None:
    """The recording gets brighter by 40 each second, and beeps in every second one."""
    films = []
    for name, sound in (("one", "sine=f=440:r=44100:d=5"), ("two", "")):
        file = tmp_path / f"{name}.mp4"
        light = "color=black:s=270x480:r=30:d=5,format=gray,geq=lum='30+40*floor(T)'"
        beeps = ["-f", "lavfi", "-i", f"{sound},volume='mod(floor(t),2)':eval=frame"]
        run("x", ["-f", "lavfi", "-i", light, *(beeps if sound else []), str(file)], tmp_path)
        films.append(commands.media_from(file, name))
    parts = [(0, 3), (0, 0), (1, 4), (1, 1), (0, 1), (0, 2)]  # which recording, and which second
    strips = [Strip(which, at * 30, at * 30 + 30) for which, at in parts]
    assert [len(together) for together in forward_runs(strips)] == [1, 1, 1, 1, 2]
    put_together(films, strips, small, tmp_path / "film.mp4")
    one = ["-vf", "scale=1:1,format=gray", "-f", "rawvideo", "light.gray"]
    run("x", ["-i", "film.mp4", *one], tmp_path)
    seen = (tmp_path / "light.gray").read_bytes()
    assert len(seen) == 30 * len(parts)
    for number, light in enumerate(seen):
        stored = 30 + 40 * parts[number // 30][1]  # video keeps black as 16 and white as 235
        assert light == pytest.approx((stored - 16) * 255 / 219, abs=8), number
    heard = ["-ac", "1", "-ar", "8000", "-f", "s16le", "sound.raw"]
    run("x", ["-i", "film.mp4", "-vn", *heard], tmp_path)
    sound = array("h", (tmp_path / "sound.raw").read_bytes())
    for number, (which, at) in enumerate(parts):
        middle = sound[number * 8000 + 800 : number * 8000 + 7200]
        assert (max(middle) > 1000) == (which == 0 and at % 2 == 1), number


@pytest.mark.slow
def test_a_recording_with_hundreds_of_pauses_is_joined(
    small: VideoSettings, tmp_path: Path
) -> None:
    """FFmpeg refuses a condition with more than 100 parts in a row."""
    file = tmp_path / "long.mp4"
    run("x", ["-f", "lavfi", "-i", "testsrc=s=54x96:r=30:d=32", str(file)], tmp_path)
    strips = [Strip(0, at, at + 2) for at in range(0, 900, 4)]
    assert len(forward_runs(strips)) == 1
    put_together([commands.media_from(file, "long")], strips, small, tmp_path / "film.mp4")
    assert look_at(tmp_path / "film.mp4").seconds == pytest.approx(450 / 30, abs=0.1)


@pytest.mark.slow
def test_a_cut_off_file_is_refused_and_a_missing_length_is_worked_out(tmp_path: Path) -> None:
    whole = made_up_recording(tmp_path / "whole.mp4", seconds=4, size="270x480")
    run("x", ["-i", "whole.mp4", "-c", "copy", "-movflags", "+faststart", "fast.mp4"], tmp_path)
    content = (tmp_path / "fast.mp4").read_bytes()
    (tmp_path / "half.mp4").write_bytes(content[: len(content) // 2])
    with pytest.raises(OwnerError, match="cut off"):
        look_at(tmp_path / "half.mp4")
    # A screen recording made in a browser doesn't say how long it is.
    vp8 = ["-c:v", "libvpx", "-deadline", "realtime", "-c:a", "libopus"]
    run("x", ["-i", str(whole), *vp8, "-live", "1", "-f", "webm", "live.webm"], tmp_path)
    assert look_at(tmp_path / "live.webm").seconds == pytest.approx(4, abs=0.2)


# How it looks


def test_captions_change_size_and_place_for_one_version_only() -> None:
    made = project("Most people should usually try the free plan first. " * 2)
    smaller = apply(
        made,
        "smaller and higher",
        change(Action.CAPTION_SIZE, amount=70),
        change(Action.CAPTION_PLACE, amount=30),
    )
    asked = as_asked(smaller, SETTINGS)
    assert asked.captions.size < SETTINGS.captions.size
    assert asked.captions.line_characters > SETTINGS.captions.line_characters
    assert asked.captions.center == 0.3
    assert as_asked(made.latest, SETTINGS) == SETTINGS
    line = version_timeline(made, smaller, asked)
    assert len(captions(made, smaller, line, asked)) <= len(
        captions(made, made.latest, line, SETTINGS)
    )


def test_zooms_and_transitions_are_added_replaced_and_removed() -> None:
    made = project("One two three. Four five six. Seven eight nine.")
    new = apply(
        made,
        "x",
        change(Action.ZOOM, first=1, last=3),
        change(Action.ZOOM, first=2, last=4, amount=130),
        change(Action.ZOOM, first=7, last=9),
        change(Action.TRANSITION, first=4, text="fade"),
        change(Action.ZOOM_OFF, first=8, last=8),
    )
    assert [(z.first, z.last, z.scale) for z in new.zooms] == [(2, 4, 1.3)]
    assert new.transitions == {4: Transition.FADE}
    made.versions.append(new)
    back = apply(made, "x", change(Action.TRANSITION, first=4), change(Action.ZOOM_OFF))
    assert (back.zooms, back.transitions) == ([], {})


@pytest.mark.parametrize(
    ("wrong", "reason"),
    [
        (change(Action.CAPTION_SIZE, amount=10), "50 to 160"),
        (change(Action.CAPTION_PLACE, amount=99), "15 to 85"),
        (change(Action.ZOOM, first=1, last=2, amount=300), "150"),
        (change(Action.ZOOM_OFF), "no zoom"),
        (change(Action.TRANSITION, first=2, text="swirl"), "fade, flash"),
        (change(Action.TRANSITION, first=2), "no transition"),
        (change(Action.TRANSITION, first=1, text="fade"), "something before"),
    ],
)
def test_looks_that_are_refused(wrong: Any, reason: str) -> None:
    with pytest.raises(ChangeError, match=reason):
        apply(project("One two three four."), "x", wrong)


def colours(film: Path, seconds: float) -> Image.Image:
    picture = film.with_name("frame.png")
    run(
        "x", ["-ss", f"{seconds:.3f}", "-i", film.name, "-frames:v", "1", picture.name], film.parent
    )
    with Image.open(picture) as image:
        return image.convert("RGB").copy()


@pytest.mark.slow
def test_a_zoom_comes_closer_and_a_transition_goes_through_its_colour(
    small: VideoSettings, tmp_path: Path
) -> None:
    """A white square on grey gets larger during the zoom, and only then."""
    film = tmp_path / "square.mp4"
    square = "color=gray:size=270x480:rate=30:duration=6,drawbox=85:140:100:100:white:fill"
    run("x", ["-f", "lavfi", "-i", square, "-pix_fmt", "yuv420p", str(film)], tmp_path)
    made = project("One two three four five six. " * 3, seconds=6)
    made.media[0] = commands.media_from(film, "recording")
    version = apply(
        made,
        "x",
        change(Action.ZOOM, first=7, last=12, amount=150),
        change(Action.TRANSITION, first=13, text="fade"),
    )
    version.captions = False
    maker = Render(made, version, small, tmp_path / "p")
    maker.make()
    master = tmp_path / "p" / f"v{version.number}" / "master.mp4"

    def white(seconds: float) -> int:
        return sum(1 for p in colours(master, seconds).convert("L").tobytes() if p > 220)

    before, during = white(1), white(2.7)
    assert during == pytest.approx(before * 2.25, rel=0.1)
    cut = maker.line.frame_at(made.words[12].start) / 30
    assert max(colours(master, cut).convert("L").tobytes()) < 40  # black at the cut itself
    assert white(cut + 0.6) == pytest.approx(before, rel=0.1)
    assert "Closer" in review_file(made, version, maker.line, small)


# How long


TALK = "This is the hook now. We do not share it. An example follows here. This is the ending now."


def test_a_length_the_owner_asks_for_leaves_out_whole_sentences(world: World) -> None:
    made = project(TALK)
    now = version_timeline(made, made.latest, SETTINGS).seconds
    wanted = round(now * 0.7)
    world.model.answers[Shorter] = Shorter(cuts=[Moment(first=6, last=10)])
    first = first_version(made, SETTINGS, world.model, world.now(), seconds=wanted)
    assert set(range(6, 11)) <= first.cut_words
    line = version_timeline(made, first, SETTINGS)
    review = review_file(made, first, line, SETTINGS)
    assert '"We do not share it." (it has not)' in review  # allowed, but never silently
    assert length_cuts(world.model, made, made.latest, 60, SETTINGS) == []  # short enough


@pytest.mark.parametrize("cuts", [[(1, 3)], [(1, 19)]])
def test_a_bad_way_to_shorten_is_refused(world: World, cuts: list[tuple[int, int]]) -> None:
    made = project(TALK)
    world.model.answers[Shorter] = Shorter(cuts=[Moment(first=a, last=b) for a, b in cuts])
    with pytest.raises(OwnerError, match="Say what should go"):
        length_cuts(world.model, made, made.latest, 4, SETTINGS)


# To Drive and back


@pytest.mark.slow
def test_a_project_goes_to_drive_and_can_be_edited_on_another_computer(
    world: World, tmp_path: Path
) -> None:
    recording = made_up_recording(tmp_path / "talk.mp4", size="270x480")
    clip = tmp_path / "pic.png"
    Image.new("RGB", (270, 480), "red").save(clip)
    assert main(["video", "new", str(recording), "--name", "talk"]) == 0
    licensed = ["--origin", "licensed", "--credit", "A Person", "--licence", "CC BY 4.0"]
    assert main(["video", "add", "talk", str(clip), *licensed]) == 1  # without its page
    licensed += ["--source-url", "https://example.com/pic"]
    assert main(["video", "add", "talk", str(clip), *licensed]) == 0
    there = load(world.store, "videos/talk/project.json", Project)
    assert there and "pic" in {media.name for media in there.media}  # for a change from elsewhere
    show = change(Action.SHOW_FILE, first=26, last=30, file="pic")
    world.model.answers[Changes] = Changes(changes=[show], cannot_do="")
    assert main(["video", "revise", "talk", "show my picture"]) == 0
    manifest = load(world.store, manifest_path("talk"), Manifest)
    assert manifest and manifest.latest == 2  # a finished version goes there by itself
    assert [entry.number for entry in manifest.versions] == [1, 2]
    assert {source.rights.credit for source in manifest.sources} == {"", "A Person"}
    assert "A Person" in world.store.text("videos/talk/v2/review.md")
    delivered = dict(world.store.files)

    # Another computer: nothing local, and the recording isn't there either.
    world.local = tmp_path / "cloud"
    recording.unlink()
    smaller = change(Action.CAPTION_SIZE, amount=70)
    world.model.answers[Changes] = Changes(changes=[smaller], cannot_do="")
    steps: list[str] = []

    def counted(step: str, *others: Any) -> None:
        steps.append(step)
        run(step, *others)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("saket_os.video.render.run", counted)
        assert main(["video", "revise", "talk", "make the captions smaller"]) == 0
    assert "cutting the recording" not in steps  # the master came back from Drive
    manifest = load(world.store, manifest_path("talk"), Manifest)
    assert manifest and manifest.latest == 3
    assert manifest.versions[2].files["master.mp4"].path == "v2/master.mp4"  # not copied twice
    changed = {name for name, content in delivered.items() if world.store.files[name] != content}
    talk = {"videos/talk/project.json", "videos/talk/manifest.json"}
    assert changed == {*talk, "feedback.json"}

    # The first computer catches up, and a version that is in Drive isn't made over.
    world.local = tmp_path / "mac"
    assert opened(world.workspace(), "talk").latest.number == 3
    assert main(["video", "list"]) == 0
    assert main(["video", "show", "talk", "--version", "3"]) == 0
    assert main(["video", "render", "talk"]) == 0
    assert opened(world.workspace(), "talk").latest.number == 4


@pytest.mark.slow
def test_two_computers_with_different_edits_are_noticed(world: World, tmp_path: Path) -> None:
    recording = made_up_recording(tmp_path / "talk.mp4", size="270x480")
    assert main(["video", "new", str(recording), "--name", "talk", "--plain"]) == 0
    workspace = world.workspace()
    theirs, mine = opened(workspace, "talk"), opened(workspace, "talk")
    for made, note in ((theirs, "a"), (mine, "b")):
        again = made.latest.model_copy(update={"request": note})
        commands._numbered(made, again, made.latest, note, world.now())
        world.pass_time(minutes=1)
    world.store.write("videos/talk/project.json", theirs.model_dump_json().encode())
    commands.save_project(workspace.local, mine)
    assert main(["video", "revise", "talk", "turn captions off"]) == 1
    assert main(["video", "new", str(recording), "--name", "talk"]) == 1


@pytest.mark.slow
def test_recordings_from_the_inbox_are_named_marked_and_not_copied_again(
    world: World, tmp_path: Path
) -> None:
    world.inbox = LocalInbox(tmp_path / "inbox")
    workspace = world.workspace()
    recording = made_up_recording(tmp_path / "talk.mp4", size="270x480")
    handled, _ = add_file(workspace, recording)
    assert main(["video", "new", "talk.mp4", "--name", "talk", "--seconds", "6"]) == 0
    assert not [name for name in world.store.files if "/originals/" in name]
    manifest = load(world.store, manifest_path("talk"), Manifest)
    assert manifest and manifest.sources[0].where == handled.id
    assert "talk" in world.store.text("inbox/handled.json")
    assert main(["video", "new", "absent.mov", "--name", "other"]) == 1
    assert main(["video", "new", str(tmp_path / "absent.mov"), "--name", "other"]) == 1


def test_a_project_without_a_finished_version_is_not_delivered(world: World) -> None:
    workspace = world.workspace()
    made = project("One two three.")
    made.media = made.media[:1]
    made.media[0].inbox = "inbox-1"
    commands.save_project(workspace.local, made)
    assert main(["video", "deliver", "p"]) == 1
    note_approvals(workspace, "p")  # no manifest, so there is nothing to note


def test_a_shown_dropped_take_can_come_back() -> None:
    made = project("Try the plan. Try the plan now.")
    made.latest.cuts = [Cut(first=1, last=3, reason=CutReason.TAKE)]
    assert apply(made, "use the first take", change(Action.RESTORE, first=1, last=3)).cuts == []
    assert isinstance(made.latest, Version)
    assert Visuals(cards=[], zooms=[], cover_title="").zooms == []
