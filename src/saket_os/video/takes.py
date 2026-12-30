"""Several recordings, or one with repeats, become one story with the best take of each part.

A model says which take is better. Code decides if the other one may go, and puts a part that was
recorded later where it belongs. Nothing is lost: a dropped take stays in the project, as a cut
that can be undone.
"""

import tempfile
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from saket_os.asking import ask, instructions
from saket_os.evidence import as_material
from saket_os.providers import Provider, Request
from saket_os.speech import Word
from saket_os.video.answers import Take, Takes
from saket_os.video.ffmpeg import SOUND_RATE, in_any, run, whole_frame
from saket_os.video.plan import bare, protected_in
from saket_os.video.project import Cut, CutReason, Media, Span, checked_path
from saket_os.video.settings import CutRules, VideoSettings
from saket_os.video.timing import SENTENCE_END, sentences

SIDES, SAMPLE_BYTES = 2, 2  # stereo, 16 bits


@dataclass(frozen=True)
class Recording:
    media: Media
    words: list[Word]


@dataclass(frozen=True)
class Strip:
    """A part of one recording, in whole frames."""

    recording: int  # counted from 0
    first_frame: int
    last_frame: int  # not included


def ended(words: Sequence[Word]) -> list[Word]:
    """A recording ends its last sentence, so that no sentence runs on into the next one."""
    if not words or SENTENCE_END.search(words[-1].text):
        return list(words)
    return [*words[:-1], words[-1].model_copy(update={"text": f"{words[-1].text}."})]


# Which take


def take_problem(take: Take, words: Sequence[Word], rules: CutRules) -> str | None:
    """Why the dropped take must stay."""
    starts, ends = map(set, zip(*sentences(words), strict=True))
    for first, last in ((take.first, take.last), (take.kept_first, take.kept_last)):
        if first not in starts or last not in ends or first > last:
            return "both must be made of whole sentences"
    if take.first <= take.kept_last and take.kept_first <= take.last:
        return "a take can't replace itself"

    def said(first: int, last: int) -> set[str]:
        fillers = rules.fillers
        return {word for w in words[first - 1 : last] if (word := bare(w.text)) not in fillers}

    dropped, kept = said(take.first, take.last), said(take.kept_first, take.kept_last)
    if len(dropped & kept) < rules.take_likeness * len(dropped):
        return "they don't say the same"
    only = [
        w for w in protected_in(words, range(take.first, take.last + 1), rules) if w not in kept
    ]
    return f"only the other one says {only}" if only else None


def clashes(takes: Sequence[Take]) -> list[str]:
    """A kept take can't be dropped too, and nothing can be dropped twice."""
    spans = sorted({(t.kept_first, t.kept_last) for t in takes})
    spans = sorted([*spans, *((t.first, t.last) for t in takes)])
    return [
        f"Words {two[0]} to {one[1]} are in two takes"
        for one, two in pairwise(spans)
        if two[0] <= one[1]
    ]


def choose_takes(
    provider: Provider, words: Sequence[Word], rules: CutRules
) -> tuple[list[Take], list[str]]:
    """The takes to drop, and what the owner should know about the ones that stayed."""

    def problems(answer: Takes) -> list[str]:
        wrong = [(t, take_problem(t, words, rules)) for t in answer.takes]
        return [f"Take {t.first} to {t.last}: {why}" for t, why in wrong if why] + clashes(
            answer.takes
        )

    material = [
        {
            "first": first,
            "last": last,
            "words": " ".join(word.text for word in words[first - 1 : last]),
            "clearly_heard": round(sum(w.sure for w in words[first - 1 : last]) / size, 2),
        }
        for first, last in sentences(words)
        if (size := last - first + 1)
    ]
    request = Request(instructions("video_takes"), Takes, as_material(sentences=material))
    answer = ask(provider, request, problems).data
    chosen: list[Take] = []
    remarks = []
    for take in answer.takes:
        said = " ".join(word.text for word in words[max(take.first, 1) - 1 : take.last])
        if why := take_problem(take, words, rules):
            remarks.append(f'kept both takes of "{said}": {why}')
        elif not clashes([*chosen, take]):
            chosen.append(take)
            better = " ".join(word.text for word in words[take.kept_first - 1 : take.kept_last])
            remarks.append(f'used "{better}" and not "{said}": {take.why}')
    return chosen, remarks


