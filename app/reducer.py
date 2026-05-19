"""Pure reducer for high-level TUI state transitions."""

from __future__ import annotations

from copy import deepcopy

from app_models import UserPreferences
from domain.enums import ModalState, OnboardingStep, ProblemSetLoadState, QueueLifecycle, ScreenMode
from domain.presentation import ApiHealth, BrowserHealth, HealthSnapshot, PtaHealth, RuntimeHealth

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
from .state import AppState, HealthState, QUEUE_IDLE, QUEUE_PAUSED, QUEUE_PAUSE_REQUESTED, QUEUE_RUNNING


def reduce(state: AppState, action: Action) -> tuple[AppState, list[object]]:
    next_state = deepcopy(state)
    commands: list[object] = []
    payload = action.payload

    if action.type == "bootstrap.requested":
        next_state.startup_phase = "booting"
        next_state.health.api_state = "checking"
        next_state.health.pta_session_state = "checking"
        _sync_health_snapshot(
            next_state,
            api_state="checking",
            api_detail="Checking API configuration.",
            pta_state="checking",
            pta_detail="Checking PTA session.",
            runtime_state="booting",
            runtime_detail="Checking API and PTA health.",
        )
        commands.append(BootstrapCheckCommand(group="startup"))
        return next_state, commands

    if action.type == "bootstrap.completed":
        next_state.startup_phase = str(payload["phase"])
        snapshot = payload.get("health_snapshot")
        if snapshot is not None:
            _apply_health_snapshot(next_state, snapshot)
        elif "health" in payload:
            next_state.health = payload["health"]
            _sync_health_snapshot(
                next_state,
                api_state=_snapshot_api_state(next_state.health.api_state),
                api_detail=next_state.health.api_message,
                model_name=next_state.health.model_name,
                pta_state=_snapshot_pta_state(next_state.health.pta_session_state),
                pta_detail=next_state.health.pta_message,
                runtime_state="ready" if _legacy_health_ready(next_state.health.api_state) and _legacy_health_ready(next_state.health.pta_session_state) else "blocked",
                runtime_detail=str(payload.get("message", next_state.message)),
            )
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
        elif next_state.center_view == ScreenMode.REVIEW_SELECTION:
            if next_state.current_problem_set_id:
                next_state.center_view = ScreenMode.PROBLEMS
            else:
                next_state.center_view = ScreenMode.SETS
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
        _sync_health_snapshot(
            next_state,
            pta_state="checking",
            pta_detail="Refreshing problem sets.",
            runtime_state="booting" if _effective_api_state(next_state) == "ready" else "blocked",
            runtime_detail="Refreshing problem sets.",
        )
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
        next_state.data.problem_set_cards = payload.get("problem_set_cards")
        next_state.health.pta_session_state = "readable"
        next_state.health.pta_message = "problem sets refreshed"
        _sync_health_snapshot(
            next_state,
            pta_state="ready",
            pta_detail="Problem sets refreshed.",
            runtime_state="ready" if _effective_api_state(next_state) == "ready" else "blocked",
            runtime_detail=str(payload.get("message", "Problem sets refreshed.")),
        )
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
        _sync_health_snapshot(
            next_state,
            pta_state="failed",
            pta_detail=error,
            runtime_state="blocked",
            runtime_detail=error,
        )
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
        card_models = payload.get("problem_cards")
        if card_models is not None:
            next_state.data.problem_cards_by_set[set_id] = card_models
        next_state.data.problem_load_state_by_set[set_id] = ProblemSetLoadState.READY
        next_state.data.problem_load_error_by_set.pop(set_id, None)
        next_state.loading_problem_set_id = ""
        next_state.current_problem_set_id = set_id
        if payload.get("open_after", False):
            next_state.center_view = ScreenMode.PROBLEMS
        next_state.health.pta_session_state = "readable"
        next_state.health.pta_message = "problem list loaded"
        _sync_health_snapshot(
            next_state,
            pta_state="ready",
            pta_detail="Problem list loaded.",
            runtime_state="ready" if _effective_api_state(next_state) == "ready" else "blocked",
            runtime_detail=f"Loaded problem set {set_id}.",
        )
        next_state.message = f"Loaded {len(next_state.data.problem_cache[set_id])} problems."
        return next_state, commands

    if action.type == "problem_set.load.failed":
        set_id = str(payload["set_id"])
        error = str(payload["error"])
        next_state.errors.ui_error = payload.get("ui_error")
        next_state.data.problem_load_state_by_set[set_id] = ProblemSetLoadState.FAILED
        next_state.data.problem_load_error_by_set[set_id] = error
        next_state.loading_problem_set_id = ""
        next_state.health.pta_session_state = "unreadable"
        next_state.health.pta_message = error
        _sync_health_snapshot(
            next_state,
            pta_state="failed",
            pta_detail=error,
            runtime_state="blocked",
            runtime_detail=error,
        )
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
        _sync_problem_set_card_selection(next_state)
        _sync_problem_card_selection(next_state, set_id)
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
            _sync_problem_set_card_selection(next_state)
            _sync_problem_card_selection(next_state, set_id)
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
        _sync_problem_set_card_selection(next_state)
        _sync_problem_card_selection(next_state, set_id)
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
            _sync_problem_set_card_selection(next_state)
            _sync_problem_card_selection(next_state, set_id)
            return next_state, commands

        selected = set(next_state.selected_problems_by_set.get(set_id, set()))
        selected.discard(problem_id)
        if selected:
            next_state.selected_problems_by_set[set_id] = selected
        else:
            next_state.selected_problems_by_set.pop(set_id, None)
        _sync_problem_set_card_selection(next_state)
        _sync_problem_card_selection(next_state, set_id)
        if next_state.center_view == ScreenMode.REVIEW_SELECTION and next_state.selection_count() == 0:
            next_state.center_view = ScreenMode.SETS
            next_state.focus_region = "center"
            next_state.message = "Selection is empty. Back to problem sets."
        return next_state, commands

    if action.type == "selection.clear":
        next_state.selected_sets.clear()
        next_state.selected_problems_by_set.clear()
        _sync_problem_set_card_selection(next_state)
        for set_id in list(next_state.data.problem_cards_by_set):
            _sync_problem_card_selection(next_state, set_id)
        if next_state.center_view == ScreenMode.REVIEW_SELECTION:
            next_state.center_view = ScreenMode.SETS
            next_state.focus_region = "center"
            next_state.message = "Selection cleared. Back to problem sets."
        return next_state, commands

    if action.type == "ui.toggle_right_panel":
        if next_state.center_view not in {ScreenMode.SETS, ScreenMode.PROBLEMS, ScreenMode.REVIEW_SELECTION}:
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
        _sync_health_snapshot(
            next_state,
            api_state="checking",
            api_detail="Saving API configuration.",
            runtime_state="booting",
            runtime_detail="Saving API configuration.",
        )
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
        _sync_health_snapshot(
            next_state,
            api_state="ready" if result.configured else "missing",
            api_detail=result.message,
            runtime_state="ready" if result.configured and _effective_pta_state(next_state) == "ready" else "blocked",
            runtime_detail=result.message,
        )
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
        _sync_health_snapshot(
            next_state,
            pta_state="logging_in",
            pta_detail="Opening PTA login browser.",
            runtime_state="booting" if _effective_api_state(next_state) == "ready" else "blocked",
            runtime_detail="Manual PTA login is in progress.",
        )
        commands.append(
            OpenManualLoginBrowserCommand(group="auth", resume_action=resume_action)
        )
        return next_state, commands

    if action.type == "auth.open_manual_login.completed":
        result = payload["result"]
        next_state.onboarding.auth_result = result
        next_state.health.pta_session_state = result.session_state
        next_state.health.pta_message = result.message
        _sync_health_snapshot(
            next_state,
            pta_state=str(getattr(result, "state", "")) or _snapshot_pta_state(result.session_state),
            pta_detail=result.message,
            browser_state=str(getattr(result, "browser_state", "")) or None,
            browser_detail=str(getattr(result, "browser_label", "")) or None,
            runtime_state="ready" if _effective_api_state(next_state) == "ready" and (str(getattr(result, "state", "")) or _snapshot_pta_state(result.session_state)) == "ready" else ("booting" if (str(getattr(result, "state", "")) or _snapshot_pta_state(result.session_state)) == "logging_in" else "blocked"),
            runtime_detail=result.message,
        )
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
        next_state.onboarding.auth_result = result
        next_state.health.pta_session_state = result.session_state
        next_state.health.pta_message = result.message
        auth_state = str(getattr(result, "state", "")) or _snapshot_pta_state(result.session_state)
        _sync_health_snapshot(
            next_state,
            pta_state=auth_state,
            pta_detail=result.message,
            browser_state=str(getattr(result, "browser_state", "")) or None,
            browser_detail=str(getattr(result, "browser_label", "")) or None,
            runtime_state="ready" if _effective_api_state(next_state) == "ready" and auth_state == "ready" else ("booting" if auth_state == "logging_in" else "blocked"),
            runtime_detail=result.message,
        )
        next_state.message = result.message
        next_state.onboarding.last_auth_error_kind = result.error_kind
        next_state.onboarding.last_auth_message = result.message
        if result.success and _effective_api_state(next_state) == "ready":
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
            next_state.onboarding.auth_result = result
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
        if _effective_api_state(next_state) != "ready" or _effective_pta_state(next_state) != "ready":
            next_state.modal_state = ModalState.EXECUTION_LOCKED
            next_state.ui.notice_content = "Queue execution is locked until API and PTA are both ready."
            next_state.focus_region = "modal"
            return next_state, commands
        if next_state.center_view != ScreenMode.REVIEW_SELECTION:
            next_state.push_navigation()
        next_state.center_view = ScreenMode.REVIEW_SELECTION
        next_state.set_center_index(ScreenMode.REVIEW_SELECTION, 0)
        next_state.focus_region = "center"
        next_state.message = "Review the selected scope before queue preparation."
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
        next_state.queue.snapshot = payload.get("queue_snapshot")
        next_state.queue.last_event_message = str(payload["message"])
        next_state.queue.pause_requested = False
        next_state.data.attempts_for_current_item = []
        next_state.data.attempt_list_snapshot = None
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
        next_state.queue.snapshot = payload.get("queue_snapshot")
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
        next_state.data.attempt_list_snapshot = None
        commands.append(
            PrepareAttemptsViewCommand(group="queue", task_id=task.task_id, item_id=item.item_id)
        )
        return next_state, commands

    if action.type == "attempts.loaded":
        next_state.data.attempts_for_current_item = list(payload["attempts"])
        next_state.data.attempt_list_snapshot = payload.get("attempt_list_snapshot")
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


