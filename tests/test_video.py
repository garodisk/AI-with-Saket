"""Video editing: the rules in plain tests, and small real videos made and read with FFmpeg."""

import re
import subprocess
import sys
from itertools import pairwise
from pathlib import Path
from typing import Any

import imageio_ffmpeg
import pytest
from PIL import Image

from saket_os.cli import main
from saket_os.errors import OwnerError
from saket_os.inbox import commands as inbox_commands
from saket_os.inbox.folder import file_checksum
from saket_os.made_up.media import made_up_recording
from saket_os.speech import Word, evenly_timed
from saket_os.video import commands
from saket_os.video.answers import (
    Action,
    Aside,
    Asides,
    CardIdea,
    Change,
    Changes,
    LatinWord,
    LatinWords,
    Visuals,
)
from saket_os.video.changes import ChangeError, ask_for_changes, changed
from saket_os.video.commands import media_from, new_project
from saket_os.video.draw import Drawing
from saket_os.video.ffmpeg import look_at, run, sound_of
from saket_os.video.plan import (
    LINES,
    aside_cuts,
    caption_words,
    filler_cuts,
    first_version,
    repeat_cuts,
    version_timeline,
)
from saket_os.video.project import (
    Card,
    Cut,
    CutReason,
    Media,
    Place,
    Project,
    Template,
    Version,
    checked_path,
    load_project,
)
from saket_os.video.render import Render, review_file
from saket_os.video.settings import VideoSettings, load_video_settings
from saket_os.video.timing import captions, subtitle_time, subtitles, timeline
from tests.world import World

SETTINGS = load_video_settings()
RULES = SETTINGS.cut


@pytest.fixture
def small() -> VideoSettings:
    """A quarter of the size, so that real renders take a second."""
    frame = SETTINGS.frame.model_copy(update={"width": 270, "height": 480})
    return SETTINGS.model_copy(update={"frame": frame})


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(local=tmp_path)


def words(text: str) -> list[Word]:
    return evenly_timed(text).words


def project(text: str, seconds: float = 0) -> Project:
    spoken = words(text)
    source = Media(
        name="recording",
        path="/absent",
        checksum="x",
        seconds=seconds or len(spoken) * 0.3 + 1,
        width=1080,
        height=1920,
    )
    return Project(
        name="p",
        source="recording",
        language="en",
        media=[source, source.model_copy(update={"name": "demo", "checksum": "y", "seconds": 5})],
        words=spoken,
        captions=[word.text for word in spoken],
        versions=[Version(number=1, made=World().now())],
    )


def change(action: Action, **fields: Any) -> Change:
    empty = {
        "first": 0,
        "last": 0,
        "text": "",
        "file": "",
        "from_second": 0,
        "picture": "",
        "place": Place.FULL,
        "template": Template.POINTS,
        "lines": [],
        "amount": 0,
    }
    return Change.model_validate({"action": action} | empty | fields)


def apply(project: Project, request: str, *changes: Change) -> Version:
    return changed(project, project.latest, changes, request, SETTINGS)


# What may be cut


def test_fillers_and_exact_repeats_go_and_emphasis_stays() -> None:
    spoken = words("Umm, the best way the best way is very very simple, thoda thoda uh")
    fillers = filler_cuts(spoken, RULES)
    assert [(cut.first, cut.last) for cut in fillers] == [(1, 1), (14, 14)]
    repeats = repeat_cuts(spoken, {1, 14})
    assert [(cut.first, cut.last, cut.reason) for cut in repeats] == [(2, 4, CutReason.REPEAT)]


@pytest.mark.parametrize(
    ("aside", "allowed"),
    [
        ((4, 8), True),  # a whole sentence
        ((5, 8), False),  # a part of one
        ((9, 13), False),  # it has "unless"
        ((14, 18), False),  # it has a number
        ((90, 99), False),
    ],
)
def test_an_automatic_cut_keeps_whole_sentences_and_words_that_matter(
    aside: tuple[int, int], allowed: bool
) -> None:
    world = World()
    spoken = words(
        "This is good. Wait let me start again. Unless you share client files. "
        "It costs 20 dollars monthly. " + "One more plain sentence follows here. " * 3
    )
    world.model.answers[Asides] = Asides(asides=[Aside(first=aside[0], last=aside[1])])
    cuts = aside_cuts(world.model, spoken, set(), RULES)
    assert [(cut.first, cut.last) for cut in cuts] == ([aside] if allowed else [])


