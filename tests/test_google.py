"""Our side of Google's contract, against a small stand-in for Drive. Not proof of the live one."""

import argparse
import base64
import json
import re
from email import message_from_bytes
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from saket_os import workspace
from saket_os.alerts import Attachment
from saket_os.errors import OwnerError, UncertainError
from saket_os.google.commands import run_sign_in, save_refresh_token
from saket_os.google.drive import FOLDER_TYPE, DriveStore
from saket_os.google.gmail import GmailAlerts
from saket_os.google.reader import LentAccess, gcloud_token
from saket_os.google.settings import DRIVE_READ, GoogleSettings, load_google_settings
from saket_os.google.sign_in import Access, Attempt
from saket_os.http import Http
from tests.test_providers import Service

TOKEN = {"access_token": "short-lived", "expires_in": 3600}


class DriveStandIn:
    """Keeps files in memory and answers like the Drive API does."""

    def __init__(self) -> None:
        self.files: dict[str, dict] = {}
        self.lose_the_next_answer = False
        self.made = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json=TOKEN)
        assert request.headers["Authorization"] == "Bearer short-lived"
        answer = self.answer(request)
        if self.lose_the_next_answer and request.method == "POST":
            self.lose_the_next_answer = False
            raise httpx.ReadTimeout("lost")
        return answer

    def answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/generateIds"):
            self.made += 1
            return httpx.Response(200, json={"ids": [f"id-{self.made}"]})
        if request.method == "POST":
            return self.create(request)
        if request.method == "PATCH":
            self.files[path.rsplit("/", 1)[-1]]["content"] = request.content
            return httpx.Response(200, json={})
        if path.endswith("/files"):
            return httpx.Response(200, json={"files": self.search(request.url.params["q"])})
        return httpx.Response(200, content=self.files[path.rsplit("/", 1)[-1]]["content"])

    def create(self, request: httpx.Request) -> httpx.Response:
        content = b""
        if request.url.params.get("uploadType") == "multipart":
            edge = request.headers["Content-Type"].split("boundary=")[1].encode()
            _, about, media, _ = request.content.split(b"--" + edge)
            item = json.loads(about.split(b"\r\n\r\n", 1)[1])
            content = media.split(b"\r\n\r\n", 1)[1].removesuffix(b"\r\n")
        else:
            item = json.loads(request.content)
        if item["id"] in self.files:
            return httpx.Response(409)
        self.files[item["id"]] = item | {"content": content}
        return httpx.Response(200, json={"id": item["id"]})

    def search(self, query: str) -> list[dict]:
        assert "trashed = false" in query
        if "appProperties" in query:
            marked = [f for f in self.files.values() if "appProperties" in f]
            return [{"id": f["id"], "name": f["name"]} for f in marked]
        parent = re.search(r"'([^']+)' in parents", query)
        name = re.search(r"name = '([^']+)'", query)
        assert parent
        return [
            {"id": f["id"], "name": f["name"]}
            for f in self.files.values()
            if f.get("parents") == [parent[1]] and (name is None or f["name"] == name[1])
        ]


def access(http: Http) -> Access:
    return Access("client", "client-secret", "long-lived", http)


def store(stand_in: DriveStandIn) -> DriveStore:
    client = httpx.Client(transport=httpx.MockTransport(stand_in))
    http = Http("Google", client, sleep=lambda _: None)
    return DriveStore(access(http), http, "Saket OS")


def test_files_written_by_one_run_are_found_by_the_next() -> None:
    drive = DriveStandIn()
    store(drive).write("editions/2026-12-28/research.md", b"one")
    fresh = store(drive)
    assert fresh.read("editions/2026-12-28/research.md") == b"one"
    fresh.write("editions/2026-12-28/research.md", b"two")
    fresh.write("editions/2026-12-28/ideas.json", b"{}")
    assert store(drive).names("editions/2026-12-28") == ["ideas.json", "research.md"]
    assert store(drive).read("editions/2026-12-28/research.md") == b"two"
    assert store(drive).read("editions/absent/research.md") is None
    assert store(drive).names("absent") == []
    folders = [f["name"] for f in drive.files.values() if f["mimeType"] == FOLDER_TYPE]
    assert sorted(folders) == ["2026-12-28", "Saket OS", "editions"]
    assert store(drive).link("editions").startswith("https://drive.google.com/drive/folders/id-")


def test_a_create_whose_answer_is_lost_makes_one_file() -> None:
    drive = DriveStandIn()
    one = store(drive)
    one.write("a/first.md", b"1")
    drive.lose_the_next_answer = True
    one.write("a/second.md", b"2")
    assert [f["name"] for f in drive.files.values()].count("second.md") == 1


