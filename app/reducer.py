"""Pure reducer for high-level TUI state transitions."""

from __future__ import annotations

from copy import deepcopy

from app_models import UserPreferences
from domain.enums import ModalState, OnboardingStep, ProblemSetLoadState, QueueLifecycle, ScreenMode

from .actions import Action
from .commands import (
    BootstrapCheckCommand,
    ConfirmManualLoginCommand,
    LoadProblemSetCommand,
    OpenManualLoginBrowserCommand,
    PrepareAttemptsViewCommand,
    PrepareRunCommand,
    RefreshProblemSetsCommand,
    SaveApiConfigCommand,
    SavePreferencesCommand,
    StartQueueRunCommand,
    SubmitCurrentAttemptCommand,
)
from .state import AppState, QUEUE_IDLE, QUEUE_PAUSED, QUEUE_PAUSE_REQUESTED, QUEUE_RUNNING


def reduce(state: AppState, action: Action) -> tuple[AppState, list[object]]:
    next_state = deepcopy(state)
    commands: list[object] = []
    payload = action.payload

    if action.type == "bootstrap.requested":
        next_state.startup_phase = "booting"
        next_state.health.api_state = "checking"
        next_state.health.pta_session_state = "checking"
        commands.append(BootstrapCheckCommand(group="startup"))
        return next_state, commands

    if action.type == "bootstrap.completed":
        next_state.startup_phase = str(payload["phase"])
        next_state.health = payload["health"]
        next_state.message = str(payload.get("message", next_state.message))
        next_state.onboarding.active = bool(payload.get("onboarding_active", False))
        next_state.onboarding.step = str(payload.get("onboarding_step", next_state.onboarding.step))
        next_state.center_view = (
            ScreenMode.ONBOARDING if next_state.onboarding.active else next_state.center_view
        )
        if next_state.onboarding.active:
            next_state.sync_onboarding_preferences()
            next_state.focus_region = "center"
        return next_state, commands

    if action.type == "bootstrap.refresh_sets_requested":
        commands.append(
            RefreshProblemSetsCommand(
                group="problem_sets",
                return_view=ScreenMode.SETS,
                return_set_id=next_state.current_problem_set_id,
            )
        )
        return next_state, commands

    if action.type == "message.set":
        next_state.message = str(payload.get("message", ""))
        return next_state, commands

    if action.type == "notice.show":
        _open_notice(
            next_state,
            title=str(payload.get("title", "Notice")),
            body=str(payload["message"]),
        )
        return next_state, commands

    if action.type == "focus.set":
        next_state.focus_region = str(payload["focus_region"])
        return next_state, commands

    if action.type == "focus.next":
        next_state.focus_next_region()
        return next_state, commands

    if action.type == "focus.previous":
        next_state.focus_previous_region()
        return next_state, commands

    if action.type == "navigation.back":
        if next_state.modal_state is not None:
            return reduce(next_state, Action(type="modal.close"))
        entry = next_state.pop_navigation()
        if entry is not None:
            next_state.restore_navigation(entry)
            next_state.focus_region = "center"
        elif next_state.center_view == ScreenMode.PROBLEMS:
            next_state.center_view = ScreenMode.SETS
            next_state.focus_region = "center"
        elif next_state.center_view == ScreenMode.ONBOARDING and next_state.onboarding.active:
            next_state.focus_region = "center"
        return next_state, commands

    if action.type == "navigation.open_set":
        set_id = str(payload["set_id"])
        if next_state.center_view != ScreenMode.PROBLEMS or next_state.current_problem_set_id != set_id:
            next_state.push_navigation()
        next_state.center_view = ScreenMode.PROBLEMS
        next_state.current_problem_set_id = set_id
        next_state.focus_region = "center"
        next_state.set_center_index(ScreenMode.PROBLEMS, 0)
        if payload.get("cached", False):
            next_state.loading_problem_set_id = ""
            next_state.data.problem_load_state_by_set[set_id] = ProblemSetLoadState.READY
        else:
            next_state.loading_problem_set_id = set_id
            next_state.data.problem_load_state_by_set[set_id] = ProblemSetLoadState.LOADING
            commands.append(
                LoadProblemSetCommand(
                    group="problem_sets",
                    set_id=set_id,
                    open_after=bool(payload.get("open_after", True)),
                )
            )
        return next_state, commands

    if action.type == "problem_sets.refresh.requested":
        next_state.health.pta_session_state = "checking"
        commands.append(
            RefreshProblemSetsCommand(
                group="problem_sets",
                return_view=str(payload.get("return_view", next_state.center_view)),
                return_set_id=str(payload.get("return_set_id", next_state.current_problem_set_id)),
            )
        )
        return next_state, commands

    if action.type == "problem_sets.refresh.completed":
        next_state.data.problem_sets = list(payload["problem_sets"])
        next_state.health.pta_session_state = "readable"
        next_state.health.pta_message = "problem sets refreshed"
        next_state.errors.refresh_error = ""
        next_state.ui.notice_content = ""
        next_state.modal_state = ModalState.NONE
        next_state.ui.modal_payload = {}
        next_state.loading_problem_set_id = ""
        next_state.onboarding.active = False
        next_state.onboarding.step = OnboardingStep.DONE
        next_state.startup_phase = "ready"
        current_problem_set_id = str(payload.get("current_problem_set_id", next_state.current_problem_set_id))
        available_ids = {item.problem_set_id for item in next_state.data.problem_sets}
        if current_problem_set_id not in available_ids:
            current_problem_set_id = next_state.data.problem_sets[0].problem_set_id if next_state.data.problem_sets else ""
        next_state.current_problem_set_id = current_problem_set_id
        next_state.center_view = str(payload.get("return_view", ScreenMode.SETS))
        if next_state.center_view == ScreenMode.ONBOARDING:
            next_state.center_view = ScreenMode.SETS
        next_state.set_center_index(next_state.center_view, 0)
        next_state.message = str(payload.get("message", "Problem sets refreshed."))
        return next_state, commands

    if action.type == "problem_sets.refresh.failed":
        error = str(payload["error"])
        next_state.health.pta_message = error
        next_state.errors.refresh_error = error
        next_state.errors.last_user_visible_error = error
        next_state.message = f"Refresh failed: {error}"
        _open_notice(
            next_state,
            title="Problem Set Refresh Failed",
            body=f"Failed to refresh problem sets.\n\n{error}",
        )
        return next_state, commands

    if action.type == "problem_set.load.completed":
        set_id = str(payload["set_id"])
        next_state.data.problem_cache[set_id] = list(payload["problems"])
        next_state.data.problem_load_state_by_set[set_id] = ProblemSetLoadState.READY
        next_state.data.problem_load_error_by_set.pop(set_id, None)
        next_state.loading_problem_set_id = ""
        next_state.current_problem_set_id = set_id
        if payload.get("open_after", False):
            next_state.center_view = ScreenMode.PROBLEMS
        next_state.health.pta_session_state = "readable"
        next_state.health.pta_message = "problem list loaded"
        next_state.message = f"Loaded {len(next_state.data.problem_cache[set_id])} problems."
        return next_state, commands

    if action.type == "problem_set.load.failed":
        set_id = str(payload["set_id"])
        error = str(payload["error"])
        next_state.data.problem_load_state_by_set[set_id] = ProblemSetLoadState.FAILED
        next_state.data.problem_load_error_by_set[set_id] = error
        next_state.loading_problem_set_id = ""
        next_state.health.pta_session_state = "unreadable"
        next_state.health.pta_message = error
        next_state.errors.last_user_visible_error = error
        next_state.message = f"Load failed: {error}"
        return next_state, commands

    if action.type == "selection.toggle_set":
        set_id = str(payload["set_id"])
        if set_id in next_state.selected_sets:
            next_state.selected_sets.discard(set_id)
            next_state.selected_problems_by_set.pop(set_id, None)
        else:
            next_state.selected_sets.add(set_id)
            next_state.selected_problems_by_set.pop(set_id, None)
        return next_state, commands

    if action.type == "selection.toggle_problem":
        set_id = str(payload["set_id"])
        problem_id = str(payload["problem_id"])
        if set_id in next_state.selected_sets:
            next_state.selected_sets.discard(set_id)
            existing = {problem.problem_id for problem in next_state.data.problem_cache.get(set_id, [])}
            selected = existing - {problem_id}
            if selected:
                next_state.selected_problems_by_set[set_id] = selected
            else:
                next_state.selected_problems_by_set.pop(set_id, None)
            return next_state, commands

        selected = set(next_state.selected_problems_by_set.get(set_id, set()))
        if problem_id in selected:
            selected.discard(problem_id)
        else:
            selected.add(problem_id)
        if selected:
            next_state.selected_problems_by_set[set_id] = selected
        else:
            next_state.selected_problems_by_set.pop(set_id, None)
        return next_state, commands

    if action.type == "selection.remove_pending":
        set_id = str(payload["set_id"])
        problem_id = str(payload["problem_id"])
        if set_id in next_state.selected_sets:
            next_state.selected_sets.discard(set_id)
            visible = next_state.data.problem_cache.get(set_id, [])
            remaining = {problem.problem_id for problem in visible if problem.problem_id != problem_id}
            if remaining:
                next_state.selected_problems_by_set[set_id] = remaining
            else:
                next_state.selected_problems_by_set.pop(set_id, None)
            return next_state, commands

        selected = set(next_state.selected_problems_by_set.get(set_id, set()))
        selected.discard(problem_id)
        if selected:
            next_state.selected_problems_by_set[set_id] = selected
        else:
            next_state.selected_problems_by_set.pop(set_id, None)
        return next_state, commands

    if action.type == "selection.clear":
        next_state.selected_sets.clear()
        next_state.selected_problems_by_set.clear()
        return next_state, commands

    if action.type == "ui.toggle_right_panel":
        if next_state.center_view not in {ScreenMode.SETS, ScreenMode.PROBLEMS}:
            return next_state, commands
        next_state.right_panel_mode = (
            "summary" if next_state.right_panel_mode == "task_list" else "task_list"
        )
        return next_state, commands

    if action.type == "onboarding.open_api_config":
        next_state.sync_onboarding_preferences()
        next_state.modal_state = ModalState.API_CONFIG_MODAL
        next_state.ui.modal_payload = {
            "source": "onboarding",
            "step": OnboardingStep.API_CONFIG,
        }
        next_state.focus_region = "modal"
        return next_state, commands

    if action.type == "preferences.open":
        next_state.sync_onboarding_preferences()
        next_state.modal_state = ModalState.PREFERENCES_MODAL
        next_state.ui.modal_payload = {"source": "preferences"}
        next_state.focus_region = "modal"
        return next_state, commands

    if action.type == "onboarding.api_key_input.changed":
        next_state.onboarding.api_key_input = str(payload.get("value", ""))
        return next_state, commands

    if action.type in {"onboarding.solver_profile.changed", "preferences.solver_profile.changed"}:
        next_state.onboarding.solver_profile_input = str(payload.get("value", "")).strip()
        return next_state, commands

    if action.type in {"onboarding.queue_concurrency.changed", "preferences.queue_concurrency.changed"}:
        next_state.onboarding.queue_concurrency_input = str(payload.get("value", "")).strip()
        return next_state, commands

    if action.type == "onboarding.save_api_config.requested":
        next_state.health.api_state = "checking"
        next_state.focus_region = "modal"
        commands.append(
            SaveApiConfigCommand(
                group="config",
                api_key=str(payload.get("api_key", next_state.onboarding.api_key_input)),
                solver_profile=_draft_solver_profile(next_state, payload.get("solver_profile")),
                queue_concurrency=_draft_queue_concurrency(next_state, payload.get("queue_concurrency")),
            )
        )
        return next_state, commands

    if action.type == "config.save_api_config.completed":
        result = payload["result"]
        next_state.preferences = result.preferences
        next_state.sync_onboarding_preferences()
        next_state.health.api_state = "readable" if result.configured else "missing"
        next_state.health.api_message = result.message
        next_state.message = result.message
        if result.configured:
            next_state.onboarding.api_key_input = ""
            next_state.ui.notice_content = ""
            if next_state.onboarding.step == OnboardingStep.API_CONFIG:
                next_state.onboarding.active = True
                next_state.onboarding.step = OnboardingStep.PTA_LOGIN
                next_state.center_view = ScreenMode.ONBOARDING
                next_state.onboarding.last_auth_error_kind = ""
                next_state.onboarding.last_auth_message = ""
                next_state.message = "API settings saved. Continue with PTA login."
                _open_notice(
                    next_state,
                    title="API Saved",
                    body="API settings saved. Continue with PTA login.",
                )
            else:
                next_state.modal_state = ModalState.NONE
                next_state.ui.modal_payload = {}
                _open_notice(
                    next_state,
                    title="API Saved",
                    body=result.message,
                )
        else:
            next_state.ui.notice_content = result.message
        return next_state, commands

    if action.type == "preferences.save.requested":
        preferences = payload.get("preferences")
        if not isinstance(preferences, UserPreferences):
            preferences = UserPreferences(
                submission_policy=state.preferences.submission_policy,
                retry_profile=state.preferences.retry_profile,
                skip_accepted=state.preferences.skip_accepted,
                solver_mode=state.preferences.solver_mode,
                solver_profile=_draft_solver_profile(next_state),
                queue_concurrency=_draft_queue_concurrency(next_state),
            )
        commands.append(SavePreferencesCommand(group="config", preferences=preferences))
        return next_state, commands

    if action.type == "preferences.save.completed":
        result = payload.get("result")
        if result is not None:
            next_state.preferences = result.preferences
            next_state.sync_onboarding_preferences()
            next_state.message = str(result.message)
            next_state.modal_state = ModalState.NONE
            next_state.ui.modal_payload = {}
            _open_notice(
                next_state,
                title="Preferences Saved",
                body=str(result.message),
            )
        else:
            next_state.message = str(payload["message"])
        return next_state, commands

    if action.type == "auth.open_manual_login.requested":
        resume_action = str(payload.get("resume_action", "refresh_problem_sets")) or None
        next_state.onboarding.pending_auth_action = resume_action
        next_state.onboarding.last_auth_error_kind = ""
        next_state.onboarding.last_auth_message = ""
        next_state.health.pta_session_state = "logging_in"
        commands.append(
            OpenManualLoginBrowserCommand(group="auth", resume_action=resume_action)
        )
        return next_state, commands

    if action.type == "auth.open_manual_login.completed":
        result = payload["result"]
        next_state.health.pta_session_state = result.session_state
        next_state.health.pta_message = result.message
        next_state.message = result.message
        next_state.onboarding.step = OnboardingStep.PTA_LOGIN
        next_state.onboarding.active = True
        next_state.center_view = ScreenMode.ONBOARDING
        next_state.onboarding.last_auth_error_kind = result.error_kind
        next_state.onboarding.last_auth_message = result.message
        if result.success:
            next_state.modal_state = ModalState.NONE
            next_state.ui.modal_payload = {}
            next_state.focus_region = "center"
        else:
            _open_notice(
                next_state,
                title=_auth_notice_title(result.error_kind),
                body=_auth_notice_body(result.error_kind, result.message),
            )
        return next_state, commands

    if action.type == "auth.confirm_manual_login.requested":
        commands.append(
            ConfirmManualLoginCommand(
                group="auth",
                resume_action=next_state.onboarding.pending_auth_action,
            )
        )
        return next_state, commands

    if action.type == "auth.confirm_manual_login.completed":
        result = payload["result"]
        next_state.health.pta_session_state = result.session_state
        next_state.health.pta_message = result.message
        next_state.message = result.message
        next_state.onboarding.last_auth_error_kind = result.error_kind
        next_state.onboarding.last_auth_message = result.message
        if result.success and next_state.health.api_state == "readable":
            next_state.onboarding.active = False
            next_state.onboarding.step = OnboardingStep.DONE
            next_state.center_view = ScreenMode.SETS
            next_state.startup_phase = "ready"
            next_state.focus_region = "center"
            next_state.modal_state = ModalState.NONE
            next_state.ui.modal_payload = {}
            next_state.health.pta_message = "PTA login confirmed. Refreshing problem sets."
            next_state.message = next_state.health.pta_message
            next_state.onboarding.last_auth_error_kind = ""
            next_state.onboarding.last_auth_message = ""
            if result.resume_action == "refresh_problem_sets":
                commands.append(
                    RefreshProblemSetsCommand(
                        group="problem_sets",
                        return_view=ScreenMode.SETS,
                        return_set_id=next_state.current_problem_set_id,
                    )
                )
        else:
            next_state.onboarding.active = True
            next_state.onboarding.step = OnboardingStep.PTA_LOGIN
            next_state.center_view = ScreenMode.ONBOARDING
            _open_notice(
                next_state,
                title=_auth_notice_title(result.error_kind),
                body=_auth_notice_body(result.error_kind, result.message),
            )
        return next_state, commands

    if action.type == "run.requested":
        if next_state.selection_count() == 0:
            next_state.message = "No problems selected."
            return next_state, commands
        if next_state.health.api_state != "readable" or next_state.health.pta_session_state != "readable":
            next_state.modal_state = ModalState.EXECUTION_LOCKED
            next_state.ui.notice_content = "Queue execution is locked until API and PTA are both ready."
            next_state.focus_region = "modal"
            return next_state, commands
        next_state.modal_state = ModalState.START_RUN_CONFIRM
        next_state.ui.modal_payload = {"selection_count": next_state.selection_count()}
        next_state.focus_region = "modal"
        return next_state, commands

    if action.type == "run.confirmed":
        next_state.modal_state = ModalState.NONE
        next_state.ui.modal_payload = {}
        next_state.queue.auto_start_when_prepared = True
        next_state.queue_state = QueueLifecycle.PREPARING
        next_state.focus_region = "center"
        commands.append(PrepareRunCommand(group="queue"))
        return next_state, commands

    if action.type == "run.prepare.failed":
        next_state.queue_state = QueueLifecycle.IDLE
        next_state.queue.auto_start_when_prepared = False
        next_state.errors.last_user_visible_error = str(payload["reason"])
        next_state.message = str(payload["reason"])
        return next_state, commands

    if action.type == "run.prepared":
        task = payload["task"]
        next_state.queue.current_task = task
        next_state.queue.last_event_message = str(payload["message"])
        next_state.queue.pause_requested = False
        next_state.data.attempts_for_current_item = []
        for set_id, problems in dict(payload.get("missing_cache", {})).items():
            next_state.data.problem_cache[set_id] = list(problems)
        next_state.center_view = ScreenMode.QUEUE
        next_state.set_center_index(ScreenMode.QUEUE, task.current_index)
        next_state.focus_region = "center"
        next_state.queue_state = QueueLifecycle.READY
        next_state.message = str(payload["message"])
        if next_state.queue.auto_start_when_prepared:
            next_state.queue.auto_start_when_prepared = False
            next_state.queue_state = QUEUE_RUNNING
            next_state.queue.worker_active = True
            commands.append(
                StartQueueRunCommand(
                    group="queue",
                    concurrency=max(1, task.preferences.queue_concurrency),
                )
            )
        return next_state, commands

    if action.type == "queue.start.requested":
        if next_state.queue.current_task is None:
            next_state.message = "No queue is ready to run."
            return next_state, commands
        next_state.queue_state = QUEUE_RUNNING
        next_state.queue.worker_active = True
        next_state.queue.pause_requested = False
        commands.append(
            StartQueueRunCommand(
                group="queue",
                concurrency=max(1, next_state.queue.current_task.preferences.queue_concurrency),
            )
        )
        return next_state, commands

    if action.type == "queue.pause.requested":
        next_state.queue_state = QUEUE_PAUSE_REQUESTED
        next_state.queue.pause_requested = True
        next_state.message = "Pause requested."
        return next_state, commands

    if action.type == "queue.event":
        task = payload["task"]
        next_state.queue.current_task = task
        next_state.queue.worker_active = False
        next_state.queue.pause_requested = False
        next_state.queue.last_event_message = str(payload["message"])
        next_state.data.recent_tasks = [task, *[item for item in next_state.data.recent_tasks if item.task_id != task.task_id]][:40]
        next_state.queue_state = {
            "paused": QUEUE_PAUSED,
            "completed": QueueLifecycle.COMPLETED,
            "cancelled": QueueLifecycle.CANCELLED,
            "failed": QueueLifecycle.FAILED,
        }.get(task.status, QUEUE_RUNNING)
        next_state.center_view = ScreenMode.QUEUE
        next_state.set_center_index(ScreenMode.QUEUE, task.current_index)
        next_state.focus_region = "center"
        next_state.message = str(payload["message"])
        return next_state, commands

    if action.type == "queue.start.failed":
        next_state.queue.worker_active = False
        next_state.queue.pause_requested = False
        next_state.queue_state = QueueLifecycle.FAILED
        next_state.errors.last_user_visible_error = str(payload["error"])
        next_state.message = str(payload["error"])
        return next_state, commands

    if action.type == "queue.submit.requested":
        if next_state.queue.current_task is None:
            next_state.message = "No current task to submit."
            return next_state, commands
        next_state.queue.worker_active = True
        commands.append(SubmitCurrentAttemptCommand(group="queue"))
        return next_state, commands

    if action.type == "attempts.open":
        task = next_state.queue.current_task
        if task is None:
            next_state.message = "No queue selected."
            return next_state, commands
        item_index = int(payload["item_index"])
        if not (0 <= item_index < len(task.items)):
            next_state.message = "No queue item selected."
            return next_state, commands
        task.current_index = item_index
        item = task.items[item_index]
        next_state.push_navigation()
        next_state.center_view = ScreenMode.ATTEMPTS
        next_state.set_center_index(ScreenMode.ATTEMPTS, 0)
        next_state.focus_region = "center"
        next_state.data.attempts_for_current_item = []
        commands.append(
            PrepareAttemptsViewCommand(group="queue", task_id=task.task_id, item_id=item.item_id)
        )
        return next_state, commands

    if action.type == "attempts.loaded":
        next_state.data.attempts_for_current_item = list(payload["attempts"])
        if next_state.data.attempts_for_current_item:
            next_state.set_center_index(
                ScreenMode.ATTEMPTS,
                len(next_state.data.attempts_for_current_item) - 1,
            )
        else:
            next_state.set_center_index(ScreenMode.ATTEMPTS, 0)
        next_state.message = str(payload.get("message", next_state.message))
        return next_state, commands

    if action.type == "attempts.detail_mode.set":
        next_state.ui.attempt_detail_mode = str(payload["mode"])
        return next_state, commands

    if action.type == "modal.close":
        next_state.modal_state = ModalState.NONE
        next_state.ui.modal_payload = {}
        next_state.ui.notice_content = ""
        next_state.focus_region = "center"
        return next_state, commands

    return next_state, commands