def test_automatic_cuts_stop_at_the_share_in_the_settings() -> None:
    world = World()
    takes = project("The best way to start is the best way to start is free.")
    first = first_version(takes, SETTINGS, None, world.now())
    assert first.cuts == []  # six of thirteen words are more than the share
    assert "too much would be cut" in first.changes[0]
    spoken = words("Wait let me start again. Fine now.")
    world.model.answers[Asides] = Asides(asides=[Aside(first=1, last=5)])
    assert aside_cuts(world.model, spoken, set(), RULES) == []


def test_every_protected_word_survives_a_model_that_wants_to_cut_everything(world: World) -> None:
    talk = evenly_timed(
        "Umm most people should usually try the free plan first, unless they handle client files. "
        "Hmm you can not share it. लेकिन यह सिर्फ 2 लोगों के लिए है। वह सही नहीं। It takes twenty."
    )
    ends = [n for n, word in enumerate(talk.words, 1) if word.text[-1] in ".।"]
    starts = [1, *(n + 1 for n in ends)]
    world.model.answers[Asides] = Asides(
        asides=[Aside(first=a, last=b) for a, b in zip(starts, ends, strict=False)]
    )
    spelled = [word.text for word in talk.words]
    made = project("x").model_copy(update={"words": talk.words, "captions": spelled})
    first = first_version(made, SETTINGS, world.model, world.now())
    kept = " ".join(w.text for n, w in enumerate(talk.words, 1) if n not in first.cut_words)
    for word in ("most", "usually", "unless", "not", "लेकिन", "सिर्फ", "2", "नहीं", "twenty"):
        assert word in kept
    assert "Umm" not in kept


# Timing


def test_pauses_are_shortened_and_cut_words_leave_whole_frames() -> None:
    spoken = [
        Word(text="One", start=1.0, end=1.5, sure=1),
        Word(text="two", start=1.6, end=2.0, sure=1),
        Word(text="three", start=5.0, end=5.5, sure=1),
        Word(text="four", start=5.5, end=6.0, sure=1),
    ]
    whole = timeline(spoken, set(), 8, RULES, 30)
    assert [(p.first_frame, p.last_frame) for p in whole.pieces] == [(26, 65), (145, 189)]
    without = timeline(spoken, {3}, 8, RULES, 30)
    assert without.pieces[1].first_frame == 165  # not one frame of "three" is left
    assert without.frame_at(5.2) == without.frame_at(5.5) == without.pieces[0].frames
    assert timeline([], set(), 2, RULES, 30).frames == 60


def test_captions_have_two_lines_no_lonely_words_and_never_overlap() -> None:
    made = project(
        "Most people should usually try the free plan first unless they handle client files. "
        "It works. Incomprehensibilities everywhere internationally."
    )
    line = version_timeline(made, made.latest, SETTINGS)
    shown = captions(made, made.latest, line, SETTINGS)
    assert " ".join(c.text for c in shown) == " ".join(w.text for w in made.words)
    assert "It works." in [c.text for c in shown]
    assert min(len(c.words) for c in shown[:3]) > 1
    for one, two in pairwise(shown):
        assert one.last_frame <= two.first_frame
    text = subtitles(shown, 30)
    assert text.startswith("1\n00:00:00,000 --> ")
    assert subtitle_time(30 * 3661 + 15, 30) == "01:01:01,500"


# Captions in Latin letters


def latin(*pairs: tuple[int, str]) -> LatinWords:
    return LatinWords(words=[LatinWord(number=n, text=text) for n, text in pairs])


def test_hindi_is_written_in_latin_letters_word_for_word(world: World) -> None:
    spoken = words("मेरा वीडियो तैयार है, लेकिन caption 25 गलत है।")
    good = latin(
        *enumerate(["mera", "video", "taiyaar", "hai", "lekin"], start=1), (8, "galat"), (9, "hai")
    )
    world.model.answers[LatinWords] = good
    written = caption_words(spoken, {"caption": "Caption"}, world.model)
    assert " ".join(written) == "mera video taiyaar hai, lekin Caption 25 galat hai."


