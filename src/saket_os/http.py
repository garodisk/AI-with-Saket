"""One small client for the services we have an account with. web.py reads untrusted pages."""

import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import truststore

from saket_os.errors import ServiceError, UncertainError

TRY_AGAIN = {429, 500, 502, 503, 504}
LONGEST_WAIT_SECONDS = 60.0


def trusted_certificates() -> ssl.SSLContext:
    """The computer's own list, so that a managed network's certificate works without
    turning verification off."""
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def _client() -> httpx.Client:
    return httpx.Client(
        verify=trusted_certificates(),
        timeout=httpx.Timeout(60, connect=15),
        headers={"User-Agent": "saket-os"},
    )


@dataclass
class Http:
    service: str
    client: httpx.Client = field(default_factory=_client)
    sleep: Callable[[float], None] = time.sleep
    attempts: int = 4
    repeats: int = 0  # requests sent again so far, for the record of what was used

    def send(
        self,
        method: str,
        url: str,
        *,
        repeatable: bool = True,
        accept: frozenset[int] = frozenset(),
        **options: Any,
    ) -> httpx.Response:
        """Sends a request. `repeatable=False` is for anything that must not happen twice.

        Raises an error that never contains the response, which could hold private text.
        """
        for attempt in range(1, self.attempts + 1):
            last = attempt == self.attempts or not repeatable
            try:
                response = self.client.request(method, url, **options)
            except httpx.ConnectError:
                if attempt == self.attempts:
                    raise ServiceError(self.service, "couldn't be reached") from None
                self._pause(2.0**attempt)
                continue
            except httpx.HTTPError:
                if not repeatable:
                    raise UncertainError(
                        self.service, "didn't answer, so the request may have gone through"
                    ) from None
                if last:
                    raise ServiceError(self.service, "didn't answer") from None
                self._pause(2.0**attempt)
                continue
            if response.is_success or response.status_code in accept:
                return response
            if response.status_code in TRY_AGAIN and not last:
                self._pause(self._wait(response, attempt))
                continue
            if not repeatable and response.status_code >= 500:
                raise UncertainError(
                    self.service,
                    "failed, so the request may have gone through",
                    response.status_code,
                )
            raise ServiceError(self.service, "refused the request", response.status_code)
        raise AssertionError("the last attempt always returns or raises")

    def json(self, method: str, url: str, **options: Any) -> dict[str, Any]:
        response = self.send(method, url, **options)
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            if options.get("repeatable") is False:
                raise UncertainError(
                    self.service, "sent an unreadable answer, so the request may have gone through"
                )
            raise ServiceError(self.service, "sent something that isn't a JSON object")
        return body

    def download(self, url: str, to: Path, **options: Any) -> None:
        """Saves a file piece by piece, so that a long video doesn't have to fit in memory."""
        unfinished = to.with_name(f"{to.name}.part")
        for attempt in range(1, self.attempts + 1):
            status = None
            try:
                with self.client.stream("GET", url, **options) as response:
                    if response.is_success:
                        with unfinished.open("wb") as file:
                            for piece in response.iter_bytes():
                                file.write(piece)
                        unfinished.replace(to)
                        return
                    status = response.status_code
            except httpx.HTTPError:
                pass
            if attempt == self.attempts or (status and status not in TRY_AGAIN):
                raise ServiceError(self.service, "couldn't send a file", status)
            self.sleep(2.0**attempt)

    def _pause(self, seconds: float) -> None:
        self.repeats += 1
        self.sleep(seconds)

    def _wait(self, response: httpx.Response, attempt: int) -> float:
        asked = response.headers.get("Retry-After", "")
        wait = float(asked) if asked.isdigit() else 2.0**attempt
        return min(wait, LONGEST_WAIT_SECONDS)


def bearer(token: str) -> Mapping[str, str]:
    return {"Authorization": f"Bearer {token}"}
