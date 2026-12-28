from pathlib import Path

import pytest

from saket_os.errors import OwnerError
from saket_os.settings import Auth, Job, ProviderName, load_provider_settings


def settings_file(folder: Path, body: str) -> Path:
    path = folder / "providers.toml"
    path.write_text(body)
    return path


def test_the_tracked_settings_are_valid() -> None:
    settings = load_provider_settings()
    assert set(settings.jobs) == set(Job)


def test_a_job_can_change_provider_and_sign_in(tmp_path: Path) -> None:
    path = settings_file(
        tmp_path,
        '[jobs.write]\nprovider = "codex"\nauth = "paid_key"\nmax_usd_per_run = 1.5\n'
        "input_usd_per_million = 2\noutput_usd_per_million = 10\n",
    )
    job = load_provider_settings(path).for_job(Job.WRITE)
    assert (job.provider, job.auth) == (ProviderName.CODEX, Auth.PAID_KEY)


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ('provider = "grok"\nauth = "paid_key"', "needs max_usd_per_run"),
        ('provider = "grok"\nauth = "paid_key"\nmax_usd_per_run = 0', "greater than 0"),
        ('provider = "grok"\nauth = "free_key"', "can't sign in with free_key"),
        ('provider = "claude"\nauth = "subscription"\nmax_usd_per_run = 1', "only for a paid_key"),
        ('provider = "codex"\nauth = "paid_key"\nmax_usd_per_run = 1', "input_usd_per_million"),
        ('provider = "grok"\nauth = "paid_key"\nmax_usd_per_run = 1', "grok can't do write"),
        ('provider = "claude"\nauth = "subscription"\nmodle = "x"', "Extra inputs"),
        ('provider = "somebody"\nauth = "subscription"', "Input should be"),
    ],
)
def test_wrong_settings_are_refused_with_a_reason(tmp_path: Path, body: str, reason: str) -> None:
    with pytest.raises(OwnerError, match=reason):
        load_provider_settings(settings_file(tmp_path, f"[jobs.write]\n{body}\n"))


def test_a_key_pasted_into_the_settings_is_not_repeated(tmp_path: Path) -> None:
    path = settings_file(tmp_path, '[jobs.write]\nprovider = "pasted-key"\nauth = "paid_key"\n')
    with pytest.raises(OwnerError) as caught:
        load_provider_settings(path)
    assert "pasted-key" not in str(caught.value)


def test_missing_and_unreadable_files_are_explained(tmp_path: Path) -> None:
    with pytest.raises(OwnerError, match="is missing"):
        load_provider_settings(tmp_path / "absent.toml")
    with pytest.raises(OwnerError, match="valid TOML"):
        load_provider_settings(settings_file(tmp_path, "[jobs"))


def test_a_job_without_settings_is_explained(tmp_path: Path) -> None:
    path = settings_file(tmp_path, '[jobs.write]\nprovider = "claude"\nauth = "subscription"\n')
    with pytest.raises(OwnerError, match="search_x"):
        load_provider_settings(path).for_job(Job.SEARCH_X)
