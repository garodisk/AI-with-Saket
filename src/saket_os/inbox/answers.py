"""The shape a model must answer in when it splits a note."""

from enum import StrEnum

from saket_os.evidence import Record


class StatementKind(StrEnum):
    OPINION = "opinion"
    EXPERIENCE = "experience"
    FACT = "fact"


class Statement(Record):
    quote: str
    text: str
    kind: StatementKind


class NoteParts(Record):
    title: str
    statements: list[Statement]
