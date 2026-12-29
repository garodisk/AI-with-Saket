"""Google Drive, Gmail and Google Photos over their REST APIs, signed in as the owner."""

from collections.abc import Mapping

from saket_os.credentials import Setting, need
from saket_os.google.drive import DriveStore
from saket_os.google.gmail import GmailAlerts
from saket_os.google.photos import GooglePhotos
from saket_os.google.settings import load_google_settings
from saket_os.google.sign_in import Access
from saket_os.http import Http


def google_access(environment: Mapping[str, str]) -> Access:
    why = "Google Drive and Gmail need it"
    return Access(
        client_id=need(Setting.GOOGLE_CLIENT_ID, environment, why),
        client_secret=need(Setting.GOOGLE_CLIENT_SECRET, environment, why),
        refresh_token=need(Setting.GOOGLE_REFRESH_TOKEN, environment, why),
        http=Http("Google sign-in"),
    )


def photo_picker(environment: Mapping[str, str]) -> GooglePhotos:
    why = "Google Photos needs it"
    access = Access(
        client_id=need(Setting.GOOGLE_CLIENT_ID, environment, why),
        client_secret=need(Setting.GOOGLE_CLIENT_SECRET, environment, why),
        refresh_token=need(Setting.GOOGLE_PHOTOS_TOKEN, environment, why),
        http=Http("Google sign-in"),
        again="saket google sign-in --photos",
    )
    return GooglePhotos(access, Http("Google Photos"))


def drive_store(environment: Mapping[str, str]) -> DriveStore:
    return DriveStore(
        google_access(environment), Http("Google Drive"), load_google_settings().drive_folder
    )


def gmail_alerts(environment: Mapping[str, str]) -> GmailAlerts:
    recipient = need(Setting.ALERT_EMAIL, environment, "Alerts go to this address")
    return GmailAlerts(google_access(environment), Http("Gmail"), recipient)
