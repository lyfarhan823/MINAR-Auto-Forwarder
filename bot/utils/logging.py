"""Logging configuration with automatic secret redaction."""

from __future__ import annotations

import logging
import re
import sys
from typing import Iterable

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Telegram bot tokens: 123456789:ABCdef...
    (re.compile(r"\b\d{6,15}:[A-Za-z0-9_-]{25,}\b"), "[REDACTED_BOT_TOKEN]"),
    # MongoDB connection strings with credentials
    (
        re.compile(r"(mongodb(?:\+srv)?://)([^:@/\s]+):([^@/\s]+)@"),
        r"\1[REDACTED]:[REDACTED]@",
    ),
)


class SecretRedactionFilter(logging.Filter):
    """Redacts known secret values and common credential patterns from log output."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = tuple(s for s in secrets if s and len(s) >= 6)

    def _redact(self, value: str) -> str:
        text = value
        for secret in self._secrets:
            if secret in text:
                text = text.replace(secret, "[REDACTED]")
        for pattern, replacement in _PATTERNS:
            text = pattern.sub(replacement, text)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = self._redact(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
            if record.exc_text:
                record.exc_text = self._redact(record.exc_text)
        except Exception:
            pass
        return True


def redact_string(text: str, secrets: Iterable[str] = ()) -> str:
    """Standalone helper for redacting strings before sending errors to Telegram."""
    result = text or ""
    for secret in secrets:
        if secret and len(secret) >= 6 and secret in result:
            result = result.replace(secret, "[REDACTED]")
    for pattern, replacement in _PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def setup_logging(secrets: Iterable[str] = (), level: int = logging.INFO) -> None:
    """Configure root stdout logging with secret redaction."""
    root = logging.getLogger()
    root.setLevel(level)

    for existing in list(root.handlers):
        root.removeHandler(existing)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    handler.addFilter(SecretRedactionFilter(secrets))
    root.addHandler(handler)

    # Reduce noisy library logs.
    logging.getLogger("pyrogram.session.session").setLevel(logging.WARNING)
    logging.getLogger("pyrogram.connection.connection").setLevel(logging.WARNING)
    logging.getLogger("pymongo").setLevel(logging.WARNING)
