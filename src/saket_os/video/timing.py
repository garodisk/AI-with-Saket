"""Works out what is heard and shown when. Plain arithmetic, with no files and no models."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from saket_os.speech import Word
from saket_os.video.project import Project, Version
from saket_os.video.settings import CaptionSettings, CutRules, VideoSettings

LEAD, TAIL = 0.15, 0.30  # quiet kept before the first word and after the last
AROUND_A_CUT = 0.06
SENTENCE_END = re.compile(r"[.?!\u0964\u2026][\"')\u201d\u2019]*$")


@dataclass(frozen=True)
class Piece:
    """A part of the recording that is kept, in whole frames."""

    first_frame: int
    last_frame: int  # not included

    @property
    def frames(self) -> int:
        return self.last_frame - self.first_frame


@dataclass(frozen=True)
class Timeline:
    pieces: tuple[Piece, ...]
    fps: int

    @property
    def frames(self) -> int:
        return sum(piece.frames for piece in self.pieces)

    @property
    def seconds(self) -> float:
        return self.frames / self.fps

    def join_before(self, frame: int) -> int:
        """The cut that this frame follows, if it is close. A transition belongs exactly there."""
        starts = [0]
        for piece in self.pieces:
            starts.append(starts[-1] + piece.frames)
        cut = max(start for start in starts if start <= frame)
        return cut if frame - cut <= self.fps // 2 else frame

    def frame_at(self, seconds: float) -> int:
        """The frame of the result that shows this moment of the recording, or the next kept one."""
        wanted, before = round(seconds * self.fps), 0
        for piece in self.pieces:
            if wanted < piece.first_frame:
                return before
            if wanted < piece.last_frame:
                return before + wanted - piece.first_frame
            before += piece.frames
        return before


def timeline(
    words: Sequence[Word], cut: set[int], seconds: float, rules: CutRules, fps: int
) -> Timeline:
    """What stays, once cut words are gone and long pauses are shortened."""
    kept = [number for number in range(1, len(words) + 1) if number not in cut]
    total = max(1, int(seconds * fps))
    if not words:
        return Timeline((Piece(0, total),), fps)
    spans: list[tuple[float, float]] = []

    def quiet_before(number: int, at_most: float) -> float:
        ends = words[number - 2].end if number > 1 else 0.0
        return max(ends, words[number - 1].start - at_most, 0.0)

    def quiet_after(number: int, at_most: float) -> float:
        starts = words[number].start if number < len(words) else seconds
        return min(max(starts, words[number - 1].end), words[number - 1].end + at_most)

    for place, number in enumerate(kept):
        previous = kept[place - 1] if place else None
        gap = words[number - 1].start - words[previous - 1].end if previous else 0.0
        if previous == number - 1 and gap <= rules.longest_pause:
            spans[-1] = (spans[-1][0], words[number - 1].end)
            continue
        if previous == number - 1:
            before = after = rules.pause_left / 2
        else:
            before, after = (AROUND_A_CUT if previous else LEAD), AROUND_A_CUT
        if previous:
            spans[-1] = (spans[-1][0], quiet_after(previous, after))
        spans.append((quiet_before(number, before), words[number - 1].end))
    if spans:
        spans[-1] = (spans[-1][0], quiet_after(kept[-1], TAIL))

    pieces: list[Piece] = []
    for start, end in spans:
        first = max(round(start * fps), pieces[-1].last_frame if pieces else 0)
        last = min(round(end * fps), total)
        if last <= first:
            continue
        if pieces and pieces[-1].last_frame == first:
            pieces[-1] = Piece(pieces[-1].first_frame, last)
        else:
            pieces.append(Piece(first, last))
    return Timeline(tuple(pieces), fps)


@dataclass(frozen=True)
class CaptionWord:
    number: int
    text: str
    first_frame: int
    last_frame: int


@dataclass(frozen=True)
class Caption:
    words: tuple[CaptionWord, ...]
    last_frame: int  # how long it stays on screen

    @property
    def first_frame(self) -> int:
        return self.words[0].first_frame

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)


def as_asked(version: Version, settings: VideoSettings) -> VideoSettings:
    """The settings with the caption size and place that the owner asked for in this version."""
    usual = settings.captions
    changes: dict[str, object] = {
        "size": max(1, round(usual.size * version.caption_scale)),
        "line_characters": max(8, round(usual.line_characters / version.caption_scale)),
    }
    if version.caption_center is not None:
        changes["center"] = version.caption_center
    return settings.model_copy(update={"captions": usual.model_copy(update=changes)})


def two_lines(words: Sequence[str], line: int) -> list[int] | None:
    """How many words go on each line, or None if they don't fit on two."""
    counts, length = [0], 0
    for word in words:
        needed = length + bool(length) + len(word)
        if counts[-1] and needed > line:
            counts.append(0)
            needed = len(word)
        counts[-1] += 1
        length = needed
    return counts if len(counts) <= 2 else None


def captions(
    project: Project, version: Version, line: Timeline, settings: VideoSettings
) -> list[Caption]:
    """Short groups of words. A group ends with its sentence, at a pause, or when it is full."""
    fps = settings.frame.fps
    runs: list[list[CaptionWord]] = []
    ended = True
    for number, word in enumerate(project.words, start=1):
        text = project.caption(number, version)
        if number in version.cut_words or not text:
            continue
        start = line.frame_at(word.start)
        new = CaptionWord(number, text, start, max(line.frame_at(word.end), start + 1))
        if ended or new.first_frame - runs[-1][-1].last_frame > fps // 2:
            runs.append([new])
        else:
            runs[-1].append(new)
        ended = bool(SENTENCE_END.search(word.text))
    groups = [group for run in runs for group in _shared_out(run, settings.captions)]
    result = []
    for place, group in enumerate(groups):
        end = min(group[-1].last_frame + fps // 4, line.frames)
        if place + 1 < len(groups):
            end = min(end, groups[place + 1][0].first_frame)
        result.append(Caption(tuple(group), max(end, group[0].first_frame + 1)))
    return result


def _shared_out(run: Sequence[CaptionWord], rules: CaptionSettings) -> list[list[CaptionWord]]:
    """Splits a run into captions of about the same length, so that no word is left alone."""

    def fits(group: Sequence[CaptionWord]) -> bool:
        texts = [word.text for word in group]
        return len(texts) <= rules.most_words and (
            len(texts) == 1 or two_lines(texts, rules.line_characters) is not None
        )

    for count in range(1, len(run) + 1):
        edges = [round(len(run) * place / count) for place in range(count + 1)]
        groups = [list(run[a:b]) for a, b in pairwise(edges)]
        if all(fits(group) for group in groups):
            return groups
    return [[word] for word in run]


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def subtitle_time(frame: int, fps: int) -> str:
    thousandths = round(frame * 1000 / fps)
    seconds, thousandths = divmod(thousandths, 1000)
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d},{thousandths:03d}"


def subtitles(shown: Sequence[Caption], fps: int) -> str:
    parts = [
        f"{number}\n{subtitle_time(caption.first_frame, fps)} --> "
        f"{subtitle_time(caption.last_frame, fps)}\n{caption.text}\n"
        for number, caption in enumerate(shown, start=1)
    ]
    return "\n".join(parts)


def sentences(words: Sequence[Word]) -> list[tuple[int, int]]:
    """The first and last word of each sentence, by number."""
    found, first = [], 1
    for number, word in enumerate(words, start=1):
        if SENTENCE_END.search(word.text) or number == len(words):
            found.append((first, number))
            first = number + 1
    return found
