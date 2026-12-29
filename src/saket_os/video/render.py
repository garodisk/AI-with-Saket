"""Makes a version's files from its originals and its edit."""

import csv
import io
import shutil
import tempfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from PIL import Image

from saket_os.errors import OwnerError
from saket_os.inbox.folder import file_checksum
from saket_os.store import checksum
from saket_os.video.draw import Drawing
from saket_os.video.ffmpeg import (
    ERRORS,
    SOUND_RATE,
    TO_NORMAL_COLOURS,
    look_at,
    run,
    whole_frame,
)
from saket_os.video.plan import protected_in, shown_frames, version_timeline
from saket_os.video.project import (
    CutReason,
    Insert,
    Media,
    Place,
    Project,
    Rendered,
    Transition,
    Version,
    checked_path,
)
from saket_os.video.settings import VideoSettings
from saket_os.video.timing import Caption, Timeline, as_asked, captions, clock, subtitles

UNSURE = 0.5
ENCODE = ["-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
SHEET_COLUMNS = 6
SILENCE_TO_MENTION = 1.0  # seconds
TRANSITION_SECONDS = 0.2  # each way
THROUGH = {Transition.FADE: "black", Transition.FLASH: "white"}


@dataclass
class Render:
    project: Project
    version: Version
    settings: VideoSettings
    home: Path  # the project's folder

    def __post_init__(self) -> None:
        self.settings = as_asked(self.version, self.settings)
        self.line = version_timeline(self.project, self.version, self.settings)
        self.shown = captions(self.project, self.version, self.line, self.settings)
        self.drawing = Drawing(self.settings)

    @property
    def folder(self) -> Path:
        return self.home / f"v{self.version.number}"

    def make(self) -> Rendered:
        """Makes every file in a side folder first, so a stopped run leaves no half version."""
        if self.line.frames < 1:
            raise OwnerError("Nothing would be left of this video")
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / ERRORS).unlink(missing_ok=True)
        # A master can be used again without reading these, so they are checked here.
        shown = [insert.media for insert in self.version.inserts if insert.media]
        for name in {self.project.source, *shown}:
            checked_path(self.project.original(name))
        with tempfile.TemporaryDirectory(dir=self.home, prefix=".making-") as making:
            work = Path(making)
            done = work / "done"
            done.mkdir()
            self._master(work, done / "master.mp4")
            self._captioned(work, done)
            self._check(done / "captioned.mp4")
            self._pictures(work, done)
            (done / "captions.srt").write_text(subtitles(self.shown, self.line.fps))
            (done / "transcript.txt").write_text(transcript_file(self.shown))
            (done / "edits.csv").write_text(edits_file(self.line))
            review = review_file(self.project, self.version, self.line, self.settings)
            (done / "review.md").write_text(review)
            self.folder.mkdir(exist_ok=True)
            names = sorted(path.name for path in done.iterdir())
            for name in names:
                (done / name).replace(self.folder / name)
        return Rendered(
            seconds=round(self.line.seconds, 2),
            checksums={name: file_checksum(self.folder / name) for name in names},
            master_recipe=self.recipe,
        )

    # The master: cuts, pictures and sound

    @property
    def recipe(self) -> str:
        source = self.project.original(self.project.source)
        used = [self.project.original(i.media).checksum for i in self.version.inserts if i.media]
        parts = (
            source.checksum,
            self.line,
            [insert.model_dump_json() for insert in self.version.inserts],
            [shown_frames(self.line, self.project.words, i) for i in self.version.inserts],
            used,
            self._closer(),
            self._transitions(),
            self.settings.zoom.toward,
            self.settings.frame,
            self.settings.look,
            self.settings.sound,
        )
        return checksum(repr(parts).encode())

    def _made_before(self) -> Path | None:
        """The same master from another version, so that a caption fix takes seconds."""
        for version in self.project.versions:
            master = self.home / f"v{version.number}" / "master.mp4"
            if (
                version.rendered
                and version.rendered.master_recipe == self.recipe
                and master.is_file()
                and file_checksum(master) == version.rendered.checksums.get("master.mp4")
            ):
                return master
        return None

    def _master(self, work: Path, result: Path) -> None:
        if before := self._made_before():
            shutil.copyfile(before, result)
            return
        source = self.project.original(self.project.source)
        inputs = ["-i", str(checked_path(source))]
        graph = [*self._cut_graph(source), *self._moves()]
        last = "moved"
        for number, insert in enumerate(self.version.inserts, start=1):
            start, end = shown_frames(self.line, self.project.words, insert)
            if end <= start:
                continue  # its words were cut
            box = self.drawing.place(insert.place)
            inputs += self._insert_input(work, insert, number, end - start)
            fitted = (
                "" if insert.card else self._fitted(self.project.original(insert.media or ""), box)
            )
            graph.append(
                f"[{len(inputs_of(inputs)) - 1}:v:0]{fitted}fps={self.line.fps},"
                f"tpad=stop_mode=clone:stop=-1,trim=end_frame={end - start},"
                f"setpts=PTS-STARTPTS+{start}/{self.line.fps}/TB[i{number}]"
            )
            graph.append(
                f"[{last}][i{number}]overlay={box[0]}:{box[1]}:eof_action=pass:"
                f"enable='between(n,{start},{end - 1})'[o{number}]"
            )
            last = f"o{number}"
        run(
            "cutting the recording",
            [
                *inputs,
                "-filter_complex",
                ";".join(graph),
                *("-map", f"[{last}]", "-map", "[sound]"),
                *("-frames:v", str(self.line.frames), "-r", str(self.line.fps)),
                *(*ENCODE, "-crf", "16", "-c:a", "aac", "-b:a", "192k", "-ar", str(SOUND_RATE)),
                str(result.resolve()),
            ],
            work,
            self.home,
        )

    def _closer(self) -> dict[float, list[tuple[int, int]]]:
        """For each size, from which frame to which the picture is that much closer."""
        found: dict[float, list[tuple[int, int]]] = {}
        for zoom in self.version.zooms:
            start, end = shown_frames(self.line, self.project.words, zoom)
            if end > start:
                found.setdefault(zoom.scale, []).append((self.line.join_before(start), end))
        return found

    def _transitions(self) -> list[tuple[int, Transition]]:
        words = self.project.words
        starts = (
            (self.line.join_before(self.line.frame_at(words[number - 1].start)), kind)
            for number, kind in sorted(self.version.transitions.items())
            if number not in self.version.cut_words
        )
        return [(frame, kind) for frame, kind in starts if 0 < frame < self.line.frames]

    def _moves(self) -> list[str]:
        """Zooms and transitions change the recording only, never a card or a caption."""
        frame, graph, last = self.settings.frame, [], "cut"
        for number, (scale, times) in enumerate(self._closer().items()):
            wide, tall = round(frame.width * scale / 2) * 2, round(frame.height * scale / 2) * 2
            down = round((tall - frame.height) * self.settings.zoom.toward)
            during = "+".join(f"between(n,{start},{end - 1})" for start, end in times)
            graph.append(f"[{last}]split[whole{number}][near{number}]")
            graph.append(
                f"[near{number}]scale={wide}:{tall},"
                f"crop={frame.width}:{frame.height}:{(wide - frame.width) // 2}:{down}[big{number}]"
            )
            graph.append(f"[whole{number}][big{number}]overlay=enable='{during}'[z{number}]")
            last = f"z{number}"
        length = max(1, round(TRANSITION_SECONDS * frame.fps))
        fades = []
        for cut, kind in self._transitions():
            for way, start in (("out", max(0, cut - length)), ("in", cut)):
                until = start + length - 1 if way == "in" else cut - 1
                fades.append(
                    f"fade=t={way}:start_frame={start}:nb_frames={length}:color={THROUGH[kind]}:"
                    f"enable='between(n,{start},{until})'"
                )
        graph.append(f"[{last}]{','.join(fades) or 'null'}[moved]")
        return graph

    def _cut_graph(self, source: Media) -> list[str]:
        """Picture and sound are cut at the same whole frames, so they can't drift apart."""
        frame, pieces, count = self.settings.frame, self.line.pieces, len(self.line.pieces)
        each = SOUND_RATE // frame.fps
        graph = [
            f"[0:v:0]fps={frame.fps}:start_time=0,{self._whole_frame(source)},format=yuv420p,"
            f"split={count}" + "".join(f"[v{n}]" for n in range(count))
        ]
        graph += [
            f"[v{n}]trim=start_frame={piece.first_frame}:end_frame={piece.last_frame},"
            f"setpts=PTS-STARTPTS[cv{n}]"
            for n, piece in enumerate(pieces)
        ]
        total = self.line.frames * each
        if not source.sound:
            graph.append("".join(f"[cv{n}]" for n in range(count)) + f"concat=n={count}[cut]")
            silence = f"anullsrc=r={SOUND_RATE}:cl=stereo,atrim=end_sample={total}[sound]"
            return [*graph, silence]
        graph.append(
            f"[0:a:0]aresample={SOUND_RATE}:async=1:first_pts=0,"
            f"aformat=channel_layouts=stereo,apad,"
            f"asplit={count}" + "".join(f"[a{n}]" for n in range(count))
        )
        for n, piece in enumerate(pieces):
            length = piece.frames / frame.fps
            fade = min(0.01, length / 4)  # stops a click at each cut
            graph.append(
                f"[a{n}]atrim=start_sample={piece.first_frame * each}:"
                f"end_sample={piece.last_frame * each},asetpts=PTS-STARTPTS,"
                f"afade=t=in:d={fade:.4f},afade=t=out:st={length - fade:.4f}:d={fade:.4f}[ca{n}]"
            )
        pairs = "".join(f"[cv{n}][ca{n}]" for n in range(count))
        graph.append(f"{pairs}concat=n={count}:v=1:a=1[cut][voice]")
        graph.append(
            f"[voice]loudnorm=I={self.settings.sound.loudness}:TP=-1.5:LRA=11,"
            f"aresample={SOUND_RATE},apad,atrim=end_sample={total}[sound]"
        )
        return graph

    def _whole_frame(self, source: Media) -> str:
        return whole_frame((self.settings.frame.width, self.settings.frame.height), source.hdr)

    def _insert_input(self, work: Path, insert: Insert, number: int, frames: int) -> list[str]:
        if insert.card:
            drawn = self.drawing.card(insert.card, insert.place, frames)
            return self._stills(work, f"card{number}", drawn)
        media = self.project.original(insert.media or "")
        path = str(checked_path(media))
        if media.seconds == 0:
            return ["-loop", "1", "-framerate", str(self.line.fps), "-i", path]
        length = f"{frames / self.line.fps + 0.5:.3f}"
        return ["-ss", f"{insert.media_from:.3f}", "-t", length, "-i", path]

    def _fitted(self, media: Media, box: tuple[int, int, int, int]) -> str:
        """Fills the box if the shapes are alike. Otherwise shows everything, with a border."""
        _, _, width, height = box
        colours = TO_NORMAL_COLOURS if media.hdr else ""
        alike = 0.85 < (media.width / media.height) / (width / height) < 1.18
        if alike:
            shape = f"force_original_aspect_ratio=increase,crop={width}:{height}"
        else:
            colour = self.settings.look.background.replace("#", "0x")
            shape = (
                f"force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={colour}"
            )
        return f"{colours}scale={width}:{height}:{shape},setsar=1,"

    def _stills(
        self, work: Path, name: str, pictures: Iterator[tuple[int, Image.Image]]
    ) -> list[str]:
        """Pictures of different lengths as one input. The rate makes every length exact."""
        listed = ["ffconcat version 1.0"]
        for number, (frames, picture) in enumerate(pictures):
            file = f"{name}-{number:04d}.png"
            picture.save(work / file, compress_level=1)
            entry = f"file {file}\noption framerate {self.line.fps}"
            listed.append(f"{entry}\nduration {frames / self.line.fps:.6f}")
        (work / f"{name}.txt").write_text("\n".join(listed) + "\n")
        return ["-f", "concat", "-safe", "0", "-i", f"{name}.txt"]

    # Captions

    def _captioned(self, work: Path, done: Path) -> None:
        if not self.version.captions or not self.shown:
            shutil.copyfile(done / "master.mp4", done / "captioned.mp4")
            return
        left, top, _, _ = self.drawing.caption_strip
        strip = self._stills(work, "caption", self._caption_pictures())
        run(
            "adding captions",
            [
                *("-i", str((done / "master.mp4").resolve()), *strip),
                "-filter_complex",
                f"[1:v]fps={self.line.fps}[c];[0:v][c]overlay={left}:{top}:eof_action=pass[v]",
                *("-map", "[v]", "-map", "0:a:0", "-c:a", "copy"),
                *("-frames:v", str(self.line.frames), *ENCODE, "-crf", "19"),
                str((done / "captioned.mp4").resolve()),
            ],
            work,
            self.home,
        )

    def _caption_pictures(self) -> Iterator[tuple[int, Image.Image]]:
        _, _, width, height = self.drawing.caption_strip
        empty, now = Image.new("RGBA", (width, height)), 0
        for caption in self.shown:
            for index, word in enumerate(caption.words):
                start = max(word.first_frame, now)
                following = caption.words[index + 1 :]
                end = following[0].first_frame if following else caption.last_frame
                if start > now:
                    yield start - now, empty
                    now = start
                if end > now:
                    yield end - now, self.drawing.caption(caption, index)
                    now = end
        if now < self.line.frames:
            yield self.line.frames - now, empty

    # Pictures of the result, and a last check

    def _pictures(self, work: Path, done: Path) -> None:
        word, words = self.version.cover_word, self.project.words
        source = self.project.original(self.project.source)
        # From the recording itself, so that no card or caption is in the way.
        first = words[word - 1].start if word <= len(words) else 0.0
        moment = min(first + 0.5, source.seconds * 0.9)
        run(
            "taking the cover's picture",
            [
                *("-ss", f"{moment:.3f}", "-i", str(checked_path(source))),
                *("-vf", self._whole_frame(source), "-frames:v", "1", "cover.png"),
            ],
            work,
            self.home,
        )
        with Image.open(work / "cover.png") as picture:
            cover = self.drawing.cover(picture, self.version.cover_title)
        cover.save(done / "cover.jpg", quality=92)
        rows = max(1, -(-int(self.line.seconds / 2 + 1) // SHEET_COLUMNS))
        run(
            "making the overview picture",
            [
                *(
                    "-i",
                    str((done / "captioned.mp4").resolve()),
                    "-vf",
                    f"fps=1/2:round=up,scale=216:-2,tile={SHEET_COLUMNS}x{rows}",
                ),
                *("-frames:v", "1", str((done / "sheet.jpg").resolve())),
            ],
            work,
            self.home,
        )

    def _check(self, file: Path) -> None:
        about, frame = look_at(file), self.settings.frame
        if (about.width, about.height) != (frame.width, frame.height) or not about.sound:
            raise OwnerError("The finished video has the wrong size or no sound track")
        if abs(about.seconds - self.line.seconds) > 0.15:
            raise OwnerError("The finished video isn't as long as its edit says")


def inputs_of(arguments: Sequence[str]) -> list[str]:
    return [arguments[place + 1] for place, word in enumerate(arguments) if word == "-i"]


def transcript_file(shown: Sequence[Caption]) -> str:
    return " ".join(caption.text for caption in shown) + "\n"


def edits_file(line: Timeline) -> str:
    text, before = io.StringIO(), 0
    rows = csv.writer(text)
    rows.writerow(["piece", "recording_from", "recording_to", "result_from", "result_to"])
    for number, piece in enumerate(line.pieces, start=1):
        times = (piece.first_frame, piece.last_frame, before, before + piece.frames)
        rows.writerow([number, *(f"{time / line.fps:.3f}" for time in times)])
        before += piece.frames
    return text.getvalue()


def silent_cuts(project: Project, version: Version, line: Timeline) -> list[str]:
    """What was removed without a word in it. It may be a sentence that wasn't heard."""
    total = int(project.original(project.source).seconds * line.fps)
    edges = [0, *(e for p in line.pieces for e in (p.first_frame, p.last_frame)), total]
    cut = [project.words[number - 1] for number in sorted(version.cut_words)]
    found = []
    for first, last in zip(edges[::2], edges[1::2], strict=True):
        start, end = first / line.fps, last / line.fps
        spoken = [(w.start, w.end) for w in cut if w.end > start and w.start < end]
        for (_, quiet), (heard, _) in pairwise([(start, start), *spoken, (end, end)]):
            if heard - quiet > SILENCE_TO_MENTION:
                times = f"{clock(quiet)} to {clock(heard)}"
                found.append(f"{times} of the recording: no words were heard")
    return found


def review_file(project: Project, version: Version, line: Timeline, settings: VideoSettings) -> str:
    words = project.words

    def said(first: int, last: int) -> str:
        return " ".join(word.text for word in words[first - 1 : last])

    pictures = []
    for insert in version.inserts:
        start, end = shown_frames(line, words, insert)
        shows = insert.media or (insert.card and f'card "{insert.card.title}"')
        where = "" if insert.place is Place.FULL else ", upper part"
        pictures.append(
            f"{insert.id}: {shows}, {clock(start / line.fps)} to {clock(end / line.fps)}{where}"
        )
    zooms = [
        f"{clock(start / line.fps)} to {clock(end / line.fps)}, {zoom.scale:.0%}"
        for zoom in version.zooms
        for start, end in [shown_frames(line, words, zoom)]
        if end > start
    ]
    shown = {insert.media for insert in version.inserts}
    credits = [
        f"{media.name}: {media.rights.credit}, {media.rights.licence}, {media.rights.source_url}"
        for media in project.media
        if media.name in shown and media.rights and media.rights.credit
    ]
    unsure = [
        f'"{project.caption(number, version)}" at '
        f"{clock(line.frame_at(word.start) / line.fps)} (word {number})"
        for number, word in enumerate(words, start=1)
        if word.sure < UNSURE and number not in version.cut_words
    ]
    risky = [
        f'"{said(cut.first, cut.last)}" (it has {", ".join(sorted(set(held)))})'
        for cut in version.cuts
        if cut.reason is CutReason.LENGTH
        and (held := protected_in(words, cut.numbers, settings.cut))
    ]
    silences = silent_cuts(project, version, line)
    was = project.original(project.source).seconds
    made_from = f"{len(project.recordings)} recordings" if project.recordings[1:] else "a recording"
    parts = [
        f"# {project.name}, version {version.number}",
        f"{line.seconds:.0f} seconds, from {made_from} of {was:.0f}.",
    ]
    for heading, lines in (
        ("Changed in this version", version.changes),
        ("Cut out", [f'"{said(c.first, c.last)}" ({c.reason.value})' for c in version.cuts]),
        ("Cut to make it shorter. Check that what is left is still true", risky),
        ("Cut out without words. Check that nothing is missing", silences),
        ("On screen", pictures),
        ("Credits that must be given", credits),
        ("Closer", zooms),
        ("Check the spelling. The program wasn't sure of these words", unsure),
    ):
        if lines:
            parts += [f"## {heading}", "\n".join(f"- {text}" for text in lines)]
    return "\n\n".join(parts) + "\n"
