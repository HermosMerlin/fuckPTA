"""Pure reducer for high-level TUI state transitions."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

from app_models import UserPreferences
from domain.enums import ModalState, OnboardingStep, QueueLifecycle, ScreenMode

from .actions import Action
from .commands import (
    BootstrapCheckCommand,
    ConfirmManualLoginCommand,
    OpenManualLoginBrowserCommand,
    PrepareRunCommand,
    RefreshProblemSetsCommand,
    SaveApiConfigCommand,
    SavePreferencesCommand,
    StartQueueRunCommand,
    SubmitCurrentAttemptCommand,
)
from .reducer_helpers import (
    apply_health_snapshot as _apply_health_snapshot,
    apply_queue_view,
    auth_notice_body as _auth_notice_body,
    auth_notice_title as _auth_notice_title,
    auth_success_acknowledged_message,
    clear_attempt_buffers,
    clear_selection,
    close_modal as _close_modal,
    draft_queue_concurrency as _draft_queue_concurrency,
    draft_solver_profile as _draft_solver_profile,
    effective_api_state as _effective_api_state,
    effective_pta_state as _effective_pta_state,
    legacy_health_ready as _legacy_health_ready,
    open_api_config_modal,
    open_notice as _open_notice,
    open_page as _open_page,
    open_pta_login_modal,
    queue_snapshot_current_index as _queue_snapshot_current_index,
    safe_return_view,
    snapshot_api_state as _snapshot_api_state,
    snapshot_pta_state as _snapshot_pta_state,
    sync_health_snapshot as _sync_health_snapshot,
    sync_problem_set_card_selection as _sync_problem_set_card_selection,
    toggle_set_selection,
    restore_navigation_or_home,
    modal_follow_up,
)
from .state import AppState, QUEUE_PAUSED, QUEUE_PAUSE_REQUESTED, QUEUE_RUNNING


_REFRESH_PRESERVED_VIEWS = {ScreenMode.QUEUE}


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
        restore_navigation_or_home(next_state)
        return next_state, commands

    if action.type == "navigation.back.confirmed":
        restore_navigation_or_home(next_state)
        return next_state, commands

    if action.type == "navigation.open_home":
        next_state.center_view = ScreenMode.HOME
        next_state.focus_region = "center"
        next_state.set_center_index(ScreenMode.HOME, int(payload.get("index", next_state.center_index(ScreenMode.HOME))))
        return next_state, commands

    if action.type == "navigation.open_api_config":
        open_api_config_modal(next_state)
        return next_state, commands

    if action.type == "navigation.open_pta_login":
        open_pta_login_modal(next_state)
        return next_state, commands

    if action.type == "navigation.open_preferences":
        return reduce(next_state, Action(type="navigation.open_api_config"))

    if action.type == "navigation.open_queue":
        if next_state.queue.current_task is None and next_state.queue.snapshot is None:
            next_state.message = "当前没有可恢复的队列。"
            return next_state, commands
        current_task_index = next_state.queue.current_task.current_index if next_state.queue.current_task is not None else 0
        snapshot_index = _queue_snapshot_current_index(next_state.queue.snapshot) if next_state.queue.snapshot is not None else None
        _open_page(
            next_state,
            ScreenMode.QUEUE,
            index=int(payload.get("index", snapshot_index if snapshot_index is not None else current_task_index) or 0),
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
                return_view=safe_return_view(payload.get("return_view", next_state.center_view)),
            )
        )
        return next_state, commands

    if action.type == "problem_sets.refresh.completed":
        preserved_view = next_state.center_view if next_state.center_view in _REFRESH_PRESERVED_VIEWS else ""
        preserved_focus = next_state.focus_region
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
        if not preserved_view:
            _close_modal(next_state)
        next_state.onboarding.active = False
        next_state.onboarding.step = OnboardingStep.DONE
        next_state.startup_phase = "ready"
        if preserved_view:
            next_state.center_view = preserved_view
            next_state.focus_region = preserved_focus
        else:
            next_state.center_view = safe_return_view(payload.get("return_view", ScreenMode.HOME))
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

    if action.type == "selection.toggle_set":
        set_id = str(payload["set_id"])
        toggle_set_selection(next_state, set_id)
        return next_state, commands

    if action.type == "selection.clear":
        clear_selection(next_state)
        return next_state, commands

    if action.type == "ui.toggle_right_panel":
        return next_state, commands

    if action.type == "onboarding.open_api_config":
        return reduce(next_state, Action(type="navigation.open_api_config"))

    if action.type == "auth.login_prompt.open":
        return reduce(next_state, Action(type="navigation.open_pta_login"))

    if action.type == "preferences.open":
        return reduce(next_state, Action(type="navigation.open_api_config"))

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
        api_key = str(payload.get("api_key", next_state.onboarding.api_key_input))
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
                api_key=api_key,
                solver_profile=_draft_solver_profile(next_state, payload.get("solver_profile")),
                queue_concurrency=_draft_queue_concurrency(next_state, payload.get("queue_concurrency")),
            )
        )
        next_state.onboarding.api_key_input = ""
        return next_state, commands

    if action.type == "config.save_api_config.completed":
        result = payload["result"]
        next_state.preferences = result.preferences
        next_state.sync_onboarding_preferences()
        next_state.health.api_state = result.api_state or ("readable" if result.configured else "missing")
        next_state.health.model_name = result.api_model or next_state.health.model_name
        next_state.health.api_message = result.message
        _sync_health_snapshot(
            next_state,
            api_state=("ready" if result.api_state == "ready" else ("failed" if result.api_state == "failed" else ("ready" if result.configured else "missing"))),
            api_detail=result.message,
            model_name=result.api_model or next_state.health.model_name,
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
        commands.append(
            SavePreferencesCommand(
                group="config",
                preferences=preferences,
                silent=bool(payload.get("silent", False)),
            )
        )
        return next_state, commands

    if action.type == "preferences.skip_accepted.toggle_requested":
        preferences = replace(
            next_state.preferences,
            skip_accepted=not bool(next_state.preferences.skip_accepted),
        ).normalized()
        next_state.preferences = preferences
        next_state.sync_onboarding_preferences()
        next_state.message = "自动跳过已通过题目：已开启。" if preferences.skip_accepted else "自动跳过已通过题目：已关闭。"
        commands.append(SavePreferencesCommand(group="config", preferences=preferences, silent=True))
        return next_state, commands

    if action.type == "preferences.retry_profile.toggle_requested":
        retry_profile = "retry_3" if next_state.preferences.retry_profile == "off" else "off"
        preferences = replace(next_state.preferences, retry_profile=retry_profile).normalized()
        next_state.preferences = preferences
        next_state.sync_onboarding_preferences()
        next_state.message = "自动尝试未通过题目：已开启。" if preferences.retry_profile == "retry_3" else "自动尝试未通过题目：已关闭。"
        commands.append(SavePreferencesCommand(group="config", preferences=preferences, silent=True))
        return next_state, commands

    if action.type == "preferences.save.completed":
        result = payload["result"]
        next_state.preferences = result.preferences
        next_state.sync_onboarding_preferences()
        if not bool(payload.get("silent", False)):
            next_state.message = result.message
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
                resume_action=str(payload.get("resume_action", next_state.onboarding.pending_auth_action or "")) or None,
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
            resume_action = result.resume_action or next_state.onboarding.pending_auth_action or ""
            return reduce(next_state, Action(type="auth.login.success.acknowledged", payload={"resume_action": resume_action}))
        next_state.onboarding.active = True
        next_state.onboarding.step = OnboardingStep.PTA_LOGIN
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
        next_state.message = auth_success_acknowledged_message(resume_action)
        if resume_action == "refresh_problem_sets":
            commands.append(
                RefreshProblemSetsCommand(
                    group="problem_sets",
                    return_view=ScreenMode.HOME,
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
        next_state.queue.auto_start_when_prepared = False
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
        _open_notice(next_state, title="队列准备失败", body=str(payload["reason"]))
        return next_state, commands

    if action.type == "run.prepared":
        task = payload["task"]
        queue_snapshot = payload.get("queue_snapshot")
        next_state.queue.pause_requested = False
        clear_attempt_buffers(next_state)
        next_state.queue_state = QueueLifecycle.READY
        apply_queue_view(next_state, task=task, queue_snapshot=queue_snapshot, message=str(payload["message"]))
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
        clear_attempt_buffers(next_state, clear_preview=False)
        apply_queue_view(next_state, task=task, queue_snapshot=queue_snapshot, message=str(payload["message"]))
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

    if action.type == "modal.confirm":
        was_api_config_modal = next_state.modal_state == ModalState.API_CONFIG_MODAL
        follow_up, follow_up_payload = modal_follow_up(next_state, kind="confirm")
        _close_modal(next_state)
        if was_api_config_modal:
            next_state.onboarding.api_key_input = ""
        if follow_up:
            return reduce(next_state, Action(type=follow_up, payload=follow_up_payload))
        return next_state, commands

    if action.type == "modal.cancel":
        was_api_config_modal = next_state.modal_state == ModalState.API_CONFIG_MODAL
        follow_up, follow_up_payload = modal_follow_up(next_state, kind="cancel")
        _close_modal(next_state)
        if was_api_config_modal:
            next_state.onboarding.api_key_input = ""
        if follow_up:
            return reduce(next_state, Action(type=follow_up, payload=follow_up_payload))
        return next_state, commands

    if action.type == "modal.close":
        was_api_config_modal = next_state.modal_state == ModalState.API_CONFIG_MODAL
        _close_modal(next_state)
        if was_api_config_modal:
            next_state.onboarding.api_key_input = ""
        return next_state, commands

    return next_state, commands