def _open_notice(state: AppState, *, title: str, body: str) -> None:
    state.ui.notice_content = body
    state.ui.modal_payload = {"title": title, "body": body}
    state.modal_state = ModalState.NOTICE
    state.focus_region = "modal"


def _draft_solver_profile(state: AppState, raw_value: object | None = None) -> str:
    candidate = raw_value if raw_value is not None else state.onboarding.solver_profile_input
    return (str(candidate or state.preferences.solver_profile).strip() or "focused")


def _draft_queue_concurrency(state: AppState, raw_value: object | None = None) -> int:
    candidate = raw_value if raw_value is not None else state.onboarding.queue_concurrency_input
    try:
        return max(1, int(str(candidate or state.preferences.queue_concurrency).strip()))
    except (TypeError, ValueError):
        return max(1, int(state.preferences.queue_concurrency or 1))


def _auth_notice_title(error_kind: str) -> str:
    return {
        "browser_launch_failed": "Login Browser Failed",
        "login_incomplete": "Login Incomplete",
        "session_unreadable": "Session Unreadable",
        "auth_probe_failed": "Login Probe Failed",
    }.get(error_kind, "PTA Login")


def _auth_notice_body(error_kind: str, message: str) -> str:
    prefix = {
        "browser_launch_failed": "The browser could not be opened for manual PTA login.",
        "login_incomplete": "PTA login has not completed yet in the browser session.",
        "session_unreadable": "The PTA session could not be read after login.",
        "auth_probe_failed": "PTA login could not be verified after the browser step.",
    }.get(error_kind, "PTA login requires attention.")
    if message:
        return f"{prefix}\n\n{message}"
    return prefix