@pytest.mark.parametrize(
    "bad",
    [
        latin((1, "mera")),  # one is missing
        latin((1, "mera"), (2, "video hai")),  # two words for one
        latin((1, "मेरा"), (2, "20vi")),  # not Latin
        latin((1, "mera"), (2, "25vi")),  # a changed number
    ],
)
def test_captions_that_do_not_match_the_words_are_refused(world: World, bad: LatinWords) -> None:
    world.model.answers[LatinWords] = bad
    with pytest.raises(OwnerError, match="didn't match"):
        caption_words(words("मेरा २०वीं"), {}, world.model)


def test_hindi_without_a_model_is_explained() -> None:
    assert caption_words(words("२० minutes"), {}, None) == ["20", "minutes"]
    assert caption_words(words("Only English claud, here."), {"claud": "Claude"}, None)[2] == (
        "Claude,"
    )
    with pytest.raises(OwnerError, match="--plain"):
        caption_words(words("मेरा"), {}, None)


# Cards


def test_a_card_may_only_say_figures_that_were_said(world: World) -> None:
    text = "The paid plan costs 20 dollars a month and most people never need it at all."

    def idea(title: str) -> CardIdea:
        return CardIdea(first=1, last=16, template=Template.NUMBER, title=title, lines=["a month"])

    made = project(text)
    for title, wanted in (("$20", 1), ("$25", 0)):
        world.model.answers[Visuals] = Visuals(
            cards=[idea(title)], zooms=[], cover_title="Save 90% now"
        )
        first = first_version(made, SETTINGS, world.model, world.now())
        assert len(first.inserts) == wanted
        assert first.cover_title == ""  # nobody said 90%


@pytest.mark.parametrize("template", list(Template))
@pytest.mark.parametrize("place", list(Place))
def test_every_card_slides_in_and_then_stays_still(
    small: VideoSettings, template: Template, place: Place
) -> None:
    lines = ["Free: ₹0 a month", "Paid: for client files"]
    card = Card(template=template, title="Which one", lines=lines[: LINES[template][1]])
    drawing = Drawing(small)
    shown = list(drawing.card(card, place, 120))
    assert sum(frames for frames, _ in shown) == 120
    assert shown[-1][0] > 30  # time to read it
    first, last = shown[0][1], shown[-1][1]
    assert last.size == drawing.place(place)[2:]
    assert first.tobytes() != last.tobytes()
    without_fonts = small.look.model_copy(update={"fonts": ()})
    simple = Drawing(small.model_copy(update={"look": without_fonts}))
    assert simple.text("₹20 – 😀 ok") == "Rs 20 -  ok"  # noqa: RUF001


# Changes in plain words


def test_a_change_alters_only_what_it_names() -> None:
    made = project("One two three four five six seven eight. " * 2)
    made.latest.cuts = [Cut(first=2, last=5, reason=CutReason.ASIDE)]
    new = apply(
        made,
        "keep three, show demo on the second sentence",
        change(Action.RESTORE, first=3, last=3),
        change(Action.SHOW_FILE, first=9, last=12, file="demo"),
    )
    assert sorted(new.cut_words) == [2, 4, 5]
    assert [(i.id, i.media, i.first, i.last) for i in new.inserts] == [("p1", "demo", 9, 12)]
    assert made.latest.cut_words == {2, 3, 4, 5}
    assert made.latest.inserts == []
    same = {"cuts", "inserts", "changes"}
    assert new.model_dump(exclude=same) == made.latest.model_dump(exclude=same)

    made.versions.append(new)
    replaced = apply(
        made, "use a card", change(Action.SHOW_CARD, picture="p1", text="Why", lines=["Because"])
    )
    assert [(i.id, i.media, i.first) for i in replaced.inserts] == [("p1", None, 9)]
    assert apply(made, "x", change(Action.REMOVE_PICTURE, picture="p1")).inserts == []


