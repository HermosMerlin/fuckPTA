"""Explicit application state tree for the state-driven TUI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, TaskRun, UserPreferences
from domain.enums import (
    FocusRegion,
    ModalState,
    OnboardingStep,
    ProblemSetLoadState,
    QueueLifecycle,
    RightPanelMode,
    ScreenMode,
    StartupPhase,
)


STARTUP_BOOTING = StartupPhase.BOOTING
STARTUP_READY = StartupPhase.READY
STARTUP_BLOCKED = StartupPhase.BLOCKED

QUEUE_IDLE = QueueLifecycle.IDLE
QUEUE_RUNNING = QueueLifecycle.RUNNING
QUEUE_PAUSE_REQUESTED = QueueLifecycle.PAUSE_REQUESTED
QUEUE_PAUSED = QueueLifecycle.PAUSED


@dataclass(slots=True)
class HealthState:
    pta_session_state: str = "missing"
    pta_message: str = ""
    api_state: str = "missing"
    api_message: str = ""
    model_name: str = ""

    def pta_label(self) -> str:
        return {
            "missing": "missing",
            "readable": "ready",
            "ready": "ready",
            "empty": "empty",
            "expired": "expired",
            "unreadable": "broken",
            "failed": "broken",
            "checking": "checking",
            "logging_in": "logging in",
        }.get(self.pta_session_state, self.pta_session_state)

    def api_label(self) -> str:
        return {
            "missing": "missing",
            "readable": "ready",
            "ready": "ready",
            "empty": "empty",
            "unreadable": "broken",
            "failed": "broken",
            "checking": "checking",
        }.get(self.api_state, self.api_state)


@dataclass(slots=True)
class BootstrapState:
    phase: str = StartupPhase.BOOTING
    first_run: bool = False


@dataclass(slots=True)
class OnboardingState:
    active: bool = False
    step: str = OnboardingStep.DONE
    api_key_input: str = ""
    solver_profile_input: str = "focused"
    queue_concurrency_input: str = "1"
    pending_auth_action: str | None = None
    last_auth_error_kind: str = ""
    last_auth_message: str = ""
    auth_result: object | None = None


@dataclass(slots=True)
class NavigationEntry:
    screen: str
    current_problem_set_id: str = ""
    center_index: int = 0
    focus_region: str = FocusRegion.CENTER


@dataclass(slots=True)
class NavigationState:
    screen: str = ScreenMode.SETS
    focus_region: str = FocusRegion.CENTER
    current_problem_set_id: str = ""
    stack: list[NavigationEntry] = field(default_factory=list)


@dataclass(slots=True)
class SelectionState:
    selected_set_ids: set[str] = field(default_factory=set)
    selected_problem_ids_by_set: dict[str, set[str]] = field(default_factory=dict)


@dataclass(slots=True)
class QueueState:
    current_task: TaskRun | None = None
    lifecycle: str = QueueLifecycle.IDLE
    worker_active: bool = False
    pause_requested: bool = False
    auto_start_when_prepared: bool = False
    last_event_message: str = ""
    snapshot: object | None = None


@dataclass(slots=True)
class UiState:
    modal: str | None = ModalState.NONE
    modal_payload: dict[str, Any] = field(default_factory=dict)
    notice_content: str = ""
    right_panel_mode: str = RightPanelMode.SUMMARY
    detail_expanded: bool = False
    attempt_detail_mode: str = "result"
    status_animation_index: int = 0
    message: str = ""
    health_snapshot: object | None = None
    hint_snapshot: object | None = None
    detail_snapshot: object | None = None
    supplement_snapshot: object | None = None
    left_action_card: object | None = None
    step_title: str = ""
    step_subtitle: str = ""
    footer_summary: str = ""


@dataclass(slots=True)
class DataState:
    problem_sets: list[ProblemSetSummary] = field(default_factory=list)
    problem_cache: dict[str, list[ProblemSummary]] = field(default_factory=dict)
    recent_tasks: list[TaskRun] = field(default_factory=list)
    attempts_for_current_item: list[AttemptRecord] = field(default_factory=list)
    problem_load_state_by_set: dict[str, str] = field(default_factory=dict)
    problem_load_error_by_set: dict[str, str] = field(default_factory=dict)
    loading_problem_set_id: str = ""
    problem_set_cards: object | None = None
    problem_cards_by_set: dict[str, object] = field(default_factory=dict)
    attempt_list_snapshot: object | None = None


@dataclass(slots=True)
class ErrorState:
    last_user_visible_error: str = ""
    refresh_error: str = ""
    ui_error: object | None = None


@dataclass(slots=True)
class AppState:
    bootstrap: BootstrapState = field(default_factory=BootstrapState)
    onboarding: OnboardingState = field(default_factory=OnboardingState)
    preferences: UserPreferences = field(default_factory=UserPreferences)
    navigation: NavigationState = field(default_factory=NavigationState)
    selection: SelectionState = field(default_factory=SelectionState)
    health: HealthState = field(default_factory=HealthState)
    queue: QueueState = field(default_factory=QueueState)
    ui: UiState = field(default_factory=UiState)
    data: DataState = field(default_factory=DataState)
    errors: ErrorState = field(default_factory=ErrorState)
    center_index_by_view: dict[str, int] = field(default_factory=dict)

    @property
    def startup_phase(self) -> str:
        return self.bootstrap.phase

    @startup_phase.setter
    def startup_phase(self, value: str) -> None:
        self.bootstrap.phase = value

    @property
    def center_view(self) -> str:
        return self.navigation.screen

    @center_view.setter
    def center_view(self, value: str) -> None:
        self.navigation.screen = value

    @property
    def focus_region(self) -> str:
        return self.navigation.focus_region

    @focus_region.setter
    def focus_region(self, value: str) -> None:
        self.navigation.focus_region = value

    @property
    def current_problem_set_id(self) -> str:
        return self.navigation.current_problem_set_id

    @current_problem_set_id.setter
    def current_problem_set_id(self, value: str) -> None:
        self.navigation.current_problem_set_id = value

    @property
    def queue_state(self) -> str:
        return self.queue.lifecycle

    @queue_state.setter
    def queue_state(self, value: str) -> None:
        self.queue.lifecycle = value

    @property
    def modal_state(self) -> str | None:
        return self.ui.modal

    @modal_state.setter
    def modal_state(self, value: str | None) -> None:
        self.ui.modal = value

    @property
    def right_panel_mode(self) -> str:
        return self.ui.right_panel_mode

    @right_panel_mode.setter
    def right_panel_mode(self, value: str) -> None:
        self.ui.right_panel_mode = value

    @property
    def loading_problem_set_id(self) -> str:
        return self.data.loading_problem_set_id

    @loading_problem_set_id.setter
    def loading_problem_set_id(self, value: str) -> None:
        self.data.loading_problem_set_id = value

    @property
    def message(self) -> str:
        return self.ui.message

    @message.setter
    def message(self, value: str) -> None:
        self.ui.message = value

    @property
    def selected_sets(self) -> set[str]:
        return self.selection.selected_set_ids

    @selected_sets.setter
    def selected_sets(self, value: set[str]) -> None:
        self.selection.selected_set_ids = value

    @property
    def selected_problems_by_set(self) -> dict[str, set[str]]:
        return self.selection.selected_problem_ids_by_set

    @selected_problems_by_set.setter
    def selected_problems_by_set(self, value: dict[str, set[str]]) -> None:
        self.selection.selected_problem_ids_by_set = value

    @property
    def pause_requested(self) -> bool:
        return self.queue.pause_requested

    @pause_requested.setter
    def pause_requested(self, value: bool) -> None:
        self.queue.pause_requested = value

    @property
    def queue_worker_active(self) -> bool:
        return self.queue.worker_active

    @queue_worker_active.setter
    def queue_worker_active(self, value: bool) -> None:
        self.queue.worker_active = value

    @property
    def status_animation_index(self) -> int:
        return self.ui.status_animation_index

    @status_animation_index.setter
    def status_animation_index(self, value: int) -> None:
        self.ui.status_animation_index = value

    def set_center_index(self, view: str, index: int) -> None:
        self.center_index_by_view[view] = max(0, index)

    def center_index(self, view: str | None = None) -> int:
        screen = view or self.center_view
        return max(0, self.center_index_by_view.get(screen, 0))

    def push_navigation(self) -> None:
        self.navigation.stack.append(
            NavigationEntry(
                screen=self.center_view,
                current_problem_set_id=self.current_problem_set_id,
                center_index=self.center_index(),
                focus_region=self.focus_region,
            )
        )

    def pop_navigation(self) -> NavigationEntry | None:
        if not self.navigation.stack:
            return None
        return self.navigation.stack.pop()

    def restore_navigation(self, entry: NavigationEntry) -> None:
        self.center_view = entry.screen
        self.current_problem_set_id = entry.current_problem_set_id
        self.set_center_index(entry.screen, entry.center_index)
        self.focus_region = entry.focus_region

    def focus_next_region(self) -> None:
        order = FocusRegion.ORDER
        index = (order.index(self.focus_region) + 1) % len(order)
        self.focus_region = order[index]

    def focus_previous_region(self) -> None:
        order = FocusRegion.ORDER
        index = (order.index(self.focus_region) - 1) % len(order)
        self.focus_region = order[index]

    def selection_count(self) -> int:
        return len(self.selected_sets) + sum(len(items) for items in self.selected_problems_by_set.values())

    def selection_snapshot(self) -> tuple[list[str], dict[str, list[str]]]:
        full_set_ids = sorted(self.selected_sets)
        subset_problem_ids = {
            set_id: sorted(problem_ids)
            for set_id, problem_ids in self.selected_problems_by_set.items()
            if problem_ids
        }
        return full_set_ids, subset_problem_ids

    def sync_onboarding_preferences(self) -> None:
        self.onboarding.solver_profile_input = self.preferences.solver_profile
        self.onboarding.queue_concurrency_input = str(self.preferences.queue_concurrency)
