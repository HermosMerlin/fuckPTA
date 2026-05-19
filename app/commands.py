"""Command objects emitted by the reducer for side-effect execution."""

from __future__ import annotations

from dataclasses import dataclass

from app_models import UserPreferences


@dataclass(slots=True)
class Command:
    group: str


@dataclass(slots=True)
class BootstrapCheckCommand(Command):
    reason: str = "startup"


@dataclass(slots=True)
class RefreshProblemSetsCommand(Command):
    return_view: str
    return_set_id: str = ""


@dataclass(slots=True)
class LoadProblemSetCommand(Command):
    set_id: str
    open_after: bool


@dataclass(slots=True)
class OpenManualLoginBrowserCommand(Command):
    resume_action: str | None = None


@dataclass(slots=True)
class ConfirmManualLoginCommand(Command):
    resume_action: str | None = None


@dataclass(slots=True)
class SaveApiConfigCommand(Command):
    api_key: str
    solver_profile: str
    queue_concurrency: int


@dataclass(slots=True)
class SavePreferencesCommand(Command):
    preferences: UserPreferences


@dataclass(slots=True)
class PrepareRunCommand(Command):
    pass_name: str = "prepare_queue"


@dataclass(slots=True)
class StartQueueRunCommand(Command):
    concurrency: int = 1


@dataclass(slots=True)
class PrepareAttemptsViewCommand(Command):
    task_id: str
    item_id: str


@dataclass(slots=True)
class SubmitCurrentAttemptCommand(Command):
    pass_name: str = "submit_current"
