"""One small client for the services we have an account with. web.py reads untrusted pages."""

import re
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
# Google says "too much" with a 403 as well, and only the reason in the answer tells it apart.
LIMITED = re.compile(r"rate_?limit|limit_?exceeded|quota|resource_?exhausted", re.IGNORECASE)
PIECE = 32 * 256 * 1024  # Google takes uploads in multiples of 256 KiB
CARRY_ON = 308  # "Resume Incomplete", in Google's uploads
LONGEST_WAIT_SECONDS = 60.0
MOST_MOVES = 5  # from one address to the next, for one file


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
            raise ServiceError(
                self.service, "refused the request", response.status_code, _is_limited(response)
            )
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

    def download(
        self,
        url: str,
        to: Path,
        onward: Callable[[str], bool] = lambda _: False,
        **options: Any,
    ) -> None:
        """Saves a file piece by piece, so that a long video doesn't have to fit in memory.

        After a break it asks for the rest, if the service can tell that the file is the same one.
        `onward` says which other addresses the service may send us to. They get the same headers.
        """
        moves = 0
        unfinished = to.with_name(f"{to.name}.part")
        unfinished.unlink(missing_ok=True)
        same, headers = "", dict(options.pop("headers", {}))
        attempt = 1
        while True:
            status, limited = None, False
            there = unfinished.stat().st_size if unfinished.exists() else 0
            rest = {"Range": f"bytes={there}-", "If-Range": same} if there and same else {}
            try:
                with self.client.stream("GET", url, headers=headers | rest, **options) as response:
                    if response.is_success:
                        begins = response.headers.get("Content-Range", "")
                        goes_on = response.status_code == 206 and begins.startswith(
                            f"bytes {there}-"
                        )
                        if response.status_code == 206 and not goes_on:
                            raise ServiceError(self.service, "sent the wrong part of a file")
                        tag = response.headers.get("ETag", "")
                        same = "" if tag.startswith("W/") else tag
                        with unfinished.open("ab" if goes_on else "wb") as file:
                            for piece in response.iter_bytes():
                                file.write(piece)
                        unfinished.replace(to)
                        return
                    status = response.status_code
                    if status == 403:
                        response.read()
                        limited = _is_limited(response)
                    if response.has_redirect_location and moves < MOST_MOVES:
                        place = str(response.url.join(response.headers["Location"]))
                        if not onward(place):
                            raise ServiceError(self.service, "sent us to an unknown address")
                        url, moves = place, moves + 1
                        continue
            except (httpx.HTTPError, httpx.InvalidURL):
                pass
            if attempt == self.attempts or (status and status not in TRY_AGAIN):
                raise ServiceError(self.service, "couldn't send a file", status, limited)
            self.sleep(2.0**attempt)
            attempt += 1

    def upload(
        self,
        session: str,
        file: Path,
        headers: Callable[[], Mapping[str, str]],
        goes_on: bool = False,
    ) -> Any:
        """Sends a file to a Google upload session, and carries on where a break left it.

        `goes_on` is for a session that may hold a part already. Its address is a key of its own,
        so it is never shown.
        """
        total, sent, failures, asking = file.stat().st_size, 0, 0, goes_on
        with file.open("rb") as content:
            while True:
                content.seek(sent)
                piece = b"" if asking else content.read(PIECE)
                part = f"{sent}-{sent + len(piece) - 1}" if piece else "*"
                try:
                    response = self.client.put(
                        session,
                        content=piece,
                        headers={**headers(), "Content-Range": f"bytes {part}/{total}"},
                    )
                    status = response.status_code
                except httpx.HTTPError:
                    status = None
                if status in (200, 201):
                    return response.json()
                if status == CARRY_ON:
                    arrived = _arrived(response)
                    moved, first, sent = arrived > sent, asking and not failures, arrived
                    asking = False
                    if moved or first:
                        failures = 0
                        continue
                elif status is not None and status not in TRY_AGAIN:
                    raise ServiceError(self.service, "refused a file", status)
                else:
                    asking = True  # what arrived isn't known, so the next request asks
                failures += 1
                if failures >= self.attempts:
                    raise ServiceError(self.service, "couldn't take a whole file", status)
                self._pause(2.0**failures)

    def _pause(self, seconds: float) -> None:
        self.repeats += 1
        self.sleep(seconds)

    def _wait(self, response: httpx.Response, attempt: int) -> float:
        asked = response.headers.get("Retry-After", "")
        wait = float(asked) if asked.isdigit() else 2.0**attempt
        return min(wait, LONGEST_WAIT_SECONDS)


def _is_limited(response: httpx.Response) -> bool:
    return response.status_code == 403 and bool(LIMITED.search(response.text[:5000]))


def _arrived(response: httpx.Response) -> int:
    """How much the service has: "bytes=0-524287" is 524288 bytes, and nothing means none."""
    _, _, last = response.headers.get("Range", "").rpartition("-")
    return int(last) + 1 if last.isdigit() else 0


def bearer(token: str) -> Mapping[str, str]:
    return {"Authorization": f"Bearer {token}"}
