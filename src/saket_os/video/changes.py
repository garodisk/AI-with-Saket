"""Turns what the owner asks for into exact changes to a copy of a version."""

import re
from collections.abc import Sequence

from saket_os.asking import ask, instructions
from saket_os.errors import OwnerError
from saket_os.evidence import as_material
from saket_os.providers import Provider, Request
from saket_os.speech import Word
from saket_os.video.answers import Action, Change, Changes
from saket_os.video.plan import (
    bare,
    card_problem,
    in_latin,
    matters,
    overlaps,
    protected_in,
    quoted,
    shown_frames,
    spoken,
    transcript,
    version_timeline,
)
from saket_os.video.project import (
    Card,
    Cut,
    CutReason,
    Insert,
    Place,
    Project,
    Span,
    Template,
    Transition,
    Version,
    Zoom,
)
from saket_os.video.settings import VideoSettings
from saket_os.video.timing import clock

# What the owner may ask for, in percent.
SMALLEST, LARGEST = 50, 160  # captions
HIGHEST, LOWEST = 15, 85
CLOSEST = 150

QUOTED = re.compile(r"""(?<!\w)['"\u201c\u2018](.+?)['"\u201d\u2019](?!\w)""")
VERB = re.compile(
    r"\b(?:(?P<keep>keep\w*|leave|restore|bring|(?:don't|do not|not|never|without) \w+)"
    r"|(?P<cut>cut\w*|remove|delete|drop|take out))\b",
    re.IGNORECASE,
)


def named_to_cut(request: str) -> set[str]:
    """Words the owner quotes after asking to cut them: cut 'usually'. Not keep 'usually'."""
    plain = request.replace("\u2019t", "'t")
    named: set[str] = set()
    for quote in QUOTED.finditer(plain):
        verbs = list(VERB.finditer(QUOTED.sub(" ", plain[: quote.start()])))
        if verbs and verbs[-1]["cut"]:
            named |= {bare(word) for word in quote[1].split()}
    return named


def described(project: Project, version: Version, settings: VideoSettings) -> str:
    """The version as a model needs to see it to turn a request into changes."""
    line = version_timeline(project, version, settings)
    pictures = []
    for insert in version.inserts:
        start, end = shown_frames(line, project.words, insert)
        pictures.append(
            {
                "id": insert.id,
                "from": clock(start / line.fps),
                "to": clock(end / line.fps),
                "first": insert.first,
                "last": insert.last,
                "place": insert.place.value,
                "shows": insert.media or insert.card,
            }
        )
    return as_material(
        transcript=transcript(project.words, line),
        cut_words=sorted(version.cut_words),
        captions_that_differ={
            number: project.caption(number, version)
            for number, word in enumerate(project.words, start=1)
            if project.caption(number, version) != word.text
        },
        pictures=pictures,
        captions={
            "on": version.captions,
            "size": round(version.caption_scale * 100),
            "place": round((version.caption_center or settings.captions.center) * 100),
        },
        zooms=[{"first": z.first, "last": z.last, "amount": z.scale * 100} for z in version.zooms],
        transitions={number: kind.value for number, kind in version.transitions.items()},
        files=[
            {"file": m.name, "seconds": m.seconds}
            for m in project.media
            if m.name != project.source
        ],
    )


def ask_for_changes(
    provider: Provider, project: Project, version: Version, request: str, settings: VideoSettings
) -> tuple[Version, str]:
    """A new version with the request applied, not yet saved, and what couldn't be done."""

    def problems(answer: Changes) -> list[str]:
        try:
            changed(project, version, answer.changes, request, settings)
        except ChangeError as problem:
            return [str(problem)]
        return []

    material = described(project, version, settings)
    answer = ask(
        provider,
        Request(instructions("video_change", request=request), Changes, material),
        problems,
    )
    if not answer.data.changes:
        raise OwnerError("Nothing in that request can be done here. Say it another way")
    if answer.problems:
        raise ChangeError(answer.problems[0])
    new = changed(project, version, answer.data.changes, request, settings)
    return new, answer.data.cannot_do


