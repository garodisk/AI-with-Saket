"""Backups: the same as Git, without credentials, and never over an older one."""

import subprocess
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from saket_os import backup
from saket_os.backup import CHECKSUMS, BackupDrive, Backups, sha256
from saket_os.cli import main
from saket_os.errors import OwnerError
from saket_os.google.sign_in import Access
from saket_os.store import LocalStore
from tests.test_providers import Service
from tests.world import MemoryStore

DAY = datetime(2026, 12, 30, 15, tzinfo=UTC)
KEY = "sk-ant-api03-" + "aB3dE5gH7j" * 9 + "xyz" + "AA"  # made up


def git(folder: Path, *arguments: str) -> str:
    who = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    command = ["git", *who, *arguments]
    return subprocess.run(command, cwd=folder, capture_output=True, text=True, check=True).stdout


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A clone, with a link between folders as our skills have, and private files beside it."""
    source, clone = tmp_path / "github", tmp_path / "clone"
    source.mkdir()
    git(source, "init", "--quiet", "--initial-branch=main")
    (source / ".gitignore").write_text(".env\ndata/\n.private/\n")
    (source / "skills").mkdir()
    (source / "skills" / "a.md").write_text("नमस्ते\n", encoding="utf-8")
    (source / "link").symlink_to("skills")
    git(source, "add", ".")
    git(source, "commit", "--quiet", "-m", "First")
    git(tmp_path, "clone", "--quiet", str(source), str(clone))
    for name in (
        ".env",
        "data/.env",
        "data/dry-run/a.md",
        "data/b.MOV",
        "data/c.avi",
        ".private/c.md",
    ):
        (clone / name).parent.mkdir(parents=True, exist_ok=True)
        (clone / name).write_text("my private words")
    return clone


def push(project: Path, name: str, words: str) -> None:
    source = project.parent / "github"
    (source / name).write_text(words)
    git(source, "add", "--force", ".")
    git(source, "commit", "--quiet", "-m", "Next")


def test_the_code_is_what_github_has_with_its_history(project: Path, tmp_path: Path) -> None:
    push(project, "new.md", "merged after this clone was made")
    (project / "unfinished.md").write_text("not in Git")
    store = LocalStore(tmp_path / "kept")
    folder, new = Backups(store, project, lambda: DAY).code()
    commit = git(project.parent / "github", "rev-parse", "HEAD").strip()
    assert (folder, new) == (f"code/2026-12-30-{commit[:12]}", True)
    kept = tmp_path / "kept" / folder
    [packed], [history] = kept.glob("*.zip"), kept.glob("*.bundle")
    names = set(zipfile.ZipFile(packed).namelist())
    assert {"ai-with-saket/new.md", "ai-with-saket/link"} < names
    assert not any(word in name for name in names for word in (".env", "data", "private", "unfin"))
    git(tmp_path, "clone", "--quiet", str(history), "restored")
    restored = tmp_path / "restored"
    assert git(restored, "rev-parse", "HEAD").strip() == commit
    assert git(restored, "branch", "--show-current").strip() == "main"
    assert (restored / "link").is_symlink()
    for line in (kept / CHECKSUMS).read_text().splitlines():
        total, name = line.split("  ")
        assert sha256(kept / name) == total
    assert commit in (kept / "START-HERE.md").read_text()


def test_an_older_backup_stays_and_the_same_commit_is_kept_once(project: Path) -> None:
    store = MemoryStore()
    first, _ = Backups(store, project, lambda: DAY).code()
    before = dict(store.files)
    assert Backups(store, project, lambda: DAY + timedelta(days=9)).code() == (first, False)
    assert store.files == before
    push(project, "new.md", "more")
    second, new = Backups(store, project, lambda: DAY).code()
    assert new and second != first
    assert before.items() <= store.files.items()
    del store.files[f"{second}/{CHECKSUMS}"]  # it was cut off, so it doesn't count
    assert Backups(store, project, lambda: DAY).code() == (second, True)


def test_what_differs_from_git_or_arrives_broken_is_no_backup(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Cut(MemoryStore):
        def write_file(self, path: str, file: Path) -> None:
            self.write(path, file.read_bytes()[:-1])

    cut = Cut()
    with pytest.raises(OwnerError, match="didn't arrive whole"):
        Backups(cut, project).code()
    assert not any(name.endswith(CHECKSUMS) for name in cut.files)
    (project.parent / "github" / ".gitattributes").write_text("skills/a.md export-ignore\n")
    push(project, "x.md", "x")
    store = MemoryStore()
    with pytest.raises(OwnerError, match="isn't the same as the commit"):
        Backups(store, project).code()
    assert not store.files


def test_a_credential_stops_either_backup(project: Path) -> None:
    store = MemoryStore()
    (project / "data" / "notes.md").write_text(f"key = {KEY}\n")
    with pytest.raises(OwnerError, match="may hold a credential"):
        Backups(store, project).private()
    push(project, "oops.py", f'key = "{KEY}"\n')
    with pytest.raises(OwnerError, match="may hold a credential"):
        Backups(store, project).code()
    assert not store.files


def test_a_key_that_was_taken_out_again_is_still_in_the_history(project: Path) -> None:
    push(project, "oops.py", f'key = "{KEY}"\n')
    push(project, "oops.py", "key = None\n")
    store = MemoryStore()
    with pytest.raises(OwnerError, match="may hold a credential"):
        Backups(store, project).code()
    assert not store.files


def test_the_owners_own_keys_are_found_whatever_they_look_like(project: Path) -> None:
    plain = "correct horse battery"  # no scanner knows it
    store = MemoryStore()
    (project / "data" / "notes.md").write_text(f"it is {plain}")
    push(project, "a.md", plain)
    push(project, "a.md", "gone")
    for make in (
        Backups(store, project, keys=[plain]).private,
        Backups(store, project, keys=[plain]).code,
    ):
        with pytest.raises(OwnerError, match="one of your credentials"):
            make()
    assert not store.files


def test_private_files_are_kept_without_recordings_or_credentials(
    project: Path, tmp_path: Path
) -> None:
    folder, left_out = Backups(LocalStore(tmp_path / "kept"), project, lambda: DAY).private()
    assert (folder, left_out) == ("private/2026-12-30-100000", 2)
    [packed] = (tmp_path / "kept" / folder).glob("*.zip")
    assert zipfile.ZipFile(packed).namelist() == [".private/c.md", "data/dry-run/a.md"]


def test_the_folder_in_drive_that_is_there_already_is_used() -> None:
    token = httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    there = httpx.Response(200, json={"files": [{"id": "old", "name": "AI with Saket"}]})
    service = Service(token, there, httpx.Response(200, json={"files": []}))
    http = service.http
    drive = BackupDrive(Access("client", "secret", "refresh", http), http, "AI with Saket")
    assert drive.names("code") == []
    assert "name = 'AI with Saket'" in service.requests[1].url.params["q"]
    assert "'old' in parents" in service.requests[2].url.params["q"]
    assert {request.method for request in service.requests[1:]} == {"GET"}


def test_the_commands(
    project: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(project)
    monkeypatch.setenv("SAKET_BUFFER_API_KEY", "a made-up key")
    monkeypatch.setenv("SAKET_ALERT_EMAIL", "someone@example.com")
    assert list(backup.backups(tmp_path).keys) == ["a made-up key"]
    for command in ("code", "private"):
        assert main(["backup", command, "--to", str(tmp_path / "disk")]) == 0
        assert f"backup folder={command}/2" in capsys.readouterr().out
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(OwnerError, match="own computer"):
        backup.backups(None)
