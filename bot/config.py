"""Environment configuration for MINAR.

Only the five required environment variables are read here.
All runtime/operational settings live in MongoDB and are edited via the Telegram admin panel.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

from dotenv import load_dotenv

REQUIRED_ENV_VARS = (
    "BOT_TOKEN",
    "API_ID",
    "API_HASH",
    "OWNER_ID",
    "DATABASE_URL",
)

# Runtime-only non-secret workspace paths inside the container.
DEFAULT_TEMP_DIR = Path("/tmp/minar_work")


class ConfigError(ValueError):
    """Raised when required environment variables are missing or invalid."""


@dataclass(frozen=True, slots=True)
class Config:
    bot_token: str
    api_id: int
    api_hash: str
    owner_id: int
    database_url: str
    temp_dir: Path = DEFAULT_TEMP_DIR

    @property
    def masked_secrets(self) -> tuple[str, ...]:
        """Return raw secret strings for log redaction filters."""
        values = [self.bot_token, self.api_hash, self.database_url]
        return tuple(v for v in values if v)

    def redact_text(self, text: str) -> str:
        result = text
        for secret in self.masked_secrets:
            if secret and secret in result:
                result = result.replace(secret, "[REDACTED]")
        return result


def load_config(
    env: Optional[Mapping[str, str]] = None,
    *,
    load_env_file: bool = True,
) -> Config:
    """Load and validate the five required environment variables."""
    if env is None:
        if load_env_file:
            load_dotenv(override=False)
        env = os.environ

    missing = [key for key in REQUIRED_ENV_VARS if not (env.get(key) or "").strip()]
    if missing:
        raise ConfigError(
            "Missing required environment variable(s): " + ", ".join(missing)
        )

    bot_token = env["BOT_TOKEN"].strip()
    if ":" not in bot_token:
        raise ConfigError("BOT_TOKEN format is invalid (expected '<digits>:<secret>').")

    api_id_raw = env["API_ID"].strip()
    try:
        api_id = int(api_id_raw)
        if api_id <= 0:
            raise ValueError("must be positive")
    except ValueError as exc:
        raise ConfigError("API_ID must be a positive integer.") from exc

    api_hash = env["API_HASH"].strip()
    if len(api_hash) < 16:
        raise ConfigError("API_HASH appears too short or invalid.")

    owner_id_raw = env["OWNER_ID"].strip()
    try:
        owner_id = int(owner_id_raw)
        if owner_id <= 0:
            raise ValueError("must be positive")
    except ValueError as exc:
        raise ConfigError("OWNER_ID must be a positive numeric Telegram user ID.") from exc

    database_url = env["DATABASE_URL"].strip()
    if not database_url.startswith(("mongodb://", "mongodb+srv://")):
        raise ConfigError(
            "DATABASE_URL must start with 'mongodb://' or 'mongodb+srv://'."
        )

    return Config(
        bot_token=bot_token,
        api_id=api_id,
        api_hash=api_hash,
        owner_id=owner_id,
        database_url=database_url,
        temp_dir=DEFAULT_TEMP_DIR,
    )