@pytest.mark.parametrize(
    ("request_", "wrong", "reason"),
    [
        ("tighten it", change(Action.CUT, first=1, last=3), "usually"),
        ("usually is too much", change(Action.CUT, first=2, last=2), "quote it"),
        ("keep 'usually', cut the end", change(Action.CUT, first=2, last=2), "quote it"),
        (
            "cut the end but don\u2019t cut “usually”",
            change(Action.CUT, first=2, last=2),
            "quote it",
        ),
        ("fix it", change(Action.SPELL, first=2, text="rarely"), "change the meaning"),
        ("fix it", change(Action.SPELL, first=1, text="20"), "change the meaning"),
        ("fix it", change(Action.SPELL, first=1, text="Some people"), "one word"),
        ("cover", change(Action.COVER_TITLE, text="Save 90%"), "90"),
        ("cut it all", change(Action.CUT, first=1, last=99), "don't exist"),
        ("show it", change(Action.SHOW_FILE, first=1, last=2, file="nope"), "isn't in the project"),
        (
            "from there",
            change(Action.SHOW_FILE, first=1, last=2, file="demo", from_second=9),
            "shorter",
        ),
        ("remove", change(Action.REMOVE_PICTURE, picture="p9"), "no picture"),
        ("spell", change(Action.SPELL, first=1, text="नहीं"), "Latin"),
        ("card", change(Action.SHOW_CARD, first=1, last=4, text="99%", lines=["x"]), "99"),
        ("card", change(Action.SHOW_CARD, first=1, last=4, text="A", lines=[]), "lines"),
    ],
)
def test_changes_that_are_refused(request_: str, wrong: Change, reason: str) -> None:
    made = project("People usually start free and then they pay later on.")
    with pytest.raises(ChangeError, match=reason):
        apply(made, request_, wrong)


def test_a_protected_word_goes_only_if_the_owner_names_it() -> None:
    made = project("People usually start free and then they pay later on.")
    for request in ("cut 'usually'", "keep 'free' but remove the word “usually”"):
        assert apply(made, request, change(Action.CUT, first=2, last=2)).cut_words == {2}
    spelled = apply(made, "write rarely", change(Action.SPELL, first=2, text="rarely"))
    assert spelled.changes == ['"usually" is written "rarely"']


def test_two_pictures_cannot_be_on_screen_at_once() -> None:
    made = project("One two three four five six seven eight.")
    one = change(Action.SHOW_FILE, first=1, last=4, file="demo")
    with pytest.raises(ChangeError, match="on screen then"):
        apply(made, "show demo twice", one, one.model_copy(update={"first": 3, "last": 6}))


def test_an_impossible_request_changes_nothing(world: World) -> None:
    made = project("One two three.")
    world.model.answers[Changes] = Changes(changes=[], cannot_do="There is no music")
    with pytest.raises(OwnerError, match="another way"):
        ask_for_changes(world.model, made, made.latest, "add music", SETTINGS)


# Real files, small


def ffmpeg(*arguments: str) -> str:
    tool = imageio_ffmpeg.get_ffmpeg_exe()
    done = subprocess.run([tool, "-hide_banner", *arguments], capture_output=True, text=True)
    return done.stderr


@pytest.mark.slow
def test_sound_and_picture_stay_together_across_cuts(
    world: World, small: VideoSettings, tmp_path: Path
) -> None:
    """White picture and tone at the same moments. After many cuts they must still agree."""
    recording = tmp_path / "flash.mp4"
    flashes = "between(t,2,2.2)+between(t,11,11.2)"
    run(
        "making a test recording",
        [
            *("-f", "lavfi", "-i", "color=black:size=270x480:rate=30:duration=13"),
            *("-f", "lavfi", "-i", "color=white:size=270x480:rate=30:duration=13"),
            *("-f", "lavfi", "-i", "sine=frequency=440:duration=13"),
            "-filter_complex",
            f"[0][1]overlay=enable='{flashes}'[v];[2]volume=0:enable='not({flashes})'[a]",
            *("-map", "[v]", "-map", "[a]", "-pix_fmt", "yuv420p", str(recording)),
        ],
        tmp_path,
    )
    made = project("word " * 40, seconds=13)
    made.media[0] = media_from(recording, "recording")
    made.latest.captions = False
    # Cut every third word, except near the flashes.
    made.latest.cuts = [Cut(first=n, last=n, reason=CutReason.ASKED) for n in range(10, 35, 3)]
    maker = Render(made, made.latest, small, tmp_path / "p")
    maker.make()
    result = str(tmp_path / "p" / "v1" / "captioned.mp4")
    seen = re.findall(
        r"black_(?:start|end):([\d.]+)",
        ffmpeg("-i", result, "-vf", "blackdetect=d=0.1", "-f", "null", "-"),
    )
    heard = re.findall(
        r"silence_(?:start|end): ([\d.]+)",
        ffmpeg("-i", result, "-af", "silencedetect=noise=-40dB:d=0.1", "-f", "null", "-"),
    )
    expected = [maker.line.frame_at(t) / 30 for t in (2, 2.2, 11, 11.2)]
    pictures, sounds = [float(t) for t in seen[1:5]], [float(t) for t in heard[1:5]]
    assert pictures == pytest.approx(expected, abs=0.04)
    assert sounds == pytest.approx(expected, abs=0.05)


