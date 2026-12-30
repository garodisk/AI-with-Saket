"""What the system knows and where it came from. Every workflow that states facts uses these."""

import hashlib
import json
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

from saket_os.web import canonical_url


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceKind(StrEnum):
    OFFICIAL = "official"
    REPOSITORY = "repository"
    RESEARCH = "research"
    NEWS = "news"
    COMMUNITY = "community"
    VIDEO = "video"
    WEB = "web"
    ORIGIN = "origin"  # where the news came from: a page that a chosen article links to
    X_POST = "x_post"
    INSTAGRAM = "instagram"  # about how things are presented, never news
    OWNER = "owner"  # the owner's own note or voice memo


class Access(StrEnum):
    """How we know what a source says."""

    FULL_TEXT = "full_text"
    FEED_SUMMARY = "feed_summary"
    TOOL_EXPORT = "tool_export"  # another tool's report, brought in by the owner
    PRIVATE_EXPORT = "private_export"  # the same, about what the owner saved for themselves
    MODEL_NOTES = "model_notes"  # a model watched the video. Not a transcript
    API_POST = "api_post"  # X itself sent the post and its numbers
    CITED_POST = "cited_post"  # the search tool listed this post as its source
    OWN_WORDS = "own_words"  # the owner wrote or said it
    REPORTED_POST = "reported_post"  # a model reported it and nothing confirms it


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Nature(StrEnum):
    FACT = "fact"
    OPINION = "opinion"
    FORECAST = "forecast"


class Source(Record):
    id: str
    url: str
    title: str
    publisher: str
    author: str
    published: datetime | None
    observed: datetime
    kind: SourceKind
    access: Access
    text: str

    @property
    def is_open(self) -> bool:
        """Not something the owner saved for themselves."""
        return self.access is not Access.PRIVATE_EXPORT


class Claim(Record):
    id: str
    text: str
    source_id: str
    quote: str
    confidence: Confidence
    caveat: str
    event: str
    nature: Nature = Nature.FACT


class Passage(Record):
    """One paragraph. It either rests on claims or is marked as interpretation."""

    text: str
    claim_ids: list[str]


def source_id(url: str) -> str:
    return "s-" + hashlib.sha256(canonical_url(url).encode()).hexdigest()[:10]


def claim_id(source: str, text: str) -> str:
    return "c-" + hashlib.sha256(f"{source}\n{text}".encode()).hexdigest()[:10]


def as_material(**parts: Any) -> str:
    """Evidence for a model, as JSON, so that text can't pretend to be structure."""

    def plain(value: Any) -> Any:
        if isinstance(value, BaseModel):
            return value.model_dump(mode="json")
        if isinstance(value, Mapping):
            return {str(key): plain(item) for key, item in value.items()}
        if isinstance(value, list | tuple):
            return [plain(item) for item in value]
        return value

    return json.dumps(plain(parts), ensure_ascii=False, default=str).replace("</", "<\\/")


_SAME = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"}
)


def normalized(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_SAME)).strip().casefold()


