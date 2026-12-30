from decimal import Decimal
from pathlib import Path

import pytest
from dotenv import dotenv_values

from saket_os.credentials import (
    SOURCES,
    Setting,
    child_environment,
    find_credential,
    local_environment,
)
from saket_os.errors import OwnerError
from saket_os.settings import NEEDS_PRICES, SUPPORTED_AUTH, Auth, JobSettings, ProviderName

# Every setting filled in, plus the names the coding agents and provider tools use themselves.
EVERYTHING = {source.setting: f"value of {source.setting}" for source in SOURCES.values()} | {
    "ANTHROPIC_API_KEY": "the coding agent's key",
    "CLAUDE_CODE_OAUTH_TOKEN": "the coding agent's token",
    "OPENAI_API_KEY": "the coding agent's key",
    "HOME": "/the/real/home",
    "PATH": "/usr/bin",
}


EVERYTHING["SAKET_CODEX_LOGIN_DIR"] = "/a/codex/folder"


def job(provider: ProviderName, auth: Auth) -> JobSettings:
    one = Decimal(1) if auth is Auth.PAID_KEY else None
    price = one if provider in NEEDS_PRICES else None
    return JobSettings(
        provider=provider,
        auth=auth,
        model="a-model",
        max_usd_per_run=one,
        input_usd_per_million=price,
        output_usd_per_million=price,
    )


def test_every_supported_sign_in_has_a_credential() -> None:
    supported = {(provider, auth) for provider, auths in SUPPORTED_AUTH.items() for auth in auths}
    assert set(SOURCES) == supported


@pytest.mark.parametrize(("provider", "auth"), SOURCES)
def test_a_provider_sees_only_its_own_credential(provider: ProviderName, auth: Auth) -> None:
    credential = find_credential(job(provider, auth), EVERYTHING)
    seen = child_environment(credential, EVERYTHING, home=Path("/its/own/home"))
    source = SOURCES[provider, auth]
    assert seen == {
        "PATH": "/usr/bin",
        "HOME": "/its/own/home",
        source.tool_variable: EVERYTHING[source.setting],
    }


@pytest.mark.parametrize("value", [None, "", "  "])
def test_a_missing_credential_is_named_and_nothing_else_is_tried(value: str | None) -> None:
    environment = {name: text for name, text in EVERYTHING.items() if "SUBSCRIPTION" not in name}
    if value is not None:
        environment["SAKET_CLAUDE_SUBSCRIPTION_TOKEN"] = value
    with pytest.raises(OwnerError, match="SAKET_CLAUDE_SUBSCRIPTION_TOKEN is missing"):
        find_credential(job(ProviderName.CLAUDE, Auth.SUBSCRIPTION), environment)


def test_a_chatgpt_login_is_refused_on_github_only() -> None:
    codex = job(ProviderName.CODEX, Auth.SUBSCRIPTION)
    assert find_credential(codex, EVERYTHING)
    with pytest.raises(OwnerError, match="GitHub Actions"):
        find_credential(codex, EVERYTHING | {"GITHUB_ACTIONS": "true"})
    paid = job(ProviderName.CODEX, Auth.PAID_KEY)
    assert find_credential(paid, EVERYTHING | {"GITHUB_ACTIONS": "true"})


def test_the_coding_agents_own_codex_folder_is_refused(tmp_path: Path) -> None:
    codex = job(ProviderName.CODEX, Auth.SUBSCRIPTION)
    for folder in ("~/.codex", str(Path.home() / ".codex")):
        with pytest.raises(OwnerError, match="Codex's own folder"):
            find_credential(codex, {"SAKET_CODEX_LOGIN_DIR": folder})
    given = {"SAKET_CODEX_LOGIN_DIR": str(tmp_path)}
    assert find_credential(codex, given).value == str(tmp_path.resolve())


def test_a_home_shortcut_in_the_codex_folder_is_written_out() -> None:
    codex = job(ProviderName.CODEX, Auth.SUBSCRIPTION)
    found = find_credential(codex, {"SAKET_CODEX_LOGIN_DIR": "~/.codex-for-tests"})
    assert found.value == str((Path.home() / ".codex-for-tests").resolve())


def test_a_credential_does_not_show_its_value() -> None:
    credential = find_credential(job(ProviderName.GROK, Auth.PAID_KEY), EVERYTHING)
    assert credential.value not in repr(credential)


def test_real_settings_win_over_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / "local.env"
    env_file.write_text("SAKET_GROK_API_KEY=from-file\nSAKET_CODEX_API_KEY=from-file\nEMPTY=\n")
    environment = local_environment({"SAKET_GROK_API_KEY": "real", "HOME": ""}, env_file)
    assert environment == {"SAKET_GROK_API_KEY": "real", "SAKET_CODEX_API_KEY": "from-file"}


def test_the_env_file_is_optional(tmp_path: Path) -> None:
    assert local_environment({"PATH": "/usr/bin"}, tmp_path / "absent") == {"PATH": "/usr/bin"}


def test_the_template_lists_every_setting_and_holds_no_value() -> None:
    template = dotenv_values(".env.example")
    assert set(template) == set(Setting)
    assert not any(template.values())
