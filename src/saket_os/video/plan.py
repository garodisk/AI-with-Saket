"""Decides what to cut, how to write captions and what to show. A model suggests, code allows."""

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime

from saket_os.asking import ask, instructions
from saket_os.errors import OwnerError
from saket_os.evidence import as_material, unknown_figures, unsupported_numbers, without_links
from saket_os.providers import Provider, Request
from saket_os.speech import Word
from saket_os.video.answers import (
    Asides,
    CardIdea,
    LatinWords,
    Shorter,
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
    Zoom,
)
from saket_os.video.settings import CutRules, VideoSettings
from saket_os.video.timing import Timeline, clock, sentences, timeline

TITLE_CHARACTERS, LINE_CHARACTERS = 48, 60
WORDS_AT_ONCE = 80
LENGTH_MARGIN = 0.15  # how far from the length asked for is still good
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
    provider: Provider, words: Sequence[Word], gone: set[int], rules: CutRules, takes: int = 0
) -> list[Cut]:
    """`takes` is how many of the words gone are only another take, which costs no content."""
    starts, ends = map(set, zip(*sentences(words), strict=True))

    def problem(first: int, last: int) -> str | None:
        if first not in starts or last not in ends or first > last:
            return "it isn't made of whole sentences"
        if held := protected_in(words, range(first, last + 1), rules):
            return f"it has words that matter: {held}"
        return None

    left = [
        {"first": first, "last": last, "words": " ".join(w.text for w in words[first - 1 : last])}
        for first, last in sentences(words)
        if not set(range(first, last + 1)) <= gone
    ]
    answer = ask(
        provider,
        Request(instructions("video_asides"), Asides, as_material(transcript=left)),
        lambda answer: [
            f"Aside {a.first} to {a.last}: {why}"
            for a in answer.asides
            if (why := problem(a.first, a.last))
        ],
    )
    most = rules.most_cut_share * (len(words) - takes) - (len(gone) - takes)
    cuts = []
    for aside in answer.data.asides:
        size = aside.last - aside.first + 1
        if problem(aside.first, aside.last) is None and size <= most:
            cuts.append(Cut(first=aside.first, last=aside.last, reason=CutReason.ASIDE))
            most -= size
    return cuts


def length_cuts(
    provider: Provider, project: Project, version: Version, seconds: int, settings: VideoSettings
) -> list[Cut]:
    """Whole sentences to leave out, because the owner asked for this length.

    These may have words that change the meaning. Asking for a length allows that, and the review
    names each one.
    """
    words, gone = project.words, version.cut_words
    left = [
        (first, last) for first, last in sentences(words) if not set(range(first, last + 1)) <= gone
    ]
    starts, ends = {first for first, _ in left}, {last for _, last in left}
    now = version_timeline(project, version, settings).seconds
    if now <= seconds * (1 + LENGTH_MARGIN):
        return []

    def result(answer: Shorter) -> float:
        cuts = [Cut(first=c.first, last=c.last, reason=CutReason.LENGTH) for c in answer.cuts]
        trial = version.model_copy(update={"cuts": [*version.cuts, *cuts]})
        if len(trial.cut_words) >= len(words):
            return 0
        return version_timeline(project, trial, settings).seconds

    def problems(answer: Shorter) -> list[str]:
        for cut in answer.cuts:
            if cut.first not in starts or cut.last not in ends or cut.first > cut.last:
                return [f"{cut.first} to {cut.last} isn't made of whole sentences"]
        length = result(answer)
        if abs(length - seconds) > seconds * LENGTH_MARGIN:
            return [f"With these cuts it is {length:.0f} seconds long"]
        return []

    material = as_material(
        transcript=[
            {
                "first": first,
                "last": last,
                "seconds": round(words[last - 1].end - words[first - 1].start, 1),
                "words": " ".join(word.text for word in words[first - 1 : last]),
            }
            for first, last in left
        ]
    )
    asked = instructions("video_length", now=round(now), wanted=seconds, over=round(now - seconds))
    answer = ask(provider, Request(asked, Shorter, material), problems)
    wrong_place = any("whole sentences" in problem for problem in answer.problems)
    if wrong_place or result(answer.data) < seconds / 2:
        raise OwnerError("No good way was found to make it that short. Say what should go")
    return [Cut(first=c.first, last=c.last, reason=CutReason.LENGTH) for c in answer.data.cuts]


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
    extra = unsupported_numbers(" ".join([title, *lines]), said)
    if template is Template.NUMBER:
        extra |= unknown_figures(title, said)
    if extra:
        return f"nobody said these figures: {sorted(extra)}"
    return None


