class OwnerError(Exception):
    """An error whose message is written for the owner and is safe in a public log.

    The message must never include text from a source, a model or a credential.
    """