def _apply_health_snapshot(state: AppState, snapshot: object) -> None:
    api = getattr(snapshot, "api", None)
    pta = getattr(snapshot, "pta", None)
    state.ui.health_snapshot = snapshot
    state.health = HealthState(
        pta_session_state=_legacy_pta_state(getattr(pta, "state", "")),
        pta_message=getattr(pta, "detail", ""),
        api_state=_legacy_api_state(getattr(api, "state", "")),
        api_message=getattr(api, "detail", ""),
        model_name=getattr(api, "model", ""),
    )


def _sync_health_snapshot(
    state: AppState,
    *,
    api_state: str | None = None,
    api_detail: str | None = None,
    model_name: str | None = None,
    pta_state: str | None = None,
    pta_detail: str | None = None,
    browser_state: str | None = None,
    browser_detail: str | None = None,
    runtime_state: str | None = None,
    runtime_detail: str | None = None,
) -> None:
    snapshot = state.ui.health_snapshot
    if not isinstance(snapshot, HealthSnapshot):
        snapshot = HealthSnapshot(
            api=ApiHealth(
                state=_snapshot_api_state(state.health.api_state),
                label=_api_label(_snapshot_api_state(state.health.api_state)),
                detail=state.health.api_message,
                model=state.health.model_name,
            ),
            pta=PtaHealth(
                state=_snapshot_pta_state(state.health.pta_session_state),
                label=_pta_label(_snapshot_pta_state(state.health.pta_session_state)),
                detail=state.health.pta_message,
            ),
            browser=BrowserHealth(
                state="unavailable",
                label=_browser_label("unavailable"),
                detail="",
            ),
            runtime=RuntimeHealth(
                state=_runtime_state(_snapshot_api_state(state.health.api_state), _snapshot_pta_state(state.health.pta_session_state)),
                label=_runtime_label(_runtime_state(_snapshot_api_state(state.health.api_state), _snapshot_pta_state(state.health.pta_session_state))),
                detail=state.message,
            ),
        )
        state.ui.health_snapshot = snapshot

    if api_state is not None:
        snapshot.api.state = api_state
        snapshot.api.label = _api_label(api_state)
    if api_detail is not None:
        snapshot.api.detail = api_detail
    if model_name is not None:
        snapshot.api.model = model_name

    if pta_state is not None:
        snapshot.pta.state = pta_state
        snapshot.pta.label = _pta_label(pta_state)
    if pta_detail is not None:
        snapshot.pta.detail = pta_detail

    if browser_state is not None:
        snapshot.browser.state = browser_state
        snapshot.browser.label = _browser_label(browser_state)
    if browser_detail is not None:
        snapshot.browser.detail = browser_detail

    resolved_runtime_state = runtime_state or _runtime_state(snapshot.api.state, snapshot.pta.state)
    snapshot.runtime.state = resolved_runtime_state
    snapshot.runtime.label = _runtime_label(resolved_runtime_state)
    if runtime_detail is not None:
        snapshot.runtime.detail = runtime_detail

    state.health.api_state = _legacy_api_state(snapshot.api.state)
    state.health.api_message = snapshot.api.detail
    state.health.model_name = snapshot.api.model
    state.health.pta_session_state = _legacy_pta_state(snapshot.pta.state)
    state.health.pta_message = snapshot.pta.detail