def shown_frames(line: Timeline, words: Sequence[Word], span: Span) -> tuple[int, int]:
    """When something attached to these words is on screen, in the result."""
    return line.frame_at(words[span.first - 1].start), line.frame_at(words[span.last - 1].end)


def suggest_visuals(
    provider: Provider, project: Project, version: Version, settings: VideoSettings
) -> tuple[list[Insert], list[Zoom], str]:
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
        return card_problem(title, [""], Template.POINTS, said)

    def problems(plan: Visuals) -> list[str]:
        found = [f"Card {c.title!r}: {why}" for c in plan.cards if (why := problem(c))]
        found += [
            f"Zoom {z.first} to {z.last}: its words don't exist"
            for z in plan.zooms
            if not 1 <= z.first <= z.last <= len(words)
        ]
        if why := cover_problem(plan.cover_title):
            found.append(f"The cover title: {why}")
        return found

    evidence = as_material(transcript=transcript(words, line), cut_words=sorted(version.cut_words))
    language = LANGUAGES.get(project.language, project.language)
    request = Request(
        instructions(
            "video_visuals", most=settings.cards.most, zooms=settings.zoom.most, language=language
        ),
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
    zooms: list[Zoom] = []
    for idea in sorted(plan.zooms, key=lambda zoom: zoom.first) if settings.zoom.suggest else []:
        good = 1 <= idea.first <= idea.last <= len(words)
        if good and len(zooms) < settings.zoom.most and not overlaps(zooms, idea.first, idea.last):
            zooms.append(Zoom(first=idea.first, last=idea.last, scale=settings.zoom.scale))
    return chosen, zooms, "" if cover_problem(plan.cover_title) else plan.cover_title


def overlaps(spans: Sequence[Span], first: int, last: int) -> bool:
    return any(span.first <= last and first <= span.last for span in spans)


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


def quoted(words: Sequence[Word], span: Span) -> str:
    return " ".join(words[number - 1].text for number in span.numbers)


def first_version(
    project: Project,
    settings: VideoSettings,
    provider: Provider | None,
    now: datetime,
    takes: Sequence[Cut] = (),
    seconds: int | None = None,
) -> Version:
    """The first rough cut. Without a provider, only what code can decide."""
    words, rules = project.words, settings.cut
    dropped = {number for cut in takes for number in cut.numbers}
    fillers = [cut for cut in filler_cuts(words, rules) if cut.first not in dropped]
    cuts = [*takes, *fillers]
    gone = {number for cut in cuts for number in cut.numbers}
    changes, most = [], rules.most_cut_share * (len(words) - len(dropped)) - len(fillers)
    for cut in repeat_cuts(words, gone):
        if len(cut.numbers) > most:
            changes.append(f'left the repeat "{quoted(words, cut)}" in: too much would be cut')
            continue
        cuts.append(cut)
        most -= len(cut.numbers)
    version = Version(number=1, made=now, changes=changes, cuts=cuts, captions=settings.captions.on)
    if provider and words:
        if rules.cut_asides:
            version.cuts += aside_cuts(provider, words, version.cut_words, rules, len(dropped))
        if seconds:
            version.cuts += length_cuts(provider, project, version, seconds, settings)
        if settings.cards.suggest:
            version.inserts, version.zooms, version.cover_title = suggest_visuals(
                provider, project, version, settings
            )
    kept = [n for n in range(1, len(words) + 1) if n not in version.cut_words]
    version.cover_word = kept[0] if kept else 1
    return version
