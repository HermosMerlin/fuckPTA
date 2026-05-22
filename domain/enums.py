"""Small string enums used by the reworked TUI architecture."""

from __future__ import annotations


class StartupPhase:
    BOOTING = "booting"
    READY = "ready"
    BLOCKED = "blocked"


class OnboardingStep:
    API_CONFIG = "api_config"
    PTA_LOGIN = "pta_login"
    DONE = "done"


class ScreenMode:
    HOME = "home"
    QUEUE = "queue"
    ONBOARDING = "onboarding"


class FocusRegion:
    CENTER = "center"
    RIGHT = "right"
    MODAL = "modal"

    ORDER = (CENTER,)


class RightPanelMode:
    SUMMARY = "summary"


class ModalState:
    NONE = None
    API_CONFIG_MODAL = "api_config"
    PTA_LOGIN_MODAL = "pta_login"
    EXECUTION_LOCKED = "execution-locked"
    NOTICE = "notice"


class QueueLifecycle:
    IDLE = "idle"
    PREPARING = "preparing"
    READY = "ready"
    RUNNING = "running"
    PAUSE_REQUESTED = "pause_requested"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class AvailabilityState:
    OK = "ok"
    MISSING = "missing"
    CHECKING = "checking"
    DEGRADED = "degraded"
    FAILED = "failed"