def _effective_api_state(state: AppState) -> str:
    snapshot = state.ui.health_snapshot
    if isinstance(snapshot, HealthSnapshot):
        return snapshot.api.state
    return _snapshot_api_state(state.health.api_state)


def _effective_pta_state(state: AppState) -> str:
    snapshot = state.ui.health_snapshot
    if isinstance(snapshot, HealthSnapshot):
        return snapshot.pta.state
    return _snapshot_pta_state(state.health.pta_session_state)


def _legacy_health_ready(state: str) -> bool:
    return state == "readable"


def _snapshot_api_state(state: str) -> str:
    return {
        "readable": "ready",
        "unreadable": "failed",
    }.get(state, state)


def _snapshot_pta_state(state: str) -> str:
    return {
        "readable": "ready",
        "empty": "expired",
        "unreadable": "failed",
    }.get(state, state)


def _legacy_api_state(state: str) -> str:
    return {
        "ready": "readable",
        "failed": "unreadable",
    }.get(state, state)


def _legacy_pta_state(state: str) -> str:
    return {
        "ready": "readable",
        "expired": "empty",
        "failed": "unreadable",
    }.get(state, state)


def _runtime_state(api_state: str, pta_state: str) -> str:
    if api_state == "ready" and pta_state == "ready":
        return "ready"
    if api_state == "checking" or pta_state in {"checking", "logging_in"}:
        return "booting"
    return "blocked"


