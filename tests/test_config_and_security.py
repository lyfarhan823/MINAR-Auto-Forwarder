"""Tests for configuration validation and secret redaction."""

from __future__ import annotations

import pytest

from bot.config import REQUIRED_ENV_VARS, ConfigError, load_config
from bot.utils.logging import redact_string


def _valid_env() -> dict[str, str]:
    return {
        "BOT_TOKEN": "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw",
        "API_ID": "1234567",
        "API_HASH": "0123456789abcdef0123456789abcdef",
        "OWNER_ID": "987654321",
        "DATABASE_URL": "mongodb+srv://minar_user:supersecret@cluster0.example.mongodb.net/minar",
    }


def test_only_five_required_env_vars() -> None:
    assert REQUIRED_ENV_VARS == (
        "BOT_TOKEN",
        "API_ID",
        "API_HASH",
        "OWNER_ID",
        "DATABASE_URL",
    )


def test_load_config_valid() -> None:
    cfg = load_config(_valid_env(), load_env_file=False)
    assert cfg.api_id == 1234567
    assert cfg.owner_id == 987654321
    assert cfg.database_url.startswith("mongodb+srv://")


@pytest.mark.parametrize("missing_key", REQUIRED_ENV_VARS)
def test_load_config_missing_var(missing_key: str) -> None:
    env = _valid_env()
    del env[missing_key]
    with pytest.raises(ConfigError, match=missing_key):
        load_config(env, load_env_file=False)


def test_load_config_rejects_bad_uri_and_token() -> None:
    env = _valid_env()
    env["DATABASE_URL"] = "postgres://user:pass@host/db"
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        load_config(env, load_env_file=False)

    env = _valid_env()
    env["BOT_TOKEN"] = "invalid_token"
    with pytest.raises(ConfigError, match="BOT_TOKEN"):
        load_config(env, load_env_file=False)


def test_secret_redaction() -> None:
    env = _valid_env()
    cfg = load_config(env, load_env_file=False)
    sample = f"Failed with {cfg.bot_token} and {cfg.database_url} and {cfg.api_hash}"
    redacted = redact_string(sample, cfg.masked_secrets)
    assert cfg.bot_token not in redacted
    assert "supersecret" not in redacted
    assert cfg.api_hash not in redacted
