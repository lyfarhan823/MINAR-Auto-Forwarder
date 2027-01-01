"""Real-time system resource monitoring via psutil."""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import psutil

_START_TIME = time.monotonic()


@dataclass(frozen=True, slots=True)
class SystemStats:
    ram_used: int
    ram_total: int
    ram_percent: float
    cpu_percent: float
    disk_used: int
    disk_total: int
    disk_free: int
    uptime_seconds: float


def get_system_stats(work_path: Path | str = "/tmp") -> SystemStats:
    """Collect real server RAM, CPU, disk, and process uptime statistics."""
    mem = psutil.virtual_memory()
    cpu = psutil.cpu_percent(interval=None)
    target = Path(work_path)
    if not target.exists():
        target = Path("/")
    disk = shutil.disk_usage(target)
    return SystemStats(
        ram_used=int(mem.used),
        ram_total=int(mem.total),
        ram_percent=float(mem.percent),
        cpu_percent=float(cpu),
        disk_used=int(disk.used),
        disk_total=int(disk.total),
        disk_free=int(disk.free),
        uptime_seconds=max(0.0, time.monotonic() - _START_TIME),
    )
