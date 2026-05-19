"""Public TUI package entrypoints."""

from __future__ import annotations

from app.state import (
    HealthState,
    QUEUE_IDLE,
    QUEUE_PAUSED,
    QUEUE_PAUSE_REQUESTED,
    QUEUE_RUNNING,
    STARTUP_BLOCKED,
    STARTUP_BOOTING,
    STARTUP_READY,
)
from local_store import LocalStore

__all__ = [
    "AppShell",
    "HealthState",
    "LocalStore",
    "QUEUE_IDLE",
    "QUEUE_PAUSED",
    "QUEUE_PAUSE_REQUESTED",
    "QUEUE_RUNNING",
    "STARTUP_BLOCKED",
    "STARTUP_BOOTING",
    "STARTUP_READY",
]


def __getattr__(name: str):
    if name == "AppShell":
        from .shell import AppShell

        return AppShell
    raise AttributeError(name)
