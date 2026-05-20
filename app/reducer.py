"""Pure reducer for high-level TUI state transitions."""

from __future__ import annotations

from copy import deepcopy

from app_models import UserPreferences
from domain.enums import ModalState, OnboardingStep, ProblemSetLoadState, QueueLifecycle, ScreenMode
from domain.presentation import (
    ApiHealth,
    AttemptListSnapshot,
    BrowserHealth,
    HealthSnapshot,
    PtaHealth,
    QueueSnapshot,
    RuntimeHealth,
)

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
from .state import AppState, HealthState, QUEUE_PAUSED, QUEUE_PAUSE_REQUESTED, QUEUE_RUNNING


def reduce(state: AppState, action: Action) -> tuple[AppState, list[object]]:
    next_state = deepcopy(state)
    commands: list[object] = []
    payload = action.payload

    if action.type == "bootstrap.requested":
        next_state.startup_phase = "booting"
        _sync_health_snapshot(
            next_state,
            api_state="checking",
            api_detail="正在检查 API 配置。",
            pta_state="checking",
            pta_detail="正在检查 PTA 会话。",
            runtime_state="booting",
            runtime_detail="正在检查 API 与 PTA 状态。",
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
                runtime_state="ready"
                if _legacy_health_ready(next_state.health.api_state) and _legacy_health_ready(next_state.health.pta_session_state)
                else "blocked",
                runtime_detail=str(payload.get("message", next_state.message)),
            )
        next_state.message = str(payload.get("message", next_state.message))
        next_state.onboarding.active = bool(payload.get("onboarding_active", False))
        next_state.onboarding.step = str(payload.get("onboarding_step", next_state.onboarding.step))
        next_state.center_view = ScreenMode.HOME
        next_state.focus_region = "center"
        next_state.sync_onboarding_preferences()
        return next_state, commands

    if action.type == "bootstrap.refresh_sets_requested":
        commands.append(
            RefreshProblemSetsCommand(
                group="problem_sets",
                return_view=ScreenMode.HOME,
                return_set_id=next_state.current_problem_set_id,
            )
        )
        return next_state, commands

    if action.type == "message.set":
        next_state.message = str(payload.get("message", ""))
        return next_state, commands

    if action.type == "notice.show":
        _open_notice(next_state, title=str(payload.get("title", "提示")), body=str(payload["message"]))
        return next_state, commands

    if action.type == "focus.set":
        next_state.focus_region = str(payload.get("focus_region", "center"))
        return next_state, commands

    if action.type == "focus.next":
        next_state.focus_next_region()
        return next_state, commands

    if action.type == "focus.previous":
        next_state.focus_previous_region()
        return next_state, commands

    if action.type == "navigation.back":
        if next_state.modal_state is not None:
            return reduce(next_state, Action(type="modal.cancel"))
        if next_state.center_view == ScreenMode.API_CONFIG:
            _open_confirm(
                next_state,
                title="离开 API 配置？",
                body="当前有未保存的 API 配置草稿。\n\nEnter 返回首页，Esc 继续编辑。",
                confirm_action="navigation.back.confirmed",
                modal_state=ModalState.API_CONFIG_MODAL,
            )
            return next_state, commands
        if next_state.center_view == ScreenMode.PTA_LOGIN:
            _open_confirm(
                next_state,
                title="离开 PTA 登录？",
                body="当前登录浏览器可能仍在运行。\n\nEnter 返回首页，Esc 继续停留在登录页。",
                confirm_action="navigation.back.confirmed",
                modal_state=ModalState.PTA_LOGIN_CONFIRM_MODAL,
            )
            return next_state, commands
        entry = next_state.pop_navigation()
        if entry is not None:
            next_state.restore_navigation(entry)
        else:
            next_state.center_view = ScreenMode.HOME
            next_state.current_problem_set_id = ""
        next_state.focus_region = "center"
        return next_state, commands

    if action.type == "navigation.back.confirmed":
        entry = next_state.pop_navigation()
        if entry is not None:
            next_state.restore_navigation(entry)
        else:
            next_state.center_view = ScreenMode.HOME
            next_state.current_problem_set_id = ""
        next_state.focus_region = "center"
        return next_state, commands

    if action.type == "navigation.open_home":
        next_state.center_view = ScreenMode.HOME
        next_state.focus_region = "center"
        next_state.set_center_index(ScreenMode.HOME, int(payload.get("index", next_state.center_index(ScreenMode.HOME))))
        return next_state, commands

    if action.type == "navigation.open_api_config":
        _open_page(next_state, ScreenMode.API_CONFIG, index=int(payload.get("index", 0)))
        return next_state, commands

    if action.type == "navigation.open_pta_login":
        _open_page(next_state, ScreenMode.PTA_LOGIN, index=int(payload.get("index", 0)))
        return next_state, commands

    if action.type == "navigation.open_preferences":
        _open_page(next_state, ScreenMode.PREFERENCES, index=int(payload.get("index", 0)))
        next_state.sync_onboarding_preferences()
        return next_state, commands

    if action.type == "navigation.open_sets":
        _open_page(next_state, ScreenMode.SETS, index=int(payload.get("index", next_state.center_index(ScreenMode.SETS))))
        return next_state, commands

    if action.type == "navigation.open_queue":
        if next_state.queue.current_task is None and next_state.queue.snapshot is None:
            next_state.message = "当前没有可恢复的队列。"
            return next_state, commands
        _open_page(
            next_state,
            ScreenMode.QUEUE,
            index=int(payload.get("index", (_queue_snapshot_current_index(next_state.queue.snapshot) if next_state.queue.snapshot is not None else next_state.queue.current_task.current_index) or 0)),
        )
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
            pta_detail="正在刷新题集。",
            runtime_state="booting" if _effective_api_state(next_state) == "ready" else "blocked",
            runtime_detail="正在刷新题集。",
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
        next_state.health.pta_message = "题集已刷新。"
        _sync_health_snapshot(
            next_state,
            pta_state="ready",
            pta_detail="题集已刷新。",
            runtime_state="ready" if _effective_api_state(next_state) == "ready" else "blocked",
            runtime_detail=str(payload.get("message", "题集已刷新。")),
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
        available_ids = _problem_set_card_ids(next_state.data.problem_set_cards)
        if not available_ids:
            available_ids = [item.problem_set_id for item in next_state.data.problem_sets]
        if current_problem_set_id not in set(available_ids):
            current_problem_set_id = available_ids[0] if available_ids else ""
        next_state.current_problem_set_id = current_problem_set_id
        next_state.center_view = str(payload.get("return_view", ScreenMode.HOME))
        if next_state.center_view == ScreenMode.ONBOARDING:
            next_state.center_view = ScreenMode.HOME
        next_state.set_center_index(next_state.center_view, 0)
        next_state.focus_region = "center"
        next_state.message = str(payload.get("message", "题集已刷新。"))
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
        next_state.message = f"刷新失败：{error}"
        _open_notice(next_state, title="题集刷新失败", body=error)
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
        next_state.health.pta_message = "题目列表已加载。"
        _sync_health_snapshot(
            next_state,
            pta_state="ready",
            pta_detail="题目列表已加载。",
            runtime_state="ready" if _effective_api_state(next_state) == "ready" else "blocked",
            runtime_detail=f"已加载题集 {set_id}。",
        )
        next_state.message = f"已加载 {len(next_state.data.problem_cache[set_id])} 道题目。"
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
        next_state.message = f"加载失败：{error}"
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
        selected = set(next_state.selected_problems_by_set.get(set_id, set()))
        selected.discard(problem_id)
        if selected:
            next_state.selected_problems_by_set[set_id] = selected
        else:
            next_state.selected_problems_by_set.pop(set_id, None)
        _sync_problem_set_card_selection(next_state)
        _sync_problem_card_selection(next_state, set_id)
        return next_state, commands

    if action.type == "selection.clear":
        next_state.selected_sets.clear()
        next_state.selected_problems_by_set.clear()
        _sync_problem_set_card_selection(next_state)
        for set_id in list(next_state.data.problem_cards_by_set):
            _sync_problem_card_selection(next_state, set_id)
        return next_state, commands

    if action.type == "ui.toggle_right_panel":
        return next_state, commands

    if action.type == "onboarding.open_api_config":
        return reduce(next_state, Action(type="navigation.open_api_config"))

    if action.type == "auth.login_prompt.open":
        return reduce(next_state, Action(type="navigation.open_pta_login"))

    if action.type == "preferences.open":
        return reduce(next_state, Action(type="navigation.open_preferences"))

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
            api_detail="正在保存 API 配置。",
            runtime_state="booting",
            runtime_detail="正在保存 API 配置。",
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
            next_state.onboarding.active = _effective_pta_state(next_state) != "ready"
            next_state.onboarding.step = OnboardingStep.PTA_LOGIN if next_state.onboarding.active else OnboardingStep.DONE
            next_state.onboarding.last_auth_error_kind = ""
            next_state.onboarding.last_auth_message = ""
        else:
            next_state.onboarding.active = True
            next_state.onboarding.step = OnboardingStep.API_CONFIG
        _open_notice(
            next_state,
            title="API 配置已保存" if result.configured else "API 配置未完成",
            body=result.message,
        )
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
        result = payload["result"]
        next_state.preferences = result.preferences
        next_state.sync_onboarding_preferences()
        next_state.message = result.message
        next_state.center_view = ScreenMode.PREFERENCES
        _open_notice(
            next_state,
            title="偏好设置已保存",
            body=result.message,
        )
        return next_state, commands

    if action.type == "auth.open_manual_login.requested":
        commands.append(
            OpenManualLoginBrowserCommand(
                group="auth",
                resume_action=str(payload.get("resume_action", next_state.onboarding.pending_auth_action or "")) or None,
            )
        )
        return next_state, commands

    if action.type == "auth.open_manual_login.completed":
        result = payload["result"]
        next_state.onboarding.auth_result = result
        next_state.onboarding.pending_auth_action = result.resume_action or next_state.onboarding.pending_auth_action
        next_state.health.pta_session_state = result.session_state
        next_state.health.pta_message = result.message
        auth_state = str(getattr(result, "state", "")) or _snapshot_pta_state(result.session_state)
        _sync_health_snapshot(
            next_state,
            pta_state=auth_state,
            pta_detail=result.message,
            browser_state=str(getattr(result, "browser_state", "")) or None,
            browser_detail=str(getattr(result, "browser_label", "")) or None,
            runtime_state="ready"
            if _effective_api_state(next_state) == "ready" and auth_state == "ready"
            else ("booting" if auth_state == "logging_in" else "blocked"),
            runtime_detail=result.message,
        )
        next_state.message = result.message
        next_state.onboarding.step = OnboardingStep.PTA_LOGIN
        next_state.onboarding.active = True
        next_state.center_view = ScreenMode.PTA_LOGIN
        next_state.onboarding.last_auth_error_kind = result.error_kind
        next_state.onboarding.last_auth_message = result.message
        if result.success:
            _open_notice(next_state, title="浏览器已打开", body=result.message)
        else:
            _open_notice(next_state, title=_auth_notice_title(result.error_kind), body=_auth_notice_body(result.error_kind, result.message))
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
        next_state.onboarding.pending_auth_action = result.resume_action or next_state.onboarding.pending_auth_action
        next_state.health.pta_session_state = result.session_state
        next_state.health.pta_message = result.message
        auth_state = str(getattr(result, "state", "")) or _snapshot_pta_state(result.session_state)
        _sync_health_snapshot(
            next_state,
            pta_state=auth_state,
            pta_detail=result.message,
            browser_state=str(getattr(result, "browser_state", "")) or None,
            browser_detail=str(getattr(result, "browser_label", "")) or None,
            runtime_state="ready"
            if _effective_api_state(next_state) == "ready" and auth_state == "ready"
            else ("booting" if auth_state == "logging_in" else "blocked"),
            runtime_detail=result.message,
        )
        next_state.message = result.message
        next_state.onboarding.last_auth_error_kind = result.error_kind
        next_state.onboarding.last_auth_message = result.message
        if result.success:
            next_state.onboarding.active = True
            next_state.onboarding.step = OnboardingStep.PTA_LOGIN
            next_state.center_view = ScreenMode.PTA_LOGIN
            next_state.focus_region = "center"
            body = "登录态已确认。\n\n按 Enter 返回首页。"
            if (result.resume_action or next_state.onboarding.pending_auth_action or "") == "refresh_problem_sets":
                body = "登录态已确认。\n\n按 Enter 返回首页并刷新题集。"
            _open_notice(
                next_state,
                title="PTA 登录已确认",
                body=body,
                confirm_action="auth.login.success.acknowledged",
                confirm_payload={"resume_action": result.resume_action or next_state.onboarding.pending_auth_action or ""},
            )
        else:
            next_state.onboarding.active = True
            next_state.onboarding.step = OnboardingStep.PTA_LOGIN
            next_state.center_view = ScreenMode.PTA_LOGIN
            _open_notice(next_state, title=_auth_notice_title(result.error_kind), body=_auth_notice_body(result.error_kind, result.message))
        return next_state, commands

    if action.type == "auth.login.success.acknowledged":
        resume_action = str(payload.get("resume_action", next_state.onboarding.pending_auth_action or "")) or None
        next_state.onboarding.active = False
        next_state.onboarding.step = OnboardingStep.DONE
        next_state.center_view = ScreenMode.HOME
        next_state.startup_phase = "ready"
        next_state.focus_region = "center"
        next_state.onboarding.last_auth_error_kind = ""
        next_state.onboarding.last_auth_message = ""
        next_state.onboarding.pending_auth_action = None
        next_state.message = "PTA 登录已确认，正在刷新题集。" if resume_action == "refresh_problem_sets" else "PTA 登录已确认。"
        if resume_action == "refresh_problem_sets":
            commands.append(
                RefreshProblemSetsCommand(
                    group="problem_sets",
                    return_view=ScreenMode.HOME,
                    return_set_id=next_state.current_problem_set_id,
                )
            )
        return next_state, commands

    if action.type == "run.requested":
        if next_state.selection_count() == 0:
            next_state.message = "请先选择题目。"
            return next_state, commands
        if _effective_api_state(next_state) != "ready":
            next_state.message = "请先完成 API 配置。"
            return reduce(next_state, Action(type="navigation.open_api_config"))
        if _effective_pta_state(next_state) != "ready":
            next_state.message = "请先完成 PTA 登录。"
            return reduce(next_state, Action(type="navigation.open_pta_login"))
        next_state.queue.auto_start_when_prepared = True
        next_state.queue_state = QueueLifecycle.PREPARING
        next_state.focus_region = "center"
        commands.append(PrepareRunCommand(group="queue"))
        return next_state, commands

    if action.type == "run.confirmed":
        return reduce(next_state, Action(type="run.requested"))

    if action.type == "run.prepare.failed":
        next_state.queue_state = QueueLifecycle.IDLE
        next_state.queue.auto_start_when_prepared = False
        next_state.errors.last_user_visible_error = str(payload["reason"])
        next_state.message = str(payload["reason"])
        return next_state, commands

    if action.type == "run.prepared":
        task = payload["task"]
        queue_snapshot = payload.get("queue_snapshot")
        next_state.queue.current_task = task
        next_state.queue.snapshot = queue_snapshot
        next_state.queue.last_event_message = str(payload["message"])
        next_state.queue.pause_requested = False
        next_state.data.attempts_for_current_item = []
        next_state.data.attempt_list_snapshot = None
        next_state.data.current_attempt_preview = ""
        next_state.data.current_attempt_preview_item_id = ""
        next_state.data.current_attempt_preview_attempt_id = ""
        for set_id, problems in dict(payload.get("missing_cache", {})).items():
            next_state.data.problem_cache[set_id] = list(problems)
        next_state.center_view = ScreenMode.QUEUE
        next_state.set_center_index(ScreenMode.QUEUE, _sync_queue_task_index(task, queue_snapshot))
        next_state.focus_region = "center"
        next_state.queue_state = QueueLifecycle.READY
        next_state.message = str(payload["message"])
        if next_state.queue.auto_start_when_prepared:
            next_state.queue.auto_start_when_prepared = False
            next_state.queue_state = QUEUE_RUNNING
            next_state.queue.worker_active = True
            commands.append(StartQueueRunCommand(group="queue", concurrency=max(1, task.preferences.queue_concurrency)))
        return next_state, commands

    if action.type == "queue.start.requested":
        if next_state.queue.current_task is None:
            next_state.message = "当前没有可运行的队列。"
            return next_state, commands
        next_state.queue_state = QUEUE_RUNNING
        next_state.queue.worker_active = True
        next_state.queue.pause_requested = False
        commands.append(StartQueueRunCommand(group="queue", concurrency=max(1, next_state.queue.current_task.preferences.queue_concurrency)))
        return next_state, commands

    if action.type == "queue.pause.requested":
        next_state.queue_state = QUEUE_PAUSE_REQUESTED
        next_state.queue.pause_requested = True
        next_state.message = "已请求暂停队列。"
        return next_state, commands

    if action.type == "queue.event":
        task = payload["task"]
        queue_snapshot = payload.get("queue_snapshot")
        next_state.queue.current_task = task
        next_state.queue.snapshot = queue_snapshot
        next_state.queue.worker_active = False
        next_state.queue.pause_requested = False
        next_state.queue.last_event_message = str(payload["message"])
        next_state.data.recent_tasks = [task, *[item for item in next_state.data.recent_tasks if item.task_id != task.task_id]][:40]
        next_state.queue_state = {
            "paused": QUEUE_PAUSED,
            "completed": QueueLifecycle.COMPLETED,
            "cancelled": QueueLifecycle.CANCELLED,
            "failed": QueueLifecycle.FAILED,
        }.get(task.status, QueueLifecycle.RUNNING)
        next_state.data.attempts_for_current_item = []
        next_state.data.attempt_list_snapshot = None
        next_state.center_view = ScreenMode.QUEUE
        next_state.set_center_index(ScreenMode.QUEUE, _sync_queue_task_index(task, queue_snapshot))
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
            next_state.message = "当前没有可提交的队列任务。"
            return next_state, commands
        next_state.queue.worker_active = True
        commands.append(SubmitCurrentAttemptCommand(group="queue"))
        return next_state, commands

    if action.type == "attempts.open":
        task = next_state.queue.current_task
        queue_snapshot = next_state.queue.snapshot
        if task is None and queue_snapshot is None:
            next_state.message = "当前没有可查看的队列。"
            return next_state, commands
        item_index = int(payload["item_index"])
        item_id = _queue_snapshot_item_id(queue_snapshot, item_index) if queue_snapshot is not None else ""
        task_id = str(getattr(queue_snapshot, "task_id", "") or "") if queue_snapshot is not None else ""
        if not item_id:
            if task is None or not (0 <= item_index < len(task.items)):
                next_state.message = "当前没有选中的队列项。"
                return next_state, commands
            item_id = task.items[item_index].item_id
            task_id = task.task_id
        if task is not None and 0 <= item_index < len(task.items):
            task.current_index = item_index
            task_id = task.task_id
        next_state.push_navigation()
        next_state.center_view = ScreenMode.ATTEMPTS
        next_state.set_center_index(ScreenMode.ATTEMPTS, 0)
        next_state.focus_region = "center"
        next_state.data.attempts_for_current_item = []
        next_state.data.attempt_list_snapshot = None
        commands.append(PrepareAttemptsViewCommand(group="queue", task_id=task_id, item_id=item_id))
        return next_state, commands

    if action.type == "attempts.loaded":
        next_state.data.attempts_for_current_item = list(payload["attempts"])
        next_state.data.attempt_list_snapshot = payload.get("attempt_list_snapshot")
        attempt_index = _attempt_snapshot_selected_index(next_state.data.attempt_list_snapshot)
        if attempt_index is None and next_state.data.attempts_for_current_item:
            attempt_index = len(next_state.data.attempts_for_current_item) - 1
        next_state.set_center_index(ScreenMode.ATTEMPTS, attempt_index or 0)
        next_state.message = str(payload.get("message", next_state.message))
        return next_state, commands

    if action.type == "attempts.detail_mode.set":
        next_state.ui.attempt_detail_mode = str(payload["mode"])
        return next_state, commands

    if action.type == "modal.confirm":
        follow_up = str(next_state.ui.modal_payload.get("confirm_action", "") or "").strip()
        follow_up_payload = next_state.ui.modal_payload.get("confirm_payload", {}) or {}
        _close_modal(next_state)
        if follow_up:
            follow_up_kwargs = {key: value for key, value in dict(follow_up_payload).items() if key != "resume_action"}
            return reduce(next_state, Action(type=follow_up, **follow_up_kwargs))
        return next_state, commands

    if action.type == "modal.cancel":
        follow_up = str(next_state.ui.modal_payload.get("cancel_action", "") or "").strip()
        follow_up_payload = next_state.ui.modal_payload.get("cancel_payload", {}) or {}
        _close_modal(next_state)
        if follow_up:
            follow_up_kwargs = {key: value for key, value in dict(follow_up_payload).items() if key != "resume_action"}
            return reduce(next_state, Action(type=follow_up, **follow_up_kwargs))
        return next_state, commands

    if action.type == "modal.close":
        _close_modal(next_state)
        return next_state, commands

    return next_state, commands


def _open_page(state: AppState, page: str, *, index: int = 0) -> None:
    if state.center_view != page:
        state.push_navigation()
    state.center_view = page
    state.focus_region = "center"
    state.set_center_index(page, index)


def _open_notice(
    state: AppState,
    *,
    title: str,
    body: str,
    confirm_action: str = "",
    confirm_payload: dict[str, object] | None = None,
) -> None:
    state.ui.notice_content = body
    state.ui.modal_payload = {
        "title": title,
        "body": body,
        "confirm_action": confirm_action,
        "confirm_payload": dict(confirm_payload or {}),
    }
    state.modal_state = ModalState.NOTICE
    state.focus_region = "modal"


def _open_confirm(
    state: AppState,
    *,
    title: str,
    body: str,
    confirm_action: str,
    modal_state: str,
    confirm_payload: dict[str, object] | None = None,
    cancel_action: str = "",
    cancel_payload: dict[str, object] | None = None,
) -> None:
    state.ui.notice_content = body
    state.ui.modal_payload = {
        "title": title,
        "body": body,
        "confirm_action": confirm_action,
        "confirm_payload": dict(confirm_payload or {}),
        "cancel_action": cancel_action,
        "cancel_payload": dict(cancel_payload or {}),
    }
    state.modal_state = modal_state
    state.focus_region = "modal"


def _close_modal(state: AppState) -> None:
    state.modal_state = ModalState.NONE
    state.ui.modal_payload = {}
    state.ui.notice_content = ""
    state.focus_region = "center"


def _draft_solver_profile(state: AppState, raw_value: object | None = None) -> str:
    candidate = raw_value if raw_value is not None else state.onboarding.solver_profile_input
    return str(candidate or state.preferences.solver_profile).strip() or "focused"


def _draft_queue_concurrency(state: AppState, raw_value: object | None = None) -> int:
    candidate = raw_value if raw_value is not None else state.onboarding.queue_concurrency_input
    try:
        return max(1, int(str(candidate or state.preferences.queue_concurrency).strip()))
    except (TypeError, ValueError):
        return max(1, int(state.preferences.queue_concurrency or 1))


def _auth_notice_title(error_kind: str) -> str:
    return {
        "browser_launch_failed": "登录浏览器打开失败",
        "login_incomplete": "登录尚未完成",
        "browser_page_unavailable": "登录页面不可用",
        "page_unavailable": "登录页面不可用",
        "session_confirm_failed": "登录确认失败",
        "session_unreadable": "会话无法读取",
        "auth_probe_failed": "登录验证失败",
    }.get(error_kind, "PTA 登录")


def _auth_notice_body(error_kind: str, message: str) -> str:
    prefix = {
        "browser_launch_failed": "无法打开用于 PTA 手动登录的浏览器。",
        "login_incomplete": "浏览器中的 PTA 登录尚未完成。",
        "browser_page_unavailable": "登录浏览器已关闭或页面已失效。",
        "page_unavailable": "浏览器中的登录页面不可用。",
        "session_confirm_failed": "浏览器登录后，PTA 会话确认失败。",
        "session_unreadable": "登录后仍然无法读取 PTA 会话。",
        "auth_probe_failed": "浏览器登录完成后，PTA 登录验证失败。",
    }.get(error_kind, "PTA 登录需要处理。")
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
            browser=BrowserHealth(state="unavailable", label=_browser_label("unavailable"), detail=""),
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
    return {"readable": "ready", "unreadable": "failed"}.get(state, state)


def _snapshot_pta_state(state: str) -> str:
    return {"readable": "ready", "empty": "expired", "unreadable": "failed"}.get(state, state)


def _legacy_api_state(state: str) -> str:
    return {"ready": "readable", "failed": "unreadable"}.get(state, state)


def _legacy_pta_state(state: str) -> str:
    return {"ready": "readable", "expired": "empty", "failed": "unreadable"}.get(state, state)


def _runtime_state(api_state: str, pta_state: str) -> str:
    if api_state == "ready" and pta_state == "ready":
        return "ready"
    if api_state == "checking" or pta_state in {"checking", "logging_in"}:
        return "booting"
    return "blocked"


def _api_label(state: str) -> str:
    return {
        "missing": "未配置 API",
        "checking": "检查 API 中",
        "ready": "API 已就绪",
        "failed": "API 不可用",
    }.get(state, state)


def _pta_label(state: str) -> str:
    return {
        "missing": "未检测到 PTA 会话",
        "checking": "检查 PTA 中",
        "logging_in": "PTA 登录中",
        "ready": "PTA 已就绪",
        "expired": "PTA 会话已过期",
        "failed": "PTA 不可用",
    }.get(state, state)


def _browser_label(state: str) -> str:
    return {
        "hidden": "隐藏浏览器",
        "visible_login": "登录浏览器",
        "detached": "浏览器已断开",
        "unavailable": "浏览器不可用",
    }.get(state, state)


def _runtime_label(state: str) -> str:
    return {
        "booting": "启动中",
        "blocked": "已阻塞",
        "ready": "就绪",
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


def _problem_set_card_ids(cards: object | None) -> list[str]:
    if not isinstance(cards, list):
        return []
    ids: list[str] = []
    for card in cards:
        card_id = str(getattr(card, "problem_set_id", "") or "").strip()
        if card_id:
            ids.append(card_id)
    return ids


def _queue_snapshot_current_index(snapshot: object | None) -> int | None:
    if not isinstance(snapshot, QueueSnapshot) or not snapshot.items:
        return None
    current_item_id = str(getattr(getattr(snapshot, "current", None), "item_id", "") or "")
    if current_item_id:
        for index, item in enumerate(snapshot.items):
            if str(getattr(item, "item_id", "") or "") == current_item_id:
                return index
    for index, item in enumerate(snapshot.items):
        if bool(getattr(item, "is_current", False)):
            return index
    return 0


def _queue_snapshot_item_id(snapshot: object | None, item_index: int) -> str:
    if not isinstance(snapshot, QueueSnapshot):
        return ""
    if not (0 <= item_index < len(snapshot.items)):
        return ""
    return str(getattr(snapshot.items[item_index], "item_id", "") or "")


def _sync_queue_task_index(task, snapshot: object | None) -> int:
    fallback_index = max(0, int(getattr(task, "current_index", 0)))
    resolved_index = _queue_snapshot_current_index(snapshot)
    if resolved_index is None:
        resolved_index = fallback_index
    item_count = len(getattr(task, "items", []) or [])
    if item_count <= 0:
        task.current_index = 0
        return 0
    task.current_index = min(max(resolved_index, 0), item_count - 1)
    return task.current_index


def _attempt_snapshot_selected_index(snapshot: object | None) -> int | None:
    if not isinstance(snapshot, AttemptListSnapshot) or not snapshot.attempts:
        return None
    for index, attempt in enumerate(snapshot.attempts):
        if bool(getattr(attempt, "selected", False)):
            return index
    return len(snapshot.attempts) - 1
