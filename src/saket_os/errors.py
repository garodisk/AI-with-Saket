class OwnerError(Exception):
    """An error whose message is written for the owner and is safe in a public log.

    The message must never include text from a source, a model or a credential.
    """


class MissingError(OwnerError):
    """A credential that this command needs isn't set here."""


class ServiceError(OwnerError):
    """An outside service refused a request or couldn't be reached."""

    def __init__(self, service: str, problem: str, status: int | None = None) -> None:
        super().__init__(f"{service} {problem}" + (f" (HTTP {status})" if status else ""))
        self.status = status

    @property
    def for_good(self) -> bool:
        """It refused this one thing. Not the sign-in, too many requests or an outage."""
        return 400 <= (self.status or 0) < 500 and self.status not in (401, 429)


class NotSentError(ServiceError):
    """The request certainly never left, so sending it again is safe."""


class UncertainError(ServiceError):
    """The request may or may not have been carried out, so it must not simply be sent again."""
