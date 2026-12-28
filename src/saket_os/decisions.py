"""What the owner has accepted from the feedback report. Only these change future ideas."""

from datetime import date

from pydantic import Field

from saket_os.evidence import Record
from saket_os.store import Store, load, save

PATH = "analytics/decisions.json"  # written on the owner's Mac only


class Decision(Record):
    id: str
    text: str
    accepted: date


class Decisions(Record):
    decisions: list[Decision] = Field(default_factory=list)
    ended: list[str] = Field(default_factory=list)  # stopped, or never accepted


def load_decisions(store: Store) -> Decisions:
    return load(store, PATH, Decisions) or Decisions()


def accepted_decisions(store: Store) -> list[Decision]:
    return load_decisions(store).decisions


def accept(store: Store, decision: Decision) -> None:
    saved = load_decisions(store)
    others = [d for d in saved.decisions if d.id != decision.id]
    ended = [name for name in saved.ended if name != decision.id]
    save(store, PATH, Decisions(decisions=[*others, decision], ended=ended))


def end(store: Store, name: str) -> None:
    saved = load_decisions(store)
    others = [d for d in saved.decisions if d.id != name]
    ended = [*(n for n in saved.ended if n != name), name]
    save(store, PATH, Decisions(decisions=others, ended=ended))
