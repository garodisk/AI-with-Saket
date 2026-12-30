"""Reads what the owner shared with a service account, and nothing else in their Drive.

There is no key to keep or lose. The owner's own `gcloud` sign-in asks Google for a token that
only reads Drive, as the service account, and that ends after minutes.
"""

import os
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from saket_os.errors import OwnerError, ServiceError
from saket_os.google.settings import DRIVE_READ
from saket_os.http import Http, bearer

ADDRESS = "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts"
LASTS_SECONDS = 900
RENEW_EARLY_SECONDS = 60


def gcloud_token() -> str:
    """The owner's own short-lived token. Never saved, and never shown."""
    kept = {name: os.environ[name] for name in ("HOME", "PATH") if name in os.environ}
    try:
        done = subprocess.run(
            ["gcloud", "auth", "print-access-token"],  # noqa: S607
            env=kept,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except FileNotFoundError:
        raise OwnerError("The gcloud command isn't installed. See docs/SETUP.md") from None
    except subprocess.TimeoutExpired:
        raise OwnerError("gcloud took too long to answer") from None
    if done.returncode != 0 or not done.stdout.strip():
        raise OwnerError("gcloud isn't signed in. Run `gcloud auth login`")
    return done.stdout.strip()


@dataclass
class LentAccess:
    account: str  # the service account's address
    http: Http
    own_token: Callable[[], str] = field(default=gcloud_token, repr=False)
    clock: Callable[[], float] = time.monotonic
    _token: str = field(default="", repr=False)
    _until: float = 0

    def headers(self) -> dict[str, str]:
        if not self._token or self.clock() >= self._until:
            self._token = self._ask()
            self._until = self.clock() + LASTS_SECONDS - RENEW_EARLY_SECONDS
        return dict(bearer(self._token))

    def _ask(self) -> str:
        try:
            answer = self.http.json(
                "POST",
                f"{ADDRESS}/{self.account}:generateAccessToken",
                headers=bearer(self.own_token()),
                json={"scope": [DRIVE_READ], "lifetime": f"{LASTS_SECONDS}s"},
            )
        except ServiceError as error:
            if error.status not in {403, 404}:
                raise
            raise OwnerError(
                "Google didn't lend the research reader's access. Check its address, and that "
                "your account may create tokens for it: see docs/SETUP.md"
            ) from None
        return str(answer["accessToken"])