@pytest.mark.slow
def test_a_first_cut_makes_every_file_and_leaves_the_original_alone(
    world: World, small: VideoSettings, tmp_path: Path
) -> None:
    source = media_from(made_up_recording(tmp_path / "talk.mp4", size="480x270"), "recording")
    before = Path(source.path).read_bytes()
    workspace = world.workspace()
    made = new_project(workspace, source, "talk", small)
    commands.render(workspace, made, made.latest, small)
    folder = tmp_path / "video" / "talk" / "v1"
    assert {path.name for path in folder.iterdir()} == {
        "captioned.mp4",
        "master.mp4",
        "captions.srt",
        "transcript.txt",
        "cover.jpg",
        "sheet.jpg",
        "edits.csv",
        "review.md",
    }
    about = look_at(folder / "captioned.mp4")
    assert (about.width, about.height, about.sound) == (270, 480, True)
    assert made.latest.rendered
    assert about.seconds == pytest.approx(made.latest.rendered.seconds, abs=0.05)
    assert '"Umm" (filler)' in (folder / "review.md").read_text()
    assert "unless" in (folder / "transcript.txt").read_text()
    assert (folder / "captioned.mp4").read_bytes() != (folder / "master.mp4").read_bytes()
    with Image.open(folder / "cover.jpg") as cover:
        assert cover.size == (270, 480)
    assert Path(source.path).read_bytes() == before
    assert load_project(workspace.local, "talk") == made
    assert not [p for p in (tmp_path / "video" / "talk").iterdir() if p.name.startswith(".")]


@pytest.mark.slow
def test_a_new_version_keeps_the_old_one_and_reuses_what_it_can(
    world: World, small: VideoSettings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for module in (commands, inbox_commands, sys.modules["saket_os.drafts.commands"]):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: world.workspace())
    monkeypatch.setattr(commands, "load_video_settings", lambda: small)
    steps: list[str] = []

    def counted(step: str, *others: Any) -> None:
        steps.append(step)
        run(step, *others)

    monkeypatch.setattr("saket_os.video.render.run", counted)
    recording = made_up_recording(tmp_path / "talk.mp4", size="270x480")
    picture = tmp_path / "wide.png"
    Image.new("RGB", (400, 100), "red").save(picture)
    clip = made_up_recording(tmp_path / "demo.mp4", seconds=1, size="270x480")
    assert main(["video", "new", str(recording), "--name", "talk"]) == 0
    assert main(["video", "new", str(recording), "--name", "talk"]) == 1
    for file in (picture, clip, clip):
        assert main(["video", "add", "talk", str(file)]) == 0
    folder = tmp_path / "video" / "talk"
    first = (folder / "v1" / "captioned.mp4").read_bytes()

    world.model.answers[Changes] = Changes(
        changes=[
            change(Action.SHOW_FILE, picture="p1", file="wide", place=Place.UPPER),
            change(Action.SHOW_FILE, first=26, last=30, file="demo"),
        ],
        cannot_do="",
    )
    assert main(["video", "revise", "talk", "show my picture and demo"]) == 0
    red = folder / "red.png"
    run("a", ["-ss", "1", "-i", "v2/master.mp4", "-frames:v", "1", "red.png"], folder)
    with Image.open(red) as image:
        middle = image.convert("RGB").crop((134, 134, 135, 135)).tobytes()
        assert middle[0] > 200 and max(middle[1:]) < 60

    del world.model.answers[Changes]
    steps.clear()
    assert main(["video", "revise", "talk", "turn captions off"]) == 0
    assert "cutting the recording" not in steps  # version 2's master was used again
    assert (folder / "v1" / "captioned.mp4").read_bytes() == first
    assert main(["video", "show", "talk", "--version", "2"]) == 0
    assert main(["video", "list"]) == 0
    assert main(["video", "show", "absent"]) == 1

    kept = picture.read_bytes()
    picture.write_bytes(b"changed")
    assert main(["video", "render", "talk"]) == 1  # though the master could be used again
    picture.write_bytes(kept)
    recording.write_bytes(b"changed")
    assert main(["video", "render", "talk"]) == 1


