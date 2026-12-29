"""Emails to the owner, and to nobody else."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from saket_os.errors import UncertainError
from saket_os.evidence import Record


@dataclass(frozen=True)
class Attachment:
    name: str
    content: bytes
    kind: str = "application/pdf"


class Alerts(Protocol):
    def send(self, subject: str, body: str, attachment: Attachment | None = None) -> None: ...


class NoAlerts:
    """For offline and dry runs."""

    def send(self, subject: str, body: str, attachment: Attachment | None = None) -> None:
        return None


class AlertState(StrEnum):
    STARTED = "started"  # it may or may not have been sent, so it is never sent again
    SENT = "sent"
    NOT_NEEDED = "not_needed"  # the owner was there


class AlertRecord(Record):
    state: AlertState
    at: datetime


def send_once(
    alerts: Alerts,
    subject: str,
    body: str,
    earlier: AlertRecord | None,
    remember: Callable[[AlertRecord | None], None],
    now: datetime,
    attachment: Attachment | None = None,
) -> None:
    """At most one alert, even if the run stops at any point in here."""
    if earlier is not None:
        return
    remember(AlertRecord(state=AlertState.STARTED, at=now))
    try:
        alerts.send(subject, body, attachment)
    except UncertainError:
        raise
    except Exception:
        remember(None)  # it was refused, so a later run may try again
        raise
    remember(AlertRecord(state=AlertState.SENT, at=now))
