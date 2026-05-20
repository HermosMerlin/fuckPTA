"""Shared helper functions for reducer state transitions."""

from __future__ import annotations

from typing import Any

from domain.enums import ModalState, ScreenMode
from domain.presentation import (
    ApiHealth,
    AttemptListSnapshot,
    BrowserHealth,
    HealthSnapshot,
    PtaHealth,
    QueueSnapshot,
    RuntimeHealth,
)

from .state import AppState, HealthState


def open_page(state: AppState, page: str, *, index: int = 0) -> None:
    if state.center_view != page:
        state.push_navigation()
    state.center_view = page
    state.focus_region = "center"
    state.set_center_index(page, index)


def restore_navigation_or_home(state: AppState) -> None:
    entry = state.pop_navigation()
    if entry is not None:
        state.restore_navigation(entry)
    else:
        state.center_view = ScreenMode.HOME
        state.current_problem_set_id = ""
    state.focus_region = "center"


def open_notice(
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


def open_confirm(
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


def close_modal(state: AppState) -> None:
    state.modal_state = ModalState.NONE
    state.ui.modal_payload = {}
    state.ui.notice_content = ""
    state.focus_region = "center"


def modal_follow_up(state: AppState, *, kind: str) -> tuple[str, dict[str, Any]]:
    follow_up = str(state.ui.modal_payload.get(f"{kind}_action", "") or "").strip()
    raw_payload = state.ui.modal_payload.get(f"{kind}_payload", {}) or {}
    follow_up_payload = {key: value for key, value in dict(raw_payload).items() if key != "resume_action"}
    return follow_up, follow_up_payload


def open_api_config_exit_confirm(state: AppState) -> None:
    open_confirm(
        state,
        title="离开 API 配置？",
        body="当前有未保存的 API 配置草稿。\n\nEnter 返回首页，Esc 继续编辑。",
        confirm_action="navigation.back.confirmed",
        modal_state=ModalState.API_CONFIG_MODAL,
    )


def open_pta_login_exit_confirm(state: AppState) -> None:
    open_confirm(
        state,
        title="离开 PTA 登录？",
        body="当前登录浏览器可能仍在运行。\n\nEnter 返回首页，Esc 继续停留在登录页。",
        confirm_action="navigation.back.confirmed",
        modal_state=ModalState.PTA_LOGIN_CONFIRM_MODAL,
    )


def clear_attempt_buffers(state: AppState, *, clear_preview: bool = True) -> None:
    state.data.attempts_for_current_item = []
    state.data.attempt_list_snapshot = None
    if clear_preview:
        state.data.current_attempt_preview = ""
        state.data.current_attempt_preview_item_id = ""
        state.data.current_attempt_preview_attempt_id = ""


def apply_attempts_loaded(
    state: AppState,
    *,
    attempts: list[object],
    attempt_list_snapshot: object | None,
    message: str | None = None,
) -> None:
    state.data.attempts_for_current_item = list(attempts)
    state.data.attempt_list_snapshot = attempt_list_snapshot
    if state.center_view == ScreenMode.ATTEMPTS:
        state.center_view = ScreenMode.QUEUE
        state.focus_region = "center"
    if message is not None:
        state.message = message


def prepare_attempt_refresh(state: AppState, *, item_index: int) -> tuple[str, str] | None:
    task = state.queue.current_task
    queue_snapshot = state.queue.snapshot
    if task is None and queue_snapshot is None:
        state.message = "当前没有可查看的队列。"
        return None

    item_id = queue_snapshot_item_id(queue_snapshot, item_index) if queue_snapshot is not None else ""
    task_id = str(getattr(queue_snapshot, "task_id", "") or "") if queue_snapshot is not None else ""
    if not item_id:
        if task is None or not (0 <= item_index < len(task.items)):
            state.message = "当前没有选中的队列项。"
            return None
        item_id = task.items[item_index].item_id
        task_id = task.task_id

    if task is not None and 0 <= item_index < len(task.items):
        task.current_index = item_index
        task_id = task.task_id

    if state.center_view == ScreenMode.ATTEMPTS:
        state.center_view = ScreenMode.QUEUE
        state.focus_region = "center"
    elif state.center_view != ScreenMode.QUEUE:
        open_page(state, ScreenMode.QUEUE, index=state.center_index(ScreenMode.QUEUE))
    else:
        state.focus_region = "center"

    clear_attempt_buffers(state)
    return task_id, item_id


def apply_queue_view(
    state: AppState,
    *,
    task: object,
    queue_snapshot: object | None,
    message: str,
) -> None:
    state.queue.current_task = task
    state.queue.snapshot = queue_snapshot
    state.queue.last_event_message = message
    state.center_view = ScreenMode.QUEUE
    state.set_center_index(ScreenMode.QUEUE, sync_queue_task_index(task, queue_snapshot))
    state.focus_region = "center"
    state.message = message


def toggle_set_selection(state: AppState, set_id: str) -> None:
    if set_id in state.selected_sets:
        state.selected_sets.discard(set_id)
        state.selected_problems_by_set.pop(set_id, None)
    else:
        state.selected_sets.add(set_id)
        state.selected_problems_by_set.pop(set_id, None)
    sync_problem_set_card_selection(state)
    sync_problem_card_selection(state, set_id)


def toggle_problem_selection(state: AppState, set_id: str, problem_id: str) -> None:
    selected = set(state.selected_problems_by_set.get(set_id, set()))
    if problem_id in selected:
        selected.discard(problem_id)
    else:
        selected.add(problem_id)
    if selected:
        state.selected_problems_by_set[set_id] = selected
    else:
        state.selected_problems_by_set.pop(set_id, None)
    sync_problem_set_card_selection(state)
    sync_problem_card_selection(state, set_id)


def clear_selection(state: AppState) -> None:
    state.selected_sets.clear()
    state.selected_problems_by_set.clear()
    sync_problem_set_card_selection(state)
    for set_id in list(state.data.problem_cards_by_set):
        sync_problem_card_selection(state, set_id)


def draft_solver_profile(state: AppState, raw_value: object | None = None) -> str:
    candidate = raw_value if raw_value is not None else state.onboarding.solver_profile_input
    return str(candidate or state.preferences.solver_profile).strip() or "focused"


def draft_queue_concurrency(state: AppState, raw_value: object | None = None) -> int:
    candidate = raw_value if raw_value is not None else state.onboarding.queue_concurrency_input
    try:
        return max(1, int(str(candidate or state.preferences.queue_concurrency).strip()))
    except (TypeError, ValueError):
        return max(1, int(state.preferences.queue_concurrency or 1))


def auth_notice_title(error_kind: str) -> str:
    return {
        "browser_launch_failed": "登录浏览器打开失败",
        "login_incomplete": "登录尚未完成",
        "browser_page_unavailable": "登录页面不可用",
        "page_unavailable": "登录页面不可用",
        "session_confirm_failed": "登录确认失败",
        "session_unreadable": "会话无法读取",
        "auth_probe_failed": "登录验证失败",
    }.get(error_kind, "PTA 登录")


def auth_notice_body(error_kind: str, message: str) -> str:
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


def auth_success_notice_body(resume_action: str | None) -> str:
    if resume_action == "refresh_problem_sets":
        return "登录状态已确认。\n\n按 Enter 返回首页并刷新题集。"
    return "登录状态已确认。\n\n按 Enter 返回首页。"


def auth_success_acknowledged_message(resume_action: str | None) -> str:
    if resume_action == "refresh_problem_sets":
        return "PTA 登录已确认，正在刷新题集。"
    return "PTA 登录已确认。"


def apply_health_snapshot(state: AppState, snapshot: object) -> None:
    api = getattr(snapshot, "api", None)
    pta = getattr(snapshot, "pta", None)
    state.ui.health_snapshot = snapshot
    state.health = HealthState(
        pta_session_state=legacy_pta_state(getattr(pta, "state", "")),
        pta_message=getattr(pta, "detail", ""),
        api_state=legacy_api_state(getattr(api, "state", "")),
        api_message=getattr(api, "detail", ""),
        model_name=getattr(api, "model", ""),
    )


def sync_health_snapshot(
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
                state=snapshot_api_state(state.health.api_state),
                label=api_label(snapshot_api_state(state.health.api_state)),
                detail=state.health.api_message,
                model=state.health.model_name,
            ),
            pta=PtaHealth(
                state=snapshot_pta_state(state.health.pta_session_state),
                label=pta_label(snapshot_pta_state(state.health.pta_session_state)),
                detail=state.health.pta_message,
            ),
            browser=BrowserHealth(state="unavailable", label=browser_label("unavailable"), detail=""),
            runtime=RuntimeHealth(
                state=runtime_state_for(snapshot_api_state(state.health.api_state), snapshot_pta_state(state.health.pta_session_state)),
                label=runtime_label(runtime_state_for(snapshot_api_state(state.health.api_state), snapshot_pta_state(state.health.pta_session_state))),
                detail=state.message,
            ),
        )
        state.ui.health_snapshot = snapshot

    if api_state is not None:
        snapshot.api.state = api_state
        snapshot.api.label = api_label(api_state)
    if api_detail is not None:
        snapshot.api.detail = api_detail
    if model_name is not None:
        snapshot.api.model = model_name

    if pta_state is not None:
        snapshot.pta.state = pta_state
        snapshot.pta.label = pta_label(pta_state)
    if pta_detail is not None:
        snapshot.pta.detail = pta_detail

    if browser_state is not None:
        snapshot.browser.state = browser_state
        snapshot.browser.label = browser_label(browser_state)
    if browser_detail is not None:
        snapshot.browser.detail = browser_detail

    resolved_runtime_state = runtime_state or runtime_state_for(snapshot.api.state, snapshot.pta.state)
    snapshot.runtime.state = resolved_runtime_state
    snapshot.runtime.label = runtime_label(resolved_runtime_state)
    if runtime_detail is not None:
        snapshot.runtime.detail = runtime_detail

    state.health.api_state = legacy_api_state(snapshot.api.state)
    state.health.api_message = snapshot.api.detail
    state.health.model_name = snapshot.api.model
    state.health.pta_session_state = legacy_pta_state(snapshot.pta.state)
    state.health.pta_message = snapshot.pta.detail


def effective_api_state(state: AppState) -> str:
    snapshot = state.ui.health_snapshot
    if isinstance(snapshot, HealthSnapshot):
        return snapshot.api.state
    return snapshot_api_state(state.health.api_state)


def effective_pta_state(state: AppState) -> str:
    snapshot = state.ui.health_snapshot
    if isinstance(snapshot, HealthSnapshot):
        return snapshot.pta.state
    return snapshot_pta_state(state.health.pta_session_state)


def legacy_health_ready(state: str) -> bool:
    return state == "readable"


def snapshot_api_state(state: str) -> str:
    return {"readable": "ready", "unreadable": "failed"}.get(state, state)


def snapshot_pta_state(state: str) -> str:
    return {"readable": "ready", "empty": "expired", "unreadable": "failed"}.get(state, state)


def legacy_api_state(state: str) -> str:
    return {"ready": "readable", "failed": "unreadable"}.get(state, state)


def legacy_pta_state(state: str) -> str:
    return {"ready": "readable", "expired": "empty", "failed": "unreadable"}.get(state, state)


def runtime_state_for(api_state: str, pta_state: str) -> str:
    if api_state == "ready" and pta_state == "ready":
        return "ready"
    if api_state == "checking" or pta_state in {"checking", "logging_in"}:
        return "booting"
    return "blocked"


def api_label(state: str) -> str:
    return {
        "missing": "未配置 API",
        "checking": "检查 API 中",
        "ready": "API 已就绪",
        "failed": "API 不可用",
    }.get(state, state)


def pta_label(state: str) -> str:
    return {
        "missing": "未检测到 PTA 会话",
        "checking": "检查 PTA 中",
        "logging_in": "PTA 登录中",
        "ready": "PTA 已就绪",
        "expired": "PTA 会话已过期",
        "failed": "PTA 不可用",
    }.get(state, state)


def browser_label(state: str) -> str:
    return {
        "hidden": "隐藏浏览器",
        "visible_login": "登录浏览器",
        "detached": "浏览器已断开",
        "unavailable": "浏览器不可用",
    }.get(state, state)


def runtime_label(state: str) -> str:
    return {
        "booting": "启动中",
        "blocked": "已阻塞",
        "ready": "就绪",
    }.get(state, state)


def sync_problem_set_card_selection(state: AppState) -> None:
    cards = state.data.problem_set_cards
    if not isinstance(cards, list):
        return
    selected_set_ids = set(state.selected_sets)
    selected_set_ids.update(set_id for set_id, problems in state.selected_problems_by_set.items() if problems)
    for card in cards:
        if hasattr(card, "selected"):
            card.selected = getattr(card, "problem_set_id", "") in selected_set_ids


def sync_problem_card_selection(state: AppState, set_id: str) -> None:
    cards = state.data.problem_cards_by_set.get(set_id)
    if not isinstance(cards, list):
        return
    selected_problem_ids = set(state.selected_problems_by_set.get(set_id, set()))
    if set_id in state.selected_sets:
        selected_problem_ids = {getattr(card, "problem_id", "") for card in cards}
    for card in cards:
        if hasattr(card, "selected"):
            card.selected = getattr(card, "problem_id", "") in selected_problem_ids


def problem_set_card_ids(cards: object | None) -> list[str]:
    if not isinstance(cards, list):
        return []
    ids: list[str] = []
    for card in cards:
        card_id = str(getattr(card, "problem_set_id", "") or "").strip()
        if card_id:
            ids.append(card_id)
    return ids


def queue_snapshot_current_index(snapshot: object | None) -> int | None:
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


def queue_snapshot_item_id(snapshot: object | None, item_index: int) -> str:
    if not isinstance(snapshot, QueueSnapshot):
        return ""
    if not (0 <= item_index < len(snapshot.items)):
        return ""
    return str(getattr(snapshot.items[item_index], "item_id", "") or "")


def sync_queue_task_index(task, snapshot: object | None) -> int:
    fallback_index = max(0, int(getattr(task, "current_index", 0)))
    resolved_index = queue_snapshot_current_index(snapshot)
    if resolved_index is None:
        resolved_index = fallback_index
    item_count = len(getattr(task, "items", []) or [])
    if item_count <= 0:
        task.current_index = 0
        return 0
    task.current_index = min(max(resolved_index, 0), item_count - 1)
    return task.current_index


def attempt_snapshot_selected_index(snapshot: object | None) -> int | None:
    if not isinstance(snapshot, AttemptListSnapshot) or not snapshot.attempts:
        return None
    for index, attempt in enumerate(snapshot.attempts):
        if bool(getattr(attempt, "selected", False)):
            return index
    return len(snapshot.attempts) - 1