def test_an_original_that_moved_or_changed_is_noticed(tmp_path: Path) -> None:
    file = tmp_path / "a.png"
    Image.new("RGB", (10, 10)).save(file)
    media = media_from(file, "a")
    assert media.seconds == 0
    file.write_bytes(b"other")
    with pytest.raises(OwnerError, match="has changed"):
        checked_path(media)
    file.unlink()
    with pytest.raises(OwnerError, match="isn't where it was"):
        checked_path(media)
    (tmp_path / "b.mov").write_text("not a video")
    with pytest.raises(OwnerError, match="no picture"):
        media_from(tmp_path / "b.mov", "b")


@pytest.mark.slow
def test_a_turned_phone_is_recognized_and_hdr_becomes_normal(
    small: VideoSettings, tmp_path: Path
) -> None:
    flat = made_up_recording(tmp_path / "flat.mp4", seconds=1, size="480x270")
    turn = ["-display_rotation", "90", "-i", str(flat), "-c", "copy", "turned.mov"]
    run("turning a recording", turn, tmp_path)
    turned = look_at(tmp_path / "turned.mov")
    assert (turned.width, turned.height, turned.hdr) == (270, 480, False)
    normal = "zscale=tin=bt709:pin=bt709:min=bt709:rin=tv"
    hdr = f"{normal}:t=arib-std-b67:p=bt2020:m=bt2020nc:npl=203,format=yuv420p10le"
    tags = ["-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc"]
    run("making HDR", ["-i", str(flat), "-vf", hdr, "-c:v", "libx265", *tags, "hdr.mov"], tmp_path)
    colours = []
    for file in ("flat.mp4", "hdr.mov"):
        made = project("word", seconds=1)
        made.media[0] = media_from(tmp_path / file, "recording")
        assert made.media[0].hdr == (file == "hdr.mov")
        made.latest.cover_title = "Word"
        Render(made, made.latest, small, tmp_path / file.split(".")[0]).make()
        with Image.open(tmp_path / file.split(".")[0] / "v1" / "sheet.jpg") as sheet:
            only = sheet.convert("RGB").crop((0, 0, 216, 384))  # the rest is empty
            colours.append(only.resize((6, 6)).tobytes())
    apart = [abs(one - other) for one, other in zip(*colours, strict=True)]
    assert sum(apart) / len(apart) < 20  # the same picture, neither darker nor paler


@pytest.mark.slow
def test_a_clip_from_the_inbox_becomes_a_video(
    world: World, small: VideoSettings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for module in (commands, inbox_commands):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: world.workspace())
    monkeypatch.setattr(commands, "load_video_settings", lambda: small)
    assert main(["inbox", "run"]) == 0
    clip = next(
        name
        for name in re.findall(r"inbox-[\d-]+-[0-9a-f]{8}", world.store.text("inbox/handled.json"))
        if "demo.mov" in world.store.text("inbox/handled.json").split(name)[1][:200]
    )
    copy = tmp_path / "media" / f"{clip}.mov"
    made_up_recording(copy)  # the made-up inbox has no real video in it
    assert main(["video", "new", clip, "--plain"]) == 0
    assert "in_video" in world.store.text("inbox/handled.json")
    assert not any(request.output is Visuals for request in world.model.asked)


@pytest.mark.slow
def test_without_words_the_whole_recording_is_kept(
    world: World, small: VideoSettings, tmp_path: Path
) -> None:
    silent = tmp_path / "silent.mp4"
    picture = "testsrc2=size=270x480:rate=30:duration=2"
    run("x", ["-f", "lavfi", "-i", picture, "-pix_fmt", "yuv420p", str(silent)], tmp_path)
    workspace = world.workspace()
    made = new_project(workspace, media_from(silent, "recording"), "silent", small)
    commands.render(workspace, made, made.latest, small)
    assert look_at(tmp_path / "video" / "silent" / "v1" / "captioned.mp4").sound
    assert made.latest.rendered and made.latest.rendered.seconds == 2


