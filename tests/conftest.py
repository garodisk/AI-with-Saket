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
