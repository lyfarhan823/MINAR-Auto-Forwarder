"""Lightweight TTL state manager for interactive admin wizards."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class WizardState:
    action: str
    step: str = "start"
    data: dict[str, Any] = field(default_factory=dict)
    expires_at: float = 0.0


class StateManager:
    """Stores per-user multi-step admin interaction state with automatic expiry."""

    def __init__(self, default_ttl_seconds: float = 600.0) -> None:
        self._ttl = default_ttl_seconds
        self._states: dict[int, WizardState] = {}

    def set(
        self,
        user_id: int,
        action: str,
        step: str = "start",
        data: Optional[dict[str, Any]] = None,
        ttl: Optional[float] = None,
    ) -> WizardState:
        state = WizardState(
            action=action,
            step=step,
            data=dict(data or {}),
            expires_at=time.monotonic() + (ttl if ttl is not None else self._ttl),
        )
        self._states[int(user_id)] = state
        return state

    def get(self, user_id: int) -> Optional[WizardState]:
        state = self._states.get(int(user_id))
        if state is None:
            return None
        if time.monotonic() >= state.expires_at:
            self._states.pop(int(user_id), None)
            return None
        return state

    def clear(self, user_id: int) -> None:
        self._states.pop(int(user_id), None)

    def purge_expired(self) -> int:
        now = time.monotonic()
        expired = [uid for uid, s in self._states.items() if now >= s.expires_at]
        for uid in expired:
            self._states.pop(uid, None)
        return len(expired)