@pytest.mark.slow
def test_sound_that_starts_late_keeps_its_time(tmp_path: Path) -> None:
    late = tmp_path / "late.mkv"
    picture, tone = "color=black:size=64x64:rate=30:duration=3", "sine=duration=1"
    inputs = ["-f", "lavfi", "-i", picture, "-itsoffset", "2", "-f", "lavfi", "-i", tone]
    run("x", [*inputs, "-map", "0", "-map", "1", str(late)], tmp_path)
    sound_of(late, tmp_path / "sound.wav")
    quiet = ffmpeg(
        "-i", str(tmp_path / "sound.wav"), "-af", "silencedetect=d=0.5", "-f", "null", "-"
    )
    found = re.search(r"silence_end: ([\d.]+)", quiet)
    assert found and float(found[1]) == pytest.approx(2, abs=0.05)


@pytest.mark.slow
def test_a_step_that_fails_leaves_its_reason_in_the_project(
    small: VideoSettings, tmp_path: Path
) -> None:
    made = project("word", seconds=1)
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"no video")
    made.media[0] = made.media[0].model_copy(
        update={"path": str(broken), "checksum": file_checksum(broken)}
    )
    with pytest.raises(OwnerError, match=r"ffmpeg-error\.txt"):
        Render(made, made.latest, small, tmp_path / "p").make()
    assert (tmp_path / "p" / "ffmpeg-error.txt").read_text()


def test_the_review_names_silence_that_was_removed() -> None:
    made = project("One two.", seconds=20)
    made.words[1] = made.words[1].model_copy(update={"start": 12.0, "end": 12.5})
    line = version_timeline(made, made.latest, SETTINGS)
    review = review_file(made, made.latest, line, SETTINGS)
    assert "0:00 to 0:11 of the recording: no words" in review
    assert "0:12 to 0:20 of the recording: no words" in review


def test_the_review_does_not_call_a_dropped_take_silent() -> None:
    made = project("one two three four five six", seconds=20)
    times = [(0, 0.4), (1.2, 1.6), (2.4, 2.8), (3.6, 4), (6, 6.4), (6.5, 6.9)]
    for number, (start, end) in enumerate(times):
        made.words[number] = made.words[number].model_copy(update={"start": start, "end": end})
    made.latest.cuts = [Cut(first=1, last=4, reason=CutReason.TAKE)]
    review = review_file(made, made.latest, version_timeline(made, made.latest, SETTINGS), SETTINGS)
    assert "0:00 to" not in review  # its short pauses aren't a missed sentence
    assert "0:04 to 0:05 of the recording: no words" in review


def test_an_offline_run_does_not_caption_a_real_recording(tmp_path: Path) -> None:
    assert main(["video", "new", str(tmp_path / "talk.mov")]) == 1


@pytest.mark.parametrize(
    ("wrong", "reason"),
    [
        ({"number": 1}, "same number"),
        ({"inserts": [("demo", 1, 3, 0), ("demo", 3, 4, 0)]}, "at once"),
        ({"inserts": [("demo", 1, 3, 5)]}, "after its end"),
        ({"inserts": [("absent", 1, 3, 0)]}, "wasn't added"),
        ({"inserts": [("demo", 1, 99, 0)]}, "doesn't exist"),
    ],
)
def test_a_wrong_edit_by_hand_is_explained(wrong: dict[str, Any], reason: str) -> None:
    made = project("One two three four.").model_dump()
    version = made["versions"][0] | {"number": 2} | wrong
    version["inserts"] = [
        {"id": f"p{n}", "media": m, "first": a, "last": b, "media_from": f, "place": "full"}
        for n, (m, a, b, f) in enumerate(version["inserts"])
    ]
    with pytest.raises(ValueError, match=reason):
        Project.model_validate(made | {"versions": [*made["versions"], version]})
    with pytest.raises(ValueError, match="lines"):
        Card(template=Template.NUMBER, title="20", lines=[])


def test_a_project_that_does_not_fit_together_is_refused() -> None:
    with pytest.raises(ValueError, match="one caption"):
        Project(name="p", source="r", language="", media=[], words=words("a"), captions=[])
