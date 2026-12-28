"""Decides what to cut, how to write captions and what to show. A model suggests, code allows."""

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime

from saket_os.asking import ask, instructions
from saket_os.errors import OwnerError
from saket_os.evidence import as_material, unsupported_numbers, without_links
from saket_os.providers import Provider, Request
from saket_os.speech import Word
from saket_os.video.answers import (
    Action,
    Asides,
    CardIdea,
    Change,
    Changes,
    LatinWords,
    Visuals,
)
from saket_os.video.project import (
    LINES,
    Card,
    Cut,
    CutReason,
    Insert,
    Place,
    Project,
    Span,
    Template,
    Version,
)
from saket_os.video.settings import CutRules, VideoSettings
from saket_os.video.timing import Timeline, clock, sentences, timeline

TITLE_CHARACTERS, LINE_CHARACTERS = 48, 60
WORDS_AT_ONCE = 80
LANGUAGES = {"en": "English", "hi": "Hindi or Hinglish"}


def bare(text: str) -> str:
    """A word without case or punctuation, for comparing."""
    plain = text.replace("\u2019", "'").casefold()
    # Vowel signs aren't \w, and the full stop of Hindi sits between them.
    return re.sub(r"^[^\w]+|[^\w\u0900-\u0963\u0966-\u097f]+$", "", plain)


def in_latin(text: str) -> bool:
    letters = (letter for letter in text if letter.isalpha())
    return all(unicodedata.name(letter, "").startswith("LATIN") for letter in letters)


def protected_in(words: Sequence[Word], numbers: Iterable[int], rules: CutRules) -> list[str]:
    """Words among these that change the meaning, and figures."""
    chosen = (bare(words[number - 1].text) for number in numbers)
    return [word for word in chosen if matters(word, rules)]


def matters(word: str, rules: CutRules) -> bool:
    return bare(word) in rules.protected or bool(re.search(r"\d", word))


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


# Cuts that code can decide


def filler_cuts(words: Sequence[Word], rules: CutRules) -> list[Cut]:
    return [
        Cut(first=number, last=number, reason=CutReason.FILLER)
        for number, word in enumerate(words, start=1)
        if bare(word.text) in rules.fillers
    ]