class ChangeError(Exception):
    """Why a change isn't allowed. It can quote the owner's words, so it is shown privately."""


def changed(
    project: Project,
    version: Version,
    changes: Sequence[Change],
    request: str,
    settings: VideoSettings,
) -> Version:
    """Applies exact changes to a copy. Whatever they don't name stays as it was."""
    new = version.model_copy(deep=True, update={"changes": [], "rendered": None})
    for change in changes:
        new.changes.append(_apply(project, new, change, request, settings))
    if len(new.cut_words) >= len(project.words) > 0:
        raise ChangeError("Nothing would be left")
    return new


def _apply(
    project: Project, new: Version, change: Change, request: str, settings: VideoSettings
) -> str:
    words = project.words
    match change.action:
        case Action.COVER_TITLE:
            said = [*spoken(project, new), request]
            if why := card_problem(change.text, [""], Template.POINTS, said):
                raise ChangeError(f"The cover title: {why}")
            new.cover_title = change.text
            return f'cover title: "{change.text}"'
        case Action.REMOVE_PICTURE:
            _picture(new, change.picture)
            new.inserts = [i for i in new.inserts if i.id != change.picture]
            return f"removed picture {change.picture}"
        case Action.SHOW_FILE | Action.SHOW_CARD:
            return _show(project, new, change, request, settings)
        case Action.SPELL:
            _span(change.first, change.first, words)
            if not re.fullmatch(r"\S+", change.text) or not in_latin(change.text):
                raise ChangeError("A caption needs one word in Latin letters")
            old = project.caption(change.first, new)
            said = words[change.first - 1].text
            asked = {bare(word) for word in request.split()}
            risky = any(matters(word, settings.cut) for word in (said, old, change.text))
            if risky and bare(change.text) not in asked:
                raise ChangeError(
                    f'"{old}" would become "{change.text}", which can change the meaning. '
                    "Write the new spelling in the request if that is what you want"
                )
            new.spelling = new.spelling | {change.first: change.text}
            return f'"{old}" is written "{change.text}"'
        case Action.CUT:
            span = _span(change.first, change.last, words)
            fresh = [n for n in span.numbers if n not in new.cut_words]
            named = named_to_cut(request)
            held = [w for w in protected_in(words, fresh, settings.cut) if w not in named]
            if held:
                raise ChangeError(
                    f"That would cut {held}, which can change the meaning. "
                    f"If that is what you want, quote it: cut '{held[0]}'"
                )
            new.cuts = [*new.cuts, Cut(first=span.first, last=span.last, reason=CutReason.ASKED)]
            return f'cut "{quoted(words, span)}"'
        case Action.RESTORE:
            span = _span(change.first, change.last, words)
            new.cuts = _without(new.cuts, span)
            return f'kept "{quoted(words, span)}"'
        case _:
            return _look(new, change, words, settings)


def _look(new: Version, change: Change, words: Sequence[Word], settings: VideoSettings) -> str:
    """Changes to how it looks, which can't change what is said."""
    match change.action:
        case Action.CAPTIONS_ON | Action.CAPTIONS_OFF:
            new.captions = change.action is Action.CAPTIONS_ON
            return f"captions {'on' if new.captions else 'off'}"
        case Action.CAPTION_SIZE:
            if not SMALLEST <= change.amount <= LARGEST:
                raise ChangeError(f"Captions can be {SMALLEST} to {LARGEST} percent of their size")
            new.caption_scale = change.amount / 100
            return f"captions at {change.amount:.0f} percent of the usual size"
        case Action.CAPTION_PLACE:
            if not HIGHEST <= change.amount <= LOWEST:
                raise ChangeError(f"Captions can be {HIGHEST} to {LOWEST} percent down the frame")
            new.caption_center = change.amount / 100
            return f"captions {change.amount:.0f} percent down the frame"
        case Action.ZOOM:
            span = _span(change.first, change.last, words)
            scale = change.amount / 100 if change.amount else settings.zoom.scale
            if not 1 < scale <= CLOSEST / 100:
                raise ChangeError(f"A zoom can be 101 to {CLOSEST} percent")
            others = [z for z in new.zooms if not overlaps([z], span.first, span.last)]
            zoom = Zoom(first=span.first, last=span.last, scale=scale)
            new.zooms = sorted([*others, zoom], key=lambda zoom: zoom.first)
            return f'closer, {scale:.0%}, during "{quoted(words, span)}"'
        case Action.ZOOM_OFF:
            span = _span(change.first or 1, change.last or len(words), words)
            left = [z for z in new.zooms if not overlaps([z], span.first, span.last)]
            if left == new.zooms:
                raise ChangeError("There is no zoom then")
            new.zooms = left
            return "no zoom" + (f' during "{quoted(words, span)}"' if change.first else "")
        case _:
            return _transition(new, change, words)


