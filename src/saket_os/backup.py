"""`saket backup …`: copies for another computer or a bad day. They never hold a credential.

Each backup is a new folder. An older one is never changed or deleted.
"""

import argparse
import hashlib
import os
import subprocess
import tempfile
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from saket_os.credentials import Setting, local_environment
from saket_os.editions import NEW_YORK
from saket_os.errors import OwnerError
from saket_os.google import google_access
from saket_os.google.drive import FOLDER_TYPE, DriveStore, quoted
from saket_os.google.settings import load_google_settings
from saket_os.http import Http
from saket_os.safe_log import Event, PublicId, log, show_private
from saket_os.store import LocalStore, Store

BRANCH = "main"
CODE, PRIVATE = "code", "private"
KEPT = ("data", ".private")  # what Git doesn't have, except credentials and installed packages
# What the program writes for itself, and pictures. A recording of any kind isn't among them.
TEXTS = {".json", ".jsonl", ".md", ".txt", ".html", ".css", ".csv", ".srt", ".toml"}
PICTURES = {".svg", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif"}
# Settings that may stand in a private note. Every other one is a credential.
NOT_SECRET = {
    Setting.ALERT_EMAIL,
    Setting.CODEX_LOGIN_DIR,
    Setting.DRIVE_INBOX_FOLDER,
    Setting.GOOGLE_CLIENT_ID,
    Setting.RESEARCH_FOLDER,
    Setting.RESEARCH_READER,
}
SHORTEST_KEY = 12
CHECKSUMS = "CHECKSUMS.txt"  # written last, so a backup without it was cut off
START = """# A backup of AI with Saket's code

Branch `main`, commit `{commit}`, packed on {day}.

- `{name}.zip`: every file of that commit.
- `{name}.bundle`: the same, with the whole Git history. It works without GitHub.
- `{checksums}`: to see that everything arrived whole: `shasum -a 256 -c {checksums}`

No credentials, recordings, research or drafts are in it. Normally you don't need it: clone the
project from GitHub. `docs/MIGRATION.md` has every step for Mac, Windows and the cloud.

To start from here:

    git clone {name}.bundle AI-with-Saket
    cd AI-with-Saket
    git remote set-url origin https://github.com/garodisk/AI-with-Saket.git
"""


@dataclass
class BackupDrive(DriveStore):
    """The folder in Drive for backups. The program made it, so it can see it."""

    def _root(self) -> str:
        if "" not in self._ids:
            name = self.folder_name
            found = self._search(f"name = {quoted(name)} and mimeType = {quoted(FOLDER_TYPE)}")
            self._ids[""] = found[0]["id"] if found else self._create(name, None, FOLDER_TYPE)
        return self._ids[""]


@dataclass
class Backups:
    """Packs in a throwaway folder, checks, copies, and then reads the copy back."""

    store: Store
    project: Path = field(default_factory=Path.cwd)
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    keys: Sequence[str] = field(default=(), repr=False)  # the owner's own, never to be found

    def code(self) -> tuple[str, bool]:
        """What is on `main` on GitHub now. Gives the folder, and whether it is new."""
        self._git("fetch", "--quiet", "origin", BRANCH)
        commit = self._git("rev-parse", "FETCH_HEAD").strip()
        for earlier in self.store.names(CODE):
            whole = self.store.read(f"{CODE}/{earlier}/{CHECKSUMS}") is not None
            if whole and earlier.endswith(f"-{commit[:12]}"):
                return f"{CODE}/{earlier}", False
        day = f"{self.now().astimezone(NEW_YORK):%Y-%m-%d}"
        name = f"ai-with-saket-{day}-{commit[:12]}"
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
            folder = Path(place)
            files = [folder / f"{name}.zip", folder / f"{name}.bundle", folder / "START-HERE.md"]
            packed, history, start = files
            self._git(
                "archive", "--format=zip", "--prefix=ai-with-saket/", f"--output={packed}", commit
            )
            self._bundle(commit, history, folder / "history")
            self._same_as_git(packed, commit)
            self._without_secrets(packed)
            words = START.format(commit=commit, day=day, name=name, checksums=CHECKSUMS)
            start.write_text(words, encoding="utf-8")
            self._keep(f"{CODE}/{day}-{commit[:12]}", files)
        return f"{CODE}/{day}-{commit[:12]}", True

    def private(self) -> tuple[str, int]:
        """What exists only on this computer. Gives the folder, and how many files it leaves out."""
        moment = f"{self.now().astimezone(NEW_YORK):%Y-%m-%d-%H%M%S}"
        left_out = 0
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
            packed = Path(place) / f"private-{moment}.zip"
            with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as pack:
                for file in sorted(f for part in KEPT for f in (self.project / part).rglob("*")):
                    if file.is_symlink() or not file.is_file() or file.name == ".DS_Store":
                        continue
                    if file.name.startswith(".env") or file.name == "one-at-a-time":
                        continue
                    if file.suffix.lower() in TEXTS | PICTURES:
                        pack.write(file, file.relative_to(self.project))
                    else:
                        left_out += 1
            if not zipfile.ZipFile(packed).namelist():
                raise OwnerError("There is nothing private on this computer to keep")
            self._without_secrets(packed)
            self._keep(f"{PRIVATE}/{moment}", [packed])
        return f"{PRIVATE}/{moment}", left_out

    def _keep(self, folder: str, files: Sequence[Path]) -> None:
        sums = {file.name: sha256(file) for file in files}
        for file in files:
            self.store.write_file(f"{folder}/{file.name}", file)
            back = file.with_name(f"{file.name}.back")
            if not self.store.fetch_file(f"{folder}/{file.name}", back) or (
                sha256(back) != sums[file.name]
            ):
                raise OwnerError(f"{file.name} didn't arrive whole. Run the command again")
            back.unlink()
        listed = "".join(f"{total}  {name}\n" for name, total in sums.items())
        self.store.write(f"{folder}/{CHECKSUMS}", listed.encode())

    def _bundle(self, commit: str, to: Path, work: Path) -> None:
        """Through a new repository, so that it holds `main` and no other branch."""
        self._git("init", "--quiet", "--bare", f"--initial-branch={BRANCH}", str(work))
        there = ("--git-dir", str(work))
        source = self._git("rev-parse", "--absolute-git-dir").strip()
        self._git(*there, "fetch", "--quiet", source, f"{commit}:refs/heads/{BRANCH}")
        self._git(*there, "bundle", "create", "--quiet", str(to), "HEAD", BRANCH)
        if f"{commit} refs/heads/{BRANCH}" not in self._git("bundle", "list-heads", str(to)):
            raise OwnerError("The backup's history isn't the one on GitHub, so it wasn't kept")
        # A key that a later commit took out is still in the history.
        self._gitleaks("git", work)
        self._no_own_key(self._git(*there, "log", "-p", "--format=%B", BRANCH).encode())

    def _same_as_git(self, packed: Path, commit: str) -> None:
        """Every file of the commit, with exactly its content, and nothing else."""
        wanted = {}
        for line in self._git("ls-tree", "-r", "-z", commit).split("\0"):
            if line:
                about, name = line.split("\t", 1)
                wanted[f"ai-with-saket/{name}"] = about.split()[2]
        with zipfile.ZipFile(packed) as pack:
            found = {
                item.filename: _git_name(pack.read(item))
                for item in pack.infolist()
                if not item.is_dir()
            }
        if found != wanted:
            raise OwnerError("The backup isn't the same as the commit in Git, so it wasn't kept")

    def _git(self, *arguments: str) -> str:
        done = subprocess.run(  # noqa: S603 - a list of arguments, with no shell
            ["git", *arguments],  # noqa: S607
            cwd=self.project,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if done.returncode:
            step = next((a for a in arguments if a in {"fetch", "archive", "bundle"}), "")
            raise OwnerError(f"git {step} didn't work. Check the connection and `git status`")
        return done.stdout

    def _without_secrets(self, packed: Path) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
            with zipfile.ZipFile(packed) as pack:
                pack.extractall(place)
                for name in pack.namelist():
                    self._no_own_key(pack.read(name))
            self._gitleaks("dir", Path(place))

    def _no_own_key(self, content: bytes) -> None:
        """gitleaks doesn't know every kind of key. The program knows the owner's."""
        if any(key.encode() in content for key in self.keys):
            raise OwnerError("The backup holds one of your credentials, so it wasn't kept")

    def _gitleaks(self, what: str, place: Path) -> None:
        """With its own rules, and without this project's exceptions."""
        try:
            done = subprocess.run(  # noqa: S603 - a list of arguments, with no shell
                ["gitleaks", what, ".", "--no-banner", "--redact"],  # noqa: S607
                cwd=place,
                capture_output=True,
                check=False,
            )
        except FileNotFoundError:
            raise OwnerError("gitleaks isn't installed, and it checks each backup") from None
        if done.returncode:
            raise OwnerError("The backup may hold a credential, so it wasn't kept. Run gitleaks")


def sha256(file: Path) -> str:
    with file.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def _git_name(content: bytes) -> str:
    """What Git calls a file with this content."""
    return hashlib.sha1(b"blob %d\0" % len(content) + content, usedforsecurity=False).hexdigest()


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    backup = commands.add_parser("backup", help="keep a copy for another computer")
    actions = backup.add_subparsers(required=True)
    code = actions.add_parser(CODE, help="the code on main, with its history. Checked against Git")
    private = actions.add_parser(
        PRIVATE, help="what exists only on this computer: data/ and .private/, without recordings"
    )
    for action, run in ((code, run_code), (private, run_private)):
        action.add_argument(
            "--to", type=Path, help="a folder on this computer or a disk, instead of Google Drive"
        )
        action.set_defaults(run=run)


def backups(to: Path | None) -> Backups:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        raise OwnerError("Make backups on your own computer, not on GitHub")
    environment = local_environment(os.environ)
    found = {environment.get(name, "").strip() for name in set(Setting) - NOT_SECRET}
    keys = [value for value in found if len(value) >= SHORTEST_KEY]
    if to:
        return Backups(LocalStore(to.expanduser().resolve()), keys=keys)
    folder = load_google_settings().backup_folder
    drive = BackupDrive(google_access(environment), Http("Google Drive"), folder)
    return Backups(drive, keys=keys)


def run_code(options: argparse.Namespace) -> int:
    made = backups(options.to)
    folder, new = made.code()
    log(Event.BACKUP, folder=PublicId(folder), new=new, same_as_git=True)
    show_private(made.store.link(folder))
    return 0


def run_private(options: argparse.Namespace) -> int:
    made = backups(options.to)
    folder, left_out = made.private()
    log(Event.BACKUP, folder=PublicId(folder), files_left_out=left_out)
    show_private(made.store.link(folder))
    return 0