# Where each part belongs


def story_order(words: Sequence[Word], takes: Sequence[Take]) -> list[Span]:
    """The sentences in the order they are told. A later take of a part moves to that part.

    Nothing moves if the kept ones already follow each other in the right order.
    """
    place: dict[int, int] = {}  # of the first word of each block
    blocks: list[Span] = []
    inside: set[int] = set()
    for kept in {(t.kept_first, t.kept_last) for t in takes}:
        others = [(t.first, t.last) for t in takes if (t.kept_first, t.kept_last) == kept]
        earliest = min(kept[0], *(first for first, _ in others))
        for first, last in (kept, *others):
            blocks.append(Span(first=first, last=last))
            inside |= set(range(first, last + 1))
            place[first] = earliest
    for first, last in sentences(words):
        if first not in inside:
            blocks.append(Span(first=first, last=last))
            place[first] = first
    blocks.sort(key=lambda block: block.first)
    dropped = {take.first for take in takes}
    kept_places = [place[block.first] for block in blocks if block.first not in dropped]
    if kept_places == sorted(kept_places):
        return blocks
    return sorted(blocks, key=lambda block: (place[block.first], block.first))


def cut_into_strips(
    recordings: Sequence[Recording], order: Sequence[Span], fps: int
) -> tuple[list[Strip], list[Word]]:
    """What to put after what, and every word at its new time. Parts are cut in the silence."""
    of = [number for number, recording in enumerate(recordings) for _ in recording.words]
    words = [word for recording in recordings for word in recording.words]
    lengths = [max(1, int(recording.media.seconds * fps)) for recording in recordings]

    def edge(after: int) -> int:
        """The frame between this word, by number from 0, and the one before it."""
        if after == 0 or of[after - 1] != of[after]:
            return 0
        between = (words[after - 1].end + words[after].start) / 2
        return min(max(0, round(between * fps)), lengths[of[after]])

    strips: list[Strip] = []
    retimed: list[Word] = []
    done, previous = 0, None
    for block in order:
        recording = of[block.first - 1]
        ends = block.last == len(words) or of[block.last] != recording
        last = lengths[recording] if ends else edge(block.last)
        if previous == block.first - 1 and strips[-1].recording == recording:
            first = strips[-1].last_frame
            strips[-1] = Strip(recording, strips[-1].first_frame, max(first, last))
        else:
            first = edge(block.first - 1)
            strips.append(Strip(recording, first, max(first + 1, last)))
        moved = (done - first) / fps
        for word in words[block.first - 1 : block.last]:
            start = max(0.0, word.start + moved)
            times = {"start": round(start, 3), "end": round(max(start, word.end + moved), 3)}
            retimed.append(word.model_copy(update=times))
        done += strips[-1].last_frame - first
        previous = block.last
    return strips, retimed


def cuts_for(takes: Sequence[Take], order: Sequence[Span]) -> list[Cut]:
    """The dropped takes, with the numbers that their words have in the new order."""
    dropped, cuts, before = {take.first for take in takes}, [], 0
    for block in order:
        size = len(block.numbers)
        if block.first in dropped:
            cuts.append(Cut(first=before + 1, last=before + size, reason=CutReason.TAKE))
        before += size
    return cuts


def forward_runs(strips: Sequence[Strip]) -> list[list[Strip]]:
    """Neighbours from one recording, as long as they go forwards in it."""
    runs: list[list[Strip]] = []
    for strip in strips:
        last = runs[-1][-1] if runs else None
        if last and last.recording == strip.recording and last.last_frame <= strip.first_frame:
            runs[-1].append(strip)
        else:
            runs.append([strip])
    return runs


