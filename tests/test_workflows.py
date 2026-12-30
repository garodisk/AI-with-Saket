"""What the cloud workflows may do. Read as text, because the rules are about the text."""

import re
from datetime import time
from pathlib import Path

import pytest

from saket_os.analytics.settings import load_analytics_settings
from saket_os.credentials import SOURCES, Setting
from saket_os.research.settings import load_research_settings
from saket_os.settings import SUPPORTED_JOBS, Auth, Job, ProviderName

WORKFLOWS = sorted(Path(".github/workflows").glob("*.yml"))
FILES = [*WORKFLOWS, *Path(".github/actions").rglob("*.yml")]
WITH_SECRETS = [path for path in WORKFLOWS if "{{ secrets." in path.read_text()]


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.parent.name + "/" + path.name)
def test_every_action_is_pinned_and_nothing_private_is_kept(path: Path) -> None:
    text = path.read_text()
    for used in re.findall(r"uses: (\S+)", text):
        assert used.startswith("./") or re.search(r"@[0-9a-f]{40}$", used), used
    for forbidden in ("pull_request_target", "upload-artifact", "actions/cache", "STEP_SUMMARY"):
        assert forbidden not in text


@pytest.mark.parametrize("path", WITH_SECRETS, ids=lambda path: path.name)
def test_secrets_are_only_used_from_main_and_only_ours(path: Path) -> None:
    text = path.read_text()
    assert "environment: production" in text
    assert "github.ref == 'refs/heads/main'" in text
    jobs = text.count("runs-on:")
    assert text.count("cancel-in-progress: false") == text.count("queue: max") >= 1
    assert text.count("group: drive") in (1, jobs - 1)  # all but sending, or the whole workflow
    assert set(re.findall(r"secrets\.(\w+)", text)) <= {setting.value for setting in Setting}


@pytest.mark.parametrize("path", WITH_SECRETS, ids=lambda path: path.name)
def test_schedules_are_in_new_york_time_and_off_until_switched_on(path: Path) -> None:
    text = path.read_text()
    assert text.count("- cron:") == text.count("timezone: America/New_York")
    if "- cron:" in text:
        assert re.search(r"vars\.\w+_SCHEDULE == 'on'", text)


def test_the_monday_schedule_matches_the_settings() -> None:
    start = load_research_settings().schedule.monday_start
    text = Path(".github/workflows/research.yml").read_text()
    monday = f"{start.minute} {start.hour} * * 1"
    assert f'cron: "{monday}"' in text
    assert f"github.event.schedule != '{monday}' && '--last-try'" in text
    named = set(re.findall(r"github\.event\.schedule [!=]= '([^']+)'", text))
    assert named <= set(re.findall(r'cron: "([^"]+)"', text))


def test_the_daily_analytics_run_comes_after_the_report_time() -> None:
    text = Path(".github/workflows/analytics.yml").read_text()
    found = re.search(r'cron: "(\d+) (\d+) \* \* \*"', text)
    assert found
    assert time(int(found[2]), int(found[1])) > load_analytics_settings().report_time


def test_only_the_job_that_sends_can_upload_a_video() -> None:
    """Whatever else runs has no reviewer, so it gets no key that only publishing needs."""
    for path in WITH_SECRETS:
        for job in re.split(r"\n  (?=\w+:\n    if:)", path.read_text().split("\njobs:")[1]):
            if "SAKET_YOUTUBE_UPLOAD_TOKEN" in job:
                assert "environment: publishing" in job


def test_the_checks_use_no_secrets() -> None:
    assert "{{ secrets." not in Path(".github/workflows/ci.yml").read_text()


@pytest.mark.parametrize("path", WITH_SECRETS, ids=lambda path: path.name)
def test_a_step_that_writes_has_the_key_of_every_provider_that_can(path: Path) -> None:
    for step in path.read_text().split("- name: ")[1:]:
        if "secrets.SAKET_CLAUDE_API_KEY" not in step:
            continue
        for (provider, auth), source in SOURCES.items():
            if Job.WRITE in SUPPORTED_JOBS[provider] and source.setting.value not in step:
                assert (provider, auth) == (ProviderName.CODEX, Auth.SUBSCRIPTION)  # Mac only
