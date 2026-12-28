import os
import socket

import pytest


@pytest.fixture(autouse=True)
def offline_and_without_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("tests must not open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    for name in list(os.environ):
        if name.startswith("SAKET_"):
            monkeypatch.delenv(name)
    # CI sets this. Tests about GitHub set it themselves, so results are the same everywhere.
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
