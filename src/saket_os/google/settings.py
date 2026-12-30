from enum import StrEnum
from pathlib import Path

from saket_os.settings import CONFIG, SettingsModel, load_settings

GOOGLE_FILE = CONFIG / "google.toml"
DRIVE_FILES = "https://www.googleapis.com/auth/drive.file"
DRIVE_READ = "https://www.googleapis.com/auth/drive.readonly"
PHOTOS_PICKED = "https://www.googleapis.com/auth/photospicker.mediaitems.readonly"
# Uploading, and reading which channel it is and what became of a video. Not changing or deleting.
YOUTUBE = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
GMAIL_SEND = "https://www.googleapis.com/auth/gmail.send"


class DriveAccess(StrEnum):
    APP_FILES = "app_files"
    SHARED_INBOX = "shared_inbox"  # the inbox alone is read, through the research reader
    READ_DRIVE = "read_drive"


class GoogleSettings(SettingsModel):
    drive_folder: str
    backup_folder: str
    drive_access: DriveAccess

    @property
    def scopes(self) -> list[str]:
        extra = [DRIVE_READ] if self.drive_access is DriveAccess.READ_DRIVE else []
        return [DRIVE_FILES, GMAIL_SEND, *extra]


def load_google_settings(path: Path = GOOGLE_FILE) -> GoogleSettings:
    return load_settings(path, GoogleSettings)