def _transition(new: Version, change: Change, words: Sequence[Word]) -> str:
    span = _span(change.first, change.first, words)
    before = f'before "{quoted(words, span)}"'
    if not change.text:
        if new.transitions.pop(change.first, None) is None:
            raise ChangeError("There is no transition there")
        return f"an ordinary cut {before}"
    if change.text not in set(Transition):
        raise ChangeError(f"A transition is one of these: {', '.join(Transition)}")
    if all(number in new.cut_words for number in range(1, change.first)):
        raise ChangeError("A transition needs something before it")
    new.transitions[change.first] = Transition(change.text)
    return f"a {change.text} {before}"


def _span(first: int, last: int, words: Sequence[Word]) -> Span:
    if not 1 <= first <= last <= len(words):
        raise ChangeError("It names words that don't exist")
    return Span(first=first, last=last)


def _without(cuts: Sequence[Cut], span: Span) -> list[Cut]:
    """The cuts, minus the words that come back."""
    left = []
    for cut in cuts:
        before = (cut.first, min(cut.last, span.first - 1))
        after = (max(cut.first, span.last + 1), cut.last)
        parts = [(first, last) for first, last in (before, after) if first <= last]
        left += [Cut(first=first, last=last, reason=cut.reason) for first, last in parts]
    return left


def _picture(version: Version, name: str) -> Insert:
    for insert in version.inserts:
        if insert.id == name:
            return insert
    raise ChangeError("There is no picture with that ID")


def _show(
    project: Project, new: Version, change: Change, request: str, settings: VideoSettings
) -> str:
    old = _picture(new, change.picture) if change.picture else None
    span: Span = (
        old if old and not change.first else _span(change.first, change.last, project.words)
    )
    others = [insert for insert in new.inserts if insert is not old]
    if any(set(span.numbers) & set(insert.numbers) for insert in others):
        raise ChangeError("Another picture is on screen then. Replace or remove it first")
    line = version_timeline(project, new, settings)
    start, end = shown_frames(line, project.words, span)
    if end <= start:
        raise ChangeError("Those words are cut, so the picture would never be seen")
    card = media = None
    if change.action is Action.SHOW_CARD:
        said = [*spoken(project, new), request]
        if why := card_problem(change.text, change.lines, change.template, said):
            raise ChangeError(f"The card: {why}")
        card = Card(template=change.template, title=change.text, lines=change.lines)
        shows = f'a card, "{change.text}",'
    else:
        if change.file not in {m.name for m in project.media}:
            raise ChangeError("That file isn't in the project")
        media = change.file
        length = project.original(media).seconds
        if length and change.from_second >= length:
            raise ChangeError("The clip is shorter than that")
        shows = media
    used = {int(insert.id[1:]) for insert in new.inserts if insert.id[1:].isdigit()}
    insert = Insert(
        id=old.id if old else f"p{max(used, default=0) + 1}",
        first=span.first,
        last=span.last,
        place=change.place,
        media=media,
        media_from=max(0.0, change.from_second),
        card=card,
    )
    new.inserts = sorted([*others, insert], key=lambda insert: insert.first)
    where = "the whole frame" if change.place is Place.FULL else "the upper part"
    begins = f", starting at {clock(insert.media_from)} in it" if insert.media_from else ""
    times = f"from {clock(start / line.fps)} to {clock(end / line.fps)}"
    return f"show {shows} {times} in {where}{begins}"
