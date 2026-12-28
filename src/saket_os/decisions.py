"""What the owner has accepted from the feedback report. Only these change future ideas."""

from datetime import date

from saket_os.evidence import Record
from saket_os.store import Store, load, save

PATH = "analytics/decisions.json"


class Decision(Record):
    id: str
    text: str
    accepted: date


class Decisions(Record):
    decisions: list[Decision]


def accepted_decisions(store: Store) -> list[Decision]:
    saved = load(store, PATH, Decisions)
    return saved.decisions if saved else []


def accept(store: Store, decision: Decision) -> None:
    others = [d for d in accepted_decisions(store) if d.id != decision.id]
    save(store, PATH, Decisions(decisions=[*others, decision]))