def mentions(text: str, words: Collection[str]) -> int:
    """How many of the words are in the text, as whole words."""
    plain = normalized(text)
    return sum(bool(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", plain)) for word in words)


def is_quoted(quote: str, text: str) -> bool:
    """Whether the words are really in the source, ignoring case, spacing and curly quotes."""
    wanted = normalized(quote).strip(" .\u2026\"'")
    return len(wanted.split()) >= 3 and wanted in normalized(text)


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


_AMOUNT = re.compile(
    r"[$\u20ac\u20b9\u00a3]\s?(\d)\b(?!\.\d)"
    r"|\b(\d)\s?(?:%|(?:x|k|times|percent|thousand|million|billion|trillion|lakh|crore)\b)",
    re.IGNORECASE,
)


def numbers(text: str) -> set[str]:
    return {match.replace(",", "") for match in _NUMBER.findall(text)}


def unsupported_numbers(text: str, support: Iterable[str]) -> set[str]:
    """Figures in a text that none of its support contains.

    A lone digit, as in "3 steps", is let through unless it is an amount, as in "5x" or "$9".
    """
    known = set().union(*(numbers(part) for part in support))
    amounts = {before or after for before, after in _AMOUNT.findall(text)}
    return {number for number in numbers(text) - known if len(number) > 1 or number in amounts}


DIGITS_IN_WORDS = {
    word: str(value)
    for value, words in enumerate(
        (
            "zero shunya",
            "one ek \u090f\u0915",
            "two do \u0926\u094b",
            "three teen \u0924\u0940\u0928",
            "four char chaar \u091a\u093e\u0930",
            "five panch paanch \u092a\u093e\u0902\u091a \u092a\u093e\u0901\u091a",
            "six chhah chhe \u091b\u0939",
            "seven saat \u0938\u093e\u0924",
            "eight aath \u0906\u0920",
            "nine nau \u0928\u094c",
        )
    )
    for word in words.split()
}


def unknown_figures(text: str, support: Iterable[str]) -> set[str]:
    """Every figure that the support lacks, a lone digit too: for charts and large numbers."""
    parts = list(support)
    known = set().union(*(numbers(part) for part in parts))
    said = {word.strip(".,!?:;\u0964") for part in parts for word in part.casefold().split()}
    return numbers(text) - known - {DIGITS_IN_WORDS[word] for word in said & set(DIGITS_IN_WORDS)}


def passage_problems(passages: Sequence[Passage], claims: Mapping[str, Claim]) -> list[str]:
    problems = []
    for number, passage in enumerate(passages, start=1):
        unknown = [name for name in passage.claim_ids if name not in claims]
        if unknown:
            problems.append(f"Paragraph {number} cites claims that don't exist: {unknown}")
            continue
        cited = [claims[name] for name in passage.claim_ids]
        extra = unsupported_numbers(passage.text, [f"{c.text} {c.quote}" for c in cited])
        if extra:
            problems.append(
                f"Paragraph {number} has figures that its cited claims don't contain: "
                f"{sorted(extra)}. Cite the claim that has them, or remove them"
            )
    return problems


def supported(passages: Sequence[Passage], claims: Mapping[str, Claim]) -> list[Passage]:
    """The passages that pass, for use after a model has already had its second chance."""
    return [passage for passage in passages if not passage_problems([passage], claims)]


REMOVED = "[figure removed]"


IDS = {"claim_ids", "source_id"}  # names, not text, though they have digits


def loose_texts(value: Any) -> Iterable[str]:
    """Every text outside a passage. Passages have their own, stricter check."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from loose_texts(item)
    elif isinstance(value, dict) and "claim_ids" in value and "text" in value:
        return
    elif isinstance(value, dict):
        for name, item in value.items():
            if name not in IDS:
                yield from loose_texts(item)


def loose_figures(answer: BaseModel, claims: Mapping[str, Claim], own_words: str = "") -> set[str]:
    """Figures in titles, headings and suggestions that no claim and no word of the owner has."""
    support = [f"{claim.text} {claim.quote} {claim.caveat}" for claim in claims.values()]
    support.append(own_words)
    texts = loose_texts(answer.model_dump(mode="json"))
    return set().union(*(unsupported_numbers(text, support) for text in texts))


def without_loose_figures[Model: BaseModel](
    answer: Model, claims: Mapping[str, Claim], own_words: str = ""
) -> Model:
    """Replaces them where they stand, so that the owner sees something was taken out."""
    figures = loose_figures(answer, claims, own_words)
    if not figures:
        return answer
    return rewritten(
        answer,
        lambda text: _NUMBER.sub(
            lambda m: REMOVED if m[0].replace(",", "") in figures else m[0], text
        ),
    )


def rewritten[Model: BaseModel](answer: Model, change: Callable[[str], str]) -> Model:
    """The answer with every text outside a passage changed."""

    def clean(value: Any) -> Any:
        if isinstance(value, str):
            return change(value)
        if isinstance(value, list):
            return [clean(item) for item in value]
        if isinstance(value, dict) and not ("claim_ids" in value and "text" in value):
            return {k: v if k in IDS else clean(v) for k, v in value.items()}
        return value

    return type(answer).model_validate(clean(answer.model_dump(mode="json")))


_MARKDOWN_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_BARE_LINK = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)


def without_links[Model: BaseModel](answer: Model) -> Model:
    """Removes every address a model wrote. Code adds the links, from the evidence."""

    def clean(value: Any) -> Any:
        if isinstance(value, str):
            return _BARE_LINK.sub("", _MARKDOWN_LINK.sub(r"\1", value)).strip()
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items()}
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value

    return type(answer).model_validate(clean(answer.model_dump(mode="json")))