def repeat_cuts(words: Sequence[Word], gone: set[int]) -> list[Cut]:
    """ "The best way, the best way to…" loses its first half. "Very very" is left alone."""
    kept = [number for number in range(1, len(words) + 1) if number not in gone]
    said = [bare(words[number - 1].text) for number in kept]
    cuts, place = [], 0
    while place < len(said):
        longest = min(12, (len(said) - place) // 2)
        for size in range(longest, 1, -1):
            once, again = said[place : place + size], said[place + size : place + 2 * size]
            if once == again and len(set(once)) > 1:
                cuts.append(
                    Cut(first=kept[place], last=kept[place + size - 1], reason=CutReason.REPEAT)
                )
                place += size
                break
        else:
            place += 1
    return cuts


# Cuts and pictures that a model suggests


def transcript(words: Sequence[Word], line: Timeline | None = None) -> list[dict[str, object]]:
    return [
        {
            "first": first,
            "last": last,
            **({"at": clock(line.frame_at(words[first - 1].start) / line.fps)} if line else {}),
            "words": " ".join(f"{n}:{words[n - 1].text}" for n in range(first, last + 1)),
        }
        for first, last in sentences(words)
    ]


def aside_cuts(
    provider: Provider, words: Sequence[Word], gone: set[int], rules: CutRules
) -> list[Cut]:
    starts, ends = map(set, zip(*sentences(words), strict=True))

    def problem(first: int, last: int) -> str | None:
        if first not in starts or last not in ends or first > last:
            return "it isn't made of whole sentences"
        if held := protected_in(words, range(first, last + 1), rules):
            return f"it has words that matter: {held}"
        return None

    answer = ask(
        provider,
        Request(instructions("video_asides"), Asides, as_material(transcript=transcript(words))),
        lambda answer: [
            f"Aside {a.first} to {a.last}: {why}"
            for a in answer.asides
            if (why := problem(a.first, a.last))
        ],
    )
    most = rules.most_cut_share * len(words) - len(gone)
    cuts = []
    for aside in answer.data.asides:
        size = aside.last - aside.first + 1
        if problem(aside.first, aside.last) is None and size <= most:
            cuts.append(Cut(first=aside.first, last=aside.last, reason=CutReason.ASIDE))
            most -= size
    return cuts


def card_problem(
    title: str, lines: Sequence[str], template: Template, said: Sequence[str]
) -> str | None:
    least, most = LINES[template]
    if not least <= len(lines) <= most:
        return f"a {template} card needs {least} to {most} lines"
    if len(title) > TITLE_CHARACTERS or any(len(line) > LINE_CHARACTERS for line in lines):
        return f"a title has at most {TITLE_CHARACTERS} characters and a line {LINE_CHARACTERS}"
    if not all(in_latin(text) for text in (title, *lines)):
        return "it isn't in Latin letters"
    if extra := unsupported_numbers(" ".join([title, *lines]), said):
        return f"nobody said these figures: {sorted(extra)}"
    return None


def shown_frames(line: Timeline, words: Sequence[Word], span: Span) -> tuple[int, int]:
    """When something attached to these words is on screen, in the result."""
    return line.frame_at(words[span.first - 1].start), line.frame_at(words[span.last - 1].end)


def suggest_visuals(
    provider: Provider, project: Project, version: Version, settings: VideoSettings
) -> tuple[list[Insert], str]:
    words, fps = project.words, settings.frame.fps
    line = version_timeline(project, version, settings)
    said = spoken(project, version)

    def problem(card: CardIdea) -> str | None:
        if not 1 <= card.first <= card.last <= len(words):
            return "its words don't exist"
        start, end = shown_frames(line, words, Span(first=card.first, last=card.last))
        if end - start < settings.cards.shortest_seconds * fps:
            return "it is on screen too briefly"
        return card_problem(card.title, card.lines, card.template, said)

    def cover_problem(title: str) -> str | None:
        return card_problem(title, [""], Template.NUMBER, said)

    def problems(plan: Visuals) -> list[str]:
        found = [f"Card {c.title!r}: {why}" for c in plan.cards if (why := problem(c))]
        if why := cover_problem(plan.cover_title):
            found.append(f"The cover title: {why}")
        return found

    evidence = as_material(transcript=transcript(words, line), cut_words=sorted(version.cut_words))
    language = LANGUAGES.get(project.language, project.language)
    request = Request(
        instructions("video_visuals", most=settings.cards.most, language=language),
        Visuals,
        evidence,
    )
    plan = without_links(ask(provider, request, problems).data)
    chosen: list[Insert] = []
    for card in sorted(plan.cards, key=lambda card: card.first)[: settings.cards.most]:
        if problem(card) or (chosen and card.first <= chosen[-1].last):
            continue
        chosen.append(
            Insert(
                id=f"p{len(chosen) + 1}",
                first=card.first,
                last=card.last,
                place=Place.UPPER,
                card=Card(template=card.template, title=card.title, lines=card.lines),
            )
        )
    return chosen, "" if cover_problem(plan.cover_title) else plan.cover_title


def spoken(project: Project, version: Version) -> list[str]:
    """What is still said in this version, in both spellings."""
    kept = [n for n in range(1, len(project.words) + 1) if n not in version.cut_words]
    return [
        " ".join(project.words[n - 1].text for n in kept),
        " ".join(project.caption(n, version) for n in kept),
    ]


def version_timeline(project: Project, version: Version, settings: VideoSettings) -> Timeline:
    seconds = project.original(project.source).seconds
    return timeline(project.words, version.cut_words, seconds, settings.cut, settings.frame.fps)


# Captions in Latin letters

PUNCTUATION = re.compile(r"[.,?!:;\u0964\u2026]+$")


def _plain_digits(text: str) -> str:
    return "".join(str(unicodedata.decimal(x)) if x.isdecimal() else x for x in text)


def _digits(text: str) -> str:
    return "".join(letter for letter in _plain_digits(text) if letter.isdecimal())


def caption_words(
    words: Sequence[Word], spelling: Mapping[str, str], provider: Provider | None
) -> list[str]:
    """How each word is written in captions. Only words in another script need a model."""
    written = {number: _plain_digits(word.text) for number, word in enumerate(words, start=1)}
    foreign = {number for number, text in written.items() if not in_latin(text)}
    if foreign and provider is None:
        raise OwnerError("Captions for Hindi need a model. Leave out --plain")
    group: list[int] = []
    for first, last in sentences(words) if provider else []:
        group += range(first, last + 1)
        if len(group) >= WORDS_AT_ONCE or last == len(words):
            wanted = [number for number in group if number in foreign]
            if wanted and provider:
                written |= _in_latin_letters(provider, words, group, wanted)
            group = []
    known = {word.casefold(): spelled for word, spelled in spelling.items()}
    return [
        text.replace(match[0], known[bare(text)])
        if bare(text) in known and (match := re.search(r"[\w'\u2019-]+", text))
        else text
        for text in written.values()
    ]


def _in_latin_letters(
    provider: Provider, words: Sequence[Word], group: Sequence[int], wanted: Sequence[int]
) -> dict[int, str]:
    def problems(answer: LatinWords) -> list[str]:
        numbers = [word.number for word in answer.words]
        found = []
        if sorted(numbers) != list(wanted):
            missing, extra = set(wanted) - set(numbers), set(numbers) - set(wanted)
            found.append(
                f"Every number needs exactly one word. Missing: {sorted(missing)}, "
                f"not asked for: {sorted(extra)}"
            )
            return found
        for word in answer.words:
            original = words[word.number - 1].text
            if not word.text or re.search(r"\s", word.text) or not in_latin(word.text):
                found.append(f"Word {word.number} must be one word in Latin letters")
            elif _digits(word.text) != _digits(original):
                found.append(f"Word {word.number} changes a number")
        return found

    lines = " ".join(f"{number}:{words[number - 1].text}" for number in group)
    request = Request(
        instructions("video_captions"), LatinWords, as_material(words=lines, write=list(wanted))
    )
    answer = ask(provider, request, problems)
    if answer.problems:
        raise OwnerError(
            "The captions didn't match the words, even at the second try. Run it again"
        )
    result = {}
    for word in answer.data.words:
        ending = PUNCTUATION.search(words[word.number - 1].text)
        plain = PUNCTUATION.sub("", word.text)
        result[word.number] = plain + (ending[0].replace("\u0964", ".") if ending else "")
    return result


# Changes in plain words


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
        case Action.CAPTIONS_ON | Action.CAPTIONS_OFF:
            new.captions = change.action is Action.CAPTIONS_ON
            return f"captions {'on' if new.captions else 'off'}"
        case Action.COVER_TITLE:
            said = [*spoken(project, new), request]
            if why := card_problem(change.text, [""], Template.NUMBER, said):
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
            return f'cut "{_quote(words, span)}"'
        case Action.RESTORE:
            span = _span(change.first, change.last, words)
            new.cuts = _without(new.cuts, span)
            return f'kept "{_quote(words, span)}"'


def _span(first: int, last: int, words: Sequence[Word]) -> Span:
    if not 1 <= first <= last <= len(words):
        raise ChangeError("It names words that don't exist")
    return Span(first=first, last=last)


def _quote(words: Sequence[Word], span: Span) -> str:
    return " ".join(words[number - 1].text for number in span.numbers)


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


def first_version(
    project: Project, settings: VideoSettings, provider: Provider | None, now: datetime
) -> Version:
    """The first rough cut. Without a provider, only what code can decide."""
    words, rules = project.words, settings.cut
    cuts = filler_cuts(words, rules)
    gone = {number for cut in cuts for number in cut.numbers}
    changes, most = [], rules.most_cut_share * len(words) - len(gone)
    for cut in repeat_cuts(words, gone):
        if len(cut.numbers) > most:
            changes.append(f'left the repeat "{_quote(words, cut)}" in: too much would be cut')
            continue
        cuts.append(cut)
        most -= len(cut.numbers)
    version = Version(number=1, made=now, changes=changes, cuts=cuts, captions=settings.captions.on)
    if provider and words:
        if rules.cut_asides:
            version.cuts += aside_cuts(provider, words, version.cut_words, rules)
        if settings.cards.suggest:
            version.inserts, version.cover_title = suggest_visuals(
                provider, project, version, settings
            )
    kept = [n for n in range(1, len(words) + 1) if n not in version.cut_words]
    version.cover_word = kept[0] if kept else 1
    return version