def test_the_inbox_uses_our_own_folder_unless_the_owner_names_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stand_in = DriveStandIn()
    monkeypatch.setattr(workspace, "drive_store", lambda _: store(stand_in))
    signed_in = {
        "SAKET_GOOGLE_CLIENT_ID": "client",
        "SAKET_GOOGLE_CLIENT_SECRET": "client-secret",
        "SAKET_GOOGLE_REFRESH_TOKEN": "long-lived",
    }
    ours = workspace.drive_inbox(signed_in).folder
    assert stand_in.files[ours]["name"] == workspace.DROP_FOLDER
    assert workspace.drive_inbox(signed_in).folder == ours  # found again, not made twice
    named = workspace.drive_inbox(signed_in | {"SAKET_DRIVE_INBOX_FOLDER": "theirs"})
    assert named.folder == "theirs"


def test_the_research_reader_asks_for_a_short_read_only_token_and_has_no_key() -> None:
    now = [0.0]
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"accessToken": f"lent-{len(requests)}"})

    http = Http("Google", httpx.Client(transport=httpx.MockTransport(answer)))
    reader = LentAccess("reader@project.test", http, lambda: "own", lambda: now[0])
    assert reader.headers() == reader.headers() == {"Authorization": "Bearer lent-1"}
    [asked] = requests
    assert asked.url.path.endswith("/serviceAccounts/reader@project.test:generateAccessToken")
    assert asked.headers["Authorization"] == "Bearer own"
    assert json.loads(asked.content) == {"scope": [DRIVE_READ], "lifetime": "900s"}
    now[0] = 850
    assert reader.headers() == {"Authorization": "Bearer lent-2"}
    assert "lent" not in repr(reader)


@pytest.mark.parametrize("status", [403, 404])
def test_a_reader_that_may_not_be_used_is_explained(status: int) -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(status)))
    reader = LentAccess("reader@project.test", Http("Google", client), lambda: "own")
    with pytest.raises(OwnerError, match="didn't lend"):
        reader.headers()