def _api_label(state: str) -> str:
    return {
        "missing": "Missing API",
        "checking": "Checking API",
        "ready": "API Ready",
        "failed": "API Failed",
    }.get(state, state)


def _pta_label(state: str) -> str:
    return {
        "missing": "Missing PTA Session",
        "checking": "Checking PTA",
        "logging_in": "Logging Into PTA",
        "ready": "PTA Ready",
        "expired": "PTA Session Expired",
        "failed": "PTA Failed",
    }.get(state, state)


def _browser_label(state: str) -> str:
    return {
        "hidden": "Hidden Browser",
        "visible_login": "Visible Login Browser",
        "detached": "Detached Browser",
        "unavailable": "Browser Unavailable",
    }.get(state, state)


def _runtime_label(state: str) -> str:
    return {
        "booting": "Booting",
        "blocked": "Blocked",
        "ready": "Ready",
    }.get(state, state)


def _sync_problem_set_card_selection(state: AppState) -> None:
    cards = state.data.problem_set_cards
    if not isinstance(cards, list):
        return
    selected_set_ids = set(state.selected_sets)
    selected_set_ids.update(set_id for set_id, problems in state.selected_problems_by_set.items() if problems)
    for card in cards:
        if hasattr(card, "selected"):
            card.selected = getattr(card, "problem_set_id", "") in selected_set_ids


def _sync_problem_card_selection(state: AppState, set_id: str) -> None:
    cards = state.data.problem_cards_by_set.get(set_id)
    if not isinstance(cards, list):
        return
    selected_problem_ids = set(state.selected_problems_by_set.get(set_id, set()))
    if set_id in state.selected_sets:
        selected_problem_ids = {getattr(card, "problem_id", "") for card in cards}
    for card in cards:
        if hasattr(card, "selected"):
            card.selected = getattr(card, "problem_id", "") in selected_problem_ids
