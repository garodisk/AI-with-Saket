"""What the owner asked us to remember. Private, and read by every step that writes for them."""

from datetime import date

from pydantic import Field

from saket_os.asking import voice
from saket_os.errors import OwnerError
from saket_os.evidence import Record
from saket_os.store import Store, load, save

PATH = "preferences.json"
LONGEST = 500  # one preference is a sentence or two, not a document
MOST = 50
INTRODUCTION = (
    "The owner's lasting preferences. Follow each one that fits this piece. What the owner asks "
    "for now comes first, and no preference changes what counts as a fact or a source:"
)


class Preference(Record):
    id: str
    text: str
    since: date


class Preferences(Record):
    kept: list[Preference] = Field(default_factory=list)
    last_number: int = 0  # so that a removed one's name isn't given to another


def load_preferences(store: Store) -> Preferences:
    return load(store, PATH, Preferences) or Preferences()


def preferences_text(store: Store) -> str:
    kept = load_preferences(store).kept
    return "\n".join([INTRODUCTION, *(f"- {item.text}" for item in kept)]) if kept else ""


def owners_voice(store: Store) -> str:
    """The public voice file, then what the owner asked us to remember."""
    return "\n\n".join(filter(None, [voice(), preferences_text(store)]))


def checked(text: str) -> str:
    text = " ".join(text.split())
    if not text or len(text) > LONGEST:
        raise OwnerError(f"A preference has between 1 and {LONGEST} characters")
    return text


def add(store: Store, text: str, today: date) -> Preference:
    saved, text = load_preferences(store), checked(text)
    for item in saved.kept:
        if item.text.casefold() == text.casefold():
            return item
    if len(saved.kept) >= MOST:
        raise OwnerError(f"There are already {MOST} preferences. Remove one first")
    number = saved.last_number + 1
    new = Preference(id=f"p-{number}", text=text, since=today)
    save(store, PATH, Preferences(kept=[*saved.kept, new], last_number=number))
    return new


def change(store: Store, name: str, text: str | None) -> None:
    """Gives one new words, or removes it when there are none."""
    saved = load_preferences(store)
    if name not in {item.id for item in saved.kept}:
        raise OwnerError("There is no preference with that name. See `saket preferences list`")
    kept = [
        item.model_copy(update={"text": checked(text)}) if text and item.id == name else item
        for item in saved.kept
        if text is not None or item.id != name
    ]
    save(store, PATH, saved.model_copy(update={"kept": kept}))