def test_gcloud_gives_the_owners_token_or_says_what_to_do(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(OwnerError, match="isn't installed"):
        gcloud_token()
    tool = tmp_path / "gcloud"
    tool.write_text("#!/bin/sh\necho own\n")
    tool.chmod(0o755)
    assert gcloud_token() == "own"
    tool.write_text("#!/bin/sh\nexit 1\n")
    with pytest.raises(OwnerError, match="gcloud auth login"):
        gcloud_token()


def test_the_research_folder_is_optional_and_needs_its_reader() -> None:
    assert workspace.shared_reports({}) is None
    with pytest.raises(OwnerError, match="SAKET_RESEARCH_READER"):
        workspace.shared_reports({"SAKET_RESEARCH_FOLDER": "folder"})
    both = {"SAKET_RESEARCH_FOLDER": "folder", "SAKET_RESEARCH_READER": "reader@project.test"}
    found = workspace.shared_reports(both)
    assert found
    assert found.folder == "folder"


def test_the_token_is_renewed_before_it_ends() -> None:
    service = Service(httpx.Response(200, json=TOKEN), httpx.Response(200, json=TOKEN))
    clock = [0.0]
    signed_in = access(service.http)
    signed_in.clock = lambda: clock[0]
    signed_in.headers()
    signed_in.headers()
    assert len(service.requests) == 1
    clock[0] = 3500
    signed_in.headers()
    assert len(service.requests) == 2


def test_an_expired_sign_in_says_what_to_do_and_shows_no_secret() -> None:
    service = Service(httpx.Response(400, json={"error": "invalid_grant"}))
    signed_in = access(service.http)
    with pytest.raises(OwnerError, match="saket google sign-in") as error:
        signed_in.headers()
    assert "long-lived" not in str(error.value) + repr(signed_in)


def test_the_sign_in_page_asks_for_exactly_the_chosen_permissions() -> None:
    attempt = Attempt("client", "http://127.0.0.1:5000", load_google_settings().scopes)
    asked = parse_qs(urlsplit(attempt.url).query)
    assert {scope.rsplit("/", 1)[-1] for scope in asked["scope"][0].split()} == {
        "drive.file",
        "gmail.send",
    }
    assert asked["code_challenge_method"] == ["S256"]
    assert attempt.verifier not in attempt.url
    wider = GoogleSettings.model_validate(
        {"drive_folder": "x", "backup_folder": "y", "drive_access": "read_drive"}
    )
    assert DRIVE_READ in wider.scopes


def test_a_forged_or_refused_answer_is_rejected() -> None:
    attempt = Attempt("client", "http://127.0.0.1:5000", ["a"])
    assert attempt.code_from(f"/?state={attempt.state}&code=abc") == "abc"
    with pytest.raises(OwnerError, match="didn't come from this sign-in"):
        attempt.code_from("/?state=other&code=abc")
    with pytest.raises(OwnerError, match="didn't allow"):
        attempt.code_from(f"/?state={attempt.state}&error=access_denied")


def test_a_sign_in_without_every_permission_is_refused() -> None:
    attempt = Attempt("client", "http://127.0.0.1:5000", ["https://g.test/a", "https://g.test/b"])
    partly = httpx.Response(200, json={"scope": "https://g.test/a", "refresh_token": "r"})
    with pytest.raises(OwnerError, match="permission: b"):
        attempt.refresh_token("code", "secret", Service(partly).http)
    whole = {"scope": "https://g.test/a https://g.test/b", "refresh_token": "r"}
    service = Service(httpx.Response(200, json=whole))
    assert attempt.refresh_token("code", "secret", service.http) == "r"


def test_the_alert_goes_to_the_fixed_address_once() -> None:
    service = Service(httpx.Response(200, json=TOKEN), httpx.ReadTimeout("lost"))
    alerts = GmailAlerts(access(service.http), service.http, "owner@example.com")
    with pytest.raises(UncertainError):
        alerts.send("Ready", "Open it: https://drive.test")
    message = message_from_bytes(base64.urlsafe_b64decode(service.sent()["raw"]))
    assert message["To"] == "owner@example.com"
    assert message["Subject"] == "Ready"
    assert len(service.requests) == 2


def test_an_email_can_carry_a_pdf() -> None:
    service = Service(httpx.Response(200, json=TOKEN), httpx.Response(200, json={"id": "m"}))
    alerts = GmailAlerts(access(service.http), service.http, "owner@example.com")
    alerts.send("Ready — today", "Read it", Attachment("week.pdf", b"%PDF made-up"))
    message = message_from_bytes(base64.urlsafe_b64decode(service.sent()["raw"]))
    text, pdf = [part for part in message.walk() if not part.is_multipart()]
    assert "Read it" in str(text.get_payload())
    assert (pdf.get_content_type(), pdf.get_filename()) == ("application/pdf", "week.pdf")
    assert pdf.get_payload(decode=True) == b"%PDF made-up"


def test_signing_in_saves_only_the_token_and_shows_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env_file = tmp_path / "local"
    env_file.write_text("SAKET_GOOGLE_CLIENT_ID=c\nSAKET_GOOGLE_CLIENT_SECRET=s\nOTHER=kept\n")
    run_sign_in(argparse.Namespace(), lambda *_: "new-token", env_file)
    saved = env_file.read_text()
    assert "SAKET_GOOGLE_REFRESH_TOKEN=new-token" in saved
    assert "OTHER=kept" in saved
    assert env_file.stat().st_mode & 0o077 == 0
    assert "new-token" not in capsys.readouterr().out
    save_refresh_token("newer", env_file)
    assert env_file.read_text().count("REFRESH_TOKEN") == 1


def test_google_photos_has_a_sign_in_of_its_own(tmp_path: Path) -> None:
    env_file, asked = tmp_path / "local", []
    env_file.write_text(
        "SAKET_GOOGLE_CLIENT_ID=c\nSAKET_GOOGLE_CLIENT_SECRET=s\nSAKET_GOOGLE_REFRESH_TOKEN=drive\n"
    )

    def ask(_client: str, _secret: str, scopes: list[str], *_: object) -> str:
        asked.extend(scopes)
        return "photos"

    run_sign_in(argparse.Namespace(photos=True), ask, env_file)
    assert [scope.rsplit("/", 1)[-1] for scope in asked] == ["photospicker.mediaitems.readonly"]
    saved = env_file.read_text()
    assert "SAKET_GOOGLE_PHOTOS_TOKEN=photos" in saved
    assert "SAKET_GOOGLE_REFRESH_TOKEN=drive" in saved


def test_a_large_file_goes_to_drive_in_pieces_and_replaces_itself(tmp_path: Path) -> None:
    file = tmp_path / "talk.mp4"
    file.write_bytes(b"0123456789")
    session = "https://upload.test/secret-session"
    service = Service(
        httpx.Response(200, json=TOKEN),
        httpx.Response(200, json={"files": [{"id": "root", "name": "Saket OS"}]}),
        httpx.Response(200, json={"files": [{"id": "old", "name": "talk.mp4"}]}),
        httpx.Response(200, headers={"Location": session}),
        httpx.Response(200, json={"id": "old"}),
    )
    drive = DriveStore(access(service.http), service.http, "Saket OS")
    drive.write_file("talk.mp4", file)
    begun, sent = service.requests[-2:]
    assert (begun.method, begun.url.path[-4:]) == ("PATCH", "/old")
    assert begun.headers["X-Upload-Content-Type"] == "video/mp4"
    assert (sent.headers["Content-Range"], sent.content) == ("bytes 0-9/10", b"0123456789")


def test_signing_in_on_github_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(OwnerError, match="your own computer"):
        run_sign_in(argparse.Namespace(), lambda *_: "x", tmp_path / "local")
