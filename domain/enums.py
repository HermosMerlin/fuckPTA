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
    API_CONFIG = "api_config"
    PTA_LOGIN = "pta_login"
    PREFERENCES = "preferences"
    SETS = "sets"
    PROBLEMS = "problems"
    REVIEW_SELECTION = "review_selection"
    QUEUE = "queue"
    ATTEMPTS = "attempts"
    ONBOARDING = "onboarding"


class FocusRegion:
    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"
    MODAL = "modal"

    ORDER = (CENTER,)


class RightPanelMode:
    SUMMARY = "summary"
    TASK_LIST = "task_list"


class ModalState:
    NONE = None
    START_RUN_CONFIRM = "start_run"
    TERMINATE_CONFIRM = "terminate"
    API_CONFIG_MODAL = "api_config"
    PTA_LOGIN_CONFIRM_MODAL = "pta_login_confirm"
    PREFERENCES_MODAL = "preferences"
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


class ProblemSetLoadState:
    UNREQUESTED = "unrequested"
    LOADING = "loading"
    READY = "ready"
    FAILED = "failed"


class AvailabilityState:
    OK = "ok"
    MISSING = "missing"
    CHECKING = "checking"
    DEGRADED = "degraded"
    FAILED = "failed"
