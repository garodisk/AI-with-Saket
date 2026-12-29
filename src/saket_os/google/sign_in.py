"""Google's sign-in for a desktop app: once in a browser, then a refresh token forever after."""

import base64
import hashlib
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from saket_os.errors import OwnerError, ServiceError
from saket_os.http import Http, bearer

SIGN_IN = "https://accounts.google.com/o/oauth2/v2/auth"
TOKENS = "https://oauth2.googleapis.com/token"
RENEW_EARLY_SECONDS = 120


@dataclass
class Access:
    """Short-lived access tokens, renewed when needed."""

    client_id: str
    client_secret: str = field(repr=False)
    refresh_token: str = field(repr=False)
    http: Http
    clock: Callable[[], float] = time.monotonic
    again: str = "saket google sign-in"  # the command that renews it
    _token: str = field(default="", repr=False)
    _until: float = 0

    def headers(self) -> dict[str, str]:
        if not self._token or self.clock() >= self._until:
            self._renew()
        return dict(bearer(self._token))

    def _renew(self) -> None:
        response = self.http.send(
            "POST",
            TOKENS,
            accept=frozenset({400, 401}),
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if not response.is_success:
            raise OwnerError(
                f"The Google sign-in has expired or was removed. Run `{self.again}` again, "
                "and update the secret on GitHub"
            )
        answer = response.json()
        self._token = answer["access_token"]
        self._until = self.clock() + float(answer["expires_in"]) - RENEW_EARLY_SECONDS


@dataclass
class Attempt:
    """One sign-in in progress, protected against a forged answer."""

    client_id: str
    redirect: str
    scopes: list[str]
    state: str = field(default_factory=lambda: secrets.token_urlsafe(24), repr=False)
    verifier: str = field(default_factory=lambda: secrets.token_urlsafe(64), repr=False)

    @property
    def url(self) -> str:
        digest = hashlib.sha256(self.verifier.encode()).digest()
        return f"{SIGN_IN}?" + urlencode(
            {
                "client_id": self.client_id,
                "redirect_uri": self.redirect,
                "response_type": "code",
                "scope": " ".join(self.scopes),
                "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
                "code_challenge_method": "S256",
                "state": self.state,
                "access_type": "offline",
                "prompt": "consent",
            }
        )

    def code_from(self, path: str) -> str:
        answer = parse_qs(urlsplit(path).query)
        if not secrets.compare_digest(answer.get("state", [""])[0], self.state):
            raise OwnerError("The answer didn't come from this sign-in. Try again")
        if "code" not in answer:
            raise OwnerError("Google didn't allow the sign-in")
        return answer["code"][0]

    def refresh_token(self, code: str, client_secret: str, http: Http) -> str:
        answer = http.json(
            "POST",
            TOKENS,
            data={
                "client_id": self.client_id,
                "client_secret": client_secret,
                "code": code,
                "code_verifier": self.verifier,
                "grant_type": "authorization_code",
                "redirect_uri": self.redirect,
            },
        )
        granted = set(str(answer.get("scope", "")).split())
        if missing := set(self.scopes) - granted:
            names = ", ".join(sorted(scope.rsplit("/", 1)[-1] for scope in missing))
            raise OwnerError(f"The sign-in left out a permission: {names}. Tick every box")
        if not answer.get("refresh_token"):
            raise ServiceError("Google sign-in", "gave no refresh token")
        return str(answer["refresh_token"])


def sign_in(
    client_id: str, client_secret: str, scopes: list[str], show: Callable[[str], None], http: Http
) -> str:
    """Opens the browser, waits for the answer on this computer and returns a refresh token."""
    answers: list[str] = []

    class Answer(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if urlsplit(self.path).path != "/":
                self.send_error(404)
                return
            answers.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"You can close this tab and go back to the terminal.")

        def log_message(self, format: str, *args: object) -> None:
            return  # the address holds a one-time code

    with HTTPServer(("127.0.0.1", 0), Answer) as server:
        attempt = Attempt(client_id, f"http://127.0.0.1:{server.server_port}", scopes)
        show(attempt.url)
        while not answers:
            server.handle_request()
    return attempt.refresh_token(attempt.code_from(answers[0]), client_secret, http)
