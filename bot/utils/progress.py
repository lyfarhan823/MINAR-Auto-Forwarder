"""12-segment progress bar and human-readable metric formatters."""

from __future__ import annotations

import math
from typing import Optional

BAR_SEGMENTS = 12
FILLED_BLOCK = "■"
EMPTY_BLOCK = "□"


def clamp_percentage(value: float) -> float:
    if not math.isfinite(value):
        return 0.0
    return max(0.0, min(100.0, float(value)))


def build_progress_bar(percentage: float, segments: int = BAR_SEGMENTS) -> str:
    """Render a 12-segment Unicode progress bar: [■■■■■■□□□□□□]."""
    pct = clamp_percentage(percentage)
    filled = int(round((pct / 100.0) * segments))
    filled = max(0, min(segments, filled))
    return f"[{FILLED_BLOCK * filled}{EMPTY_BLOCK * (segments - filled)}]"


def format_percentage(percentage: float) -> str:
    pct = clamp_percentage(percentage)
    if pct >= 100.0:
        return "100.0%"
    return f"{pct:.2f}%"


def format_bytes(num_bytes: Optional[float]) -> str:
    if num_bytes is None or not math.isfinite(num_bytes) or num_bytes < 0:
        return "N/A"
    units = ("B", "KB", "MB", "GB", "TB")
    size = float(num_bytes)
    for unit in units:
        if size < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} TB"


def format_speed(bytes_per_sec: Optional[float]) -> str:
    if bytes_per_sec is None or not math.isfinite(bytes_per_sec) or bytes_per_sec <= 0:
        return "N/A"
    return f"{format_bytes(bytes_per_sec)}/s"


def format_duration(seconds: Optional[float], *, verbose: bool = False) -> str:
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return "N/A"
    total = int(round(seconds))
    if total == 0:
        return "0s"
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs or not parts:
        parts.append(f"{secs}s")
    if verbose:
        return ", ".join(parts)
    return " ".join(parts)