def put_together(
    recordings: Sequence[Media], strips: Sequence[Strip], settings: VideoSettings, to: Path
) -> None:
    """One film from parts of several. All get the same size, speed and loudness.

    FFmpeg keeps every raw picture that it has read and can't use yet. A take that moves to the
    front would make it keep the whole recording: gigabytes for a minute. So each run of parts
    that goes forwards is made by itself, and the finished runs are joined.
    """
    with tempfile.TemporaryDirectory(dir=to.parent, prefix=".joining-") as folder:
        work = Path(folder)
        listed = ["ffconcat version 1.0"]
        for number, together in enumerate(forward_runs(strips)):
            media, name = recordings[together[0].recording], f"run-{number}.mp4"
            _pictures_of(media, together, settings, work / name)
            seconds = sum(s.last_frame - s.first_frame for s in together) / settings.frame.fps
            listed.append(f"file {name}\nduration {seconds:.6f}")
        (work / "runs.txt").write_text("\n".join(listed) + "\n")
        _sound_of(recordings, strips, settings, work / "sound.wav")
        run(
            "putting the recordings together",
            [
                *("-f", "concat", "-safe", "0", "-i", "runs.txt", "-i", "sound.wav"),
                *("-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k"),
                *("-movflags", "+faststart", "film.mp4"),
            ],
            work,
            to.parent,
        )
        (work / "film.mp4").replace(to)


def _pictures_of(media: Media, strips: Sequence[Strip], settings: VideoSettings, to: Path) -> None:
    """Counts pictures from the start of the recording, so that a cut is always the same one."""
    frame = settings.frame
    wanted = in_any([(strip.first_frame, strip.last_frame - 1) for strip in strips])
    count = sum(strip.last_frame - strip.first_frame for strip in strips)
    run(
        "putting the recordings together",
        [
            *("-i", str(checked_path(media)), "-an", "-vf"),
            f"fps={frame.fps}:start_time=0,tpad=stop_mode=clone:stop_duration=1,"
            f"select='{wanted}',setpts=N/{frame.fps}/TB,"
            f"{whole_frame((frame.width, frame.height), media.hdr)},format=yuv420p",
            *("-frames:v", str(count), "-r", str(frame.fps)),
            *("-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p"),
            to.name,
        ],
        to.parent,
        to.parent.parent,
    )


def _sound_of(
    recordings: Sequence[Media], strips: Sequence[Strip], settings: VideoSettings, to: Path
) -> None:
    """Each recording gets its loudness as a whole. Then its parts are copied, to the sample."""
    each, places = SOUND_RATE // settings.frame.fps, {}
    for number in {strip.recording for strip in strips if recordings[strip.recording].sound}:
        places[number] = to.with_name(f"sound-{number}.wav")
        run(
            "putting the recordings together",
            [
                *("-i", str(checked_path(recordings[number])), "-vn", "-map", "0:a:0", "-af"),
                f"aresample={SOUND_RATE}:async=1:first_pts=0,"
                f"loudnorm=I={settings.sound.loudness}:TP=-1.5:LRA=11,aresample={SOUND_RATE}",
                *("-ac", str(SIDES), "-c:a", "pcm_s16le", places[number].name),
            ],
            to.parent,
            to.parent.parent,
        )
    with wave.open(str(to), "wb") as film:
        film.setnchannels(SIDES)
        film.setsampwidth(SAMPLE_BYTES)
        film.setframerate(SOUND_RATE)
        for strip in strips:
            place = places.get(strip.recording)
            _copy_sound(place, strip.first_frame * each, strip.last_frame * each, film)


def _copy_sound(place: Path | None, first: int, last: int, film: wave.Wave_write) -> None:
    """A second at a time. Silence where the recording has no sound, or none left."""
    left = last - first
    if place:
        with wave.open(str(place), "rb") as sound:
            sound.setpos(min(first, sound.getnframes()))
            while left and (some := sound.readframes(min(left, SOUND_RATE))):
                film.writeframesraw(some)
                left -= len(some) // (SIDES * SAMPLE_BYTES)
    while left:
        size = min(left, SOUND_RATE)
        film.writeframesraw(bytes(size * SIDES * SAMPLE_BYTES))
        left -= size
