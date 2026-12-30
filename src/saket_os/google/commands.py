"""`saket google …`: sign in once on this computer, and test it."""

import argparse
import os
import webbrowser
from collections.abc import Callable
from pathlib import Path

from dotenv import set_key

from saket_os.credentials import ENV_FILE, Setting, local_environment, need
from saket_os.errors import OwnerError
from saket_os.google import drive_store, gmail_alerts
from saket_os.google.settings import PHOTOS_PICKED, YOUTUBE, load_google_settings
from saket_os.google.sign_in import sign_in
from saket_os.http import Http
from saket_os.safe_log import Event, log

TEST_FILE = "connection-test/hello.md"


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    google = commands.add_parser("google", help="sign in to Google Drive and Gmail")
    actions = google.add_subparsers(required=True)
    start = actions.add_parser("sign-in", help="open the browser once and save the sign-in")
    only = start.add_mutually_exclusive_group()
    only.add_argument(
        "--photos", action="store_true", help="only for picking files in Google Photos"
    )
    only.add_argument("--youtube", action="store_true", help="only for uploading to YouTube")
    start.set_defaults(run=run_sign_in)
    test = actions.add_parser("test", help="write one test file to Drive and send one test alert")
    test.set_defaults(run=run_test)


def _open(url: str) -> None:
    print("Opening your browser. If nothing happens, open this address yourself:")
    print(url)
    webbrowser.open(url)


def save_refresh_token(
    token: str, path: Path, setting: Setting = Setting.GOOGLE_REFRESH_TOKEN
) -> None:
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    set_key(path, setting, token, quote_mode="never")


def run_sign_in(
    options: argparse.Namespace,
    ask: Callable[..., str] = sign_in,
    env_file: Path = ENV_FILE,
) -> int:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        raise OwnerError("Sign in on your own computer, not on GitHub")
    environment = local_environment(os.environ, env_file)
    why = "It comes from your Google Cloud project"
    client = need(Setting.GOOGLE_CLIENT_ID, environment, why)
    secret = need(Setting.GOOGLE_CLIENT_SECRET, environment, why)
    # A sign-in for each use, so that none can do what another is for.
    photos, youtube = getattr(options, "photos", False), getattr(options, "youtube", False)
    scopes, setting = load_google_settings().scopes, Setting.GOOGLE_REFRESH_TOKEN
    if photos:
        scopes, setting = [PHOTOS_PICKED], Setting.GOOGLE_PHOTOS_TOKEN
    elif youtube:
        scopes, setting = YOUTUBE, Setting.YOUTUBE_UPLOAD_TOKEN
    token = ask(client, secret, scopes, _open, Http("Google sign-in"))
    save_refresh_token(token, env_file, setting)
    log(Event.GOOGLE, signed_in=True, photos=photos, youtube=youtube)
    return 0


def run_test(_options: argparse.Namespace) -> int:
    environment = local_environment(os.environ)
    store, alerts = drive_store(environment), gmail_alerts(environment)
    store.write(TEST_FILE, b"Saket OS can write here.\n")
    readable = store.read(TEST_FILE) is not None
    alerts.send("Saket OS connection test", f"Open it: {store.link('connection-test')}\n")
    log(Event.GOOGLE, drive_file_written_and_read=readable, alert_sent=True)
    return 0 if readable else 1
