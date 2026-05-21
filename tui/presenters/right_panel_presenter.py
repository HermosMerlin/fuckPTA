"""Right panel presenter for the Phase 3 task-flow TUI."""

from __future__ import annotations

from app_models import AttemptRecord
from domain.enums import ScreenMode
from tui.ui_text import is_startup_loading_screen, localize_text, startup_detail_text
from tui.view_models import (
    ListRow,
    RightPanelViewModel,
    read_value,
    select_health_snapshot,
    select_queue_snapshot,
)


PREVIEW_LIMIT = 180


def present_right_panel(state) -> RightPanelViewModel:
    return RightPanelViewModel(
        detail_title=_detail_title(state),
        detail_body=_non_empty_block(_detail_body(state), _default_detail(state)),
        supplement_title=_supplement_title(state),
        supplement_rows=present_right_rows(state),
        status_title=_status_title(state),
        status_body=_non_empty_block(_status_body(state), _default_status(state)),
    )


def present_right_rows(state) -> list[ListRow]:
    if state.center_view == ScreenMode.QUEUE:
        if _queue_submit_available(state):
            return [ListRow("Space/S 提交当前版本", row_id="queue-action-submit", disabled=True)]
        if _queue_lifecycle(state) == "ready":
            return [ListRow("Space 开始队列", row_id="queue-action-start", disabled=True)]
        return [ListRow("Space 继续队列，X 暂停", row_id="queue-action-run", disabled=True)]
    return []


def _supplement_title(state) -> str:
    if state.center_view == ScreenMode.QUEUE:
        return "快捷操作"
    return "设置入口"


def present_detail_body(state) -> str:
    return present_right_panel(state).detail_body


def _detail_title(state) -> str:
    if state.center_view == ScreenMode.QUEUE:
        return "当前执行"
    if state.center_view == ScreenMode.PREFERENCES:
        return "设置说明"
    return "当前摘要"


def _status_title(state) -> str:
    if state.center_view == ScreenMode.HOME:
        return "API / PTA 状态"
    if state.center_view == ScreenMode.QUEUE:
        return "运行统计"
    return "页面状态"


def _detail_body(state) -> str:
    if is_startup_loading_screen(state):
        return startup_detail_text(state)

    if state.center_view == ScreenMode.HOME:
        return _body(
            "步骤 1：确认右侧 API 状态。",
            "步骤 2：确认 PTA 已登录。",
            "步骤 3：在左侧选中完整题单，按 Space 开始执行。",
        )

    if state.center_view == ScreenMode.PREFERENCES:
        return _body(
            "这里只保留两个入口：",
            "1. API 配置",
            "2. PTA 登录",
        )

    if state.center_view == ScreenMode.API_CONFIG:
        return _body(
            "配置 API Key、求解档位与并发数。",
            "保存后返回设置页。",
        )

    if state.center_view == ScreenMode.PTA_LOGIN:
        return _body(
            "打开浏览器完成 PTA 登录。",
            "登录成功后回到这里确认。",
        )

    if state.center_view == ScreenMode.QUEUE:
        return _queue_detail_body(state)

    if state.center_view == ScreenMode.ATTEMPTS:
        return _body("尝试记录不再作为主层级页面。", "返回执行工作台查看当前任务摘要。")

    return _body(f"当前页面：{_page_label(state.center_view)}")


def _queue_detail_body(state) -> str:
    current_item = _current_task_item(state)
    if current_item is not None:
        label = str(getattr(current_item.problem, "label", "") or "").strip()
        title = str(getattr(current_item.problem, "title", "") or "").strip()
        stage = localize_text(getattr(current_item, "current_stage_label", "") or getattr(current_item, "current_stage", ""))
        next_action = localize_text(getattr(current_item, "next_action_label", ""))
        attempts = getattr(current_item, "attempt_count", 0)
    else:
        snapshot = select_queue_snapshot(state)
        current = read_value(snapshot, "current", default=None) if snapshot is not None else None
        label = str(read_value(current, "problem_label", default="") or "").strip()
        title = str(read_value(current, "problem_title", default="") or "").strip()
        stage = localize_text(read_value(current, "stage_label", default=""))
        next_action = localize_text(read_value(current, "next_action_label", default=""))
        attempts = read_value(current, "attempt_count", default=0)
    preview = _attempt_preview(state)

    lines = []
    if label or title:
        lines.append(f"当前题目：{(label + ' ' + title).strip()}")
    if stage:
        lines.append(f"阶段：{stage}")
    if next_action:
        lines.append(f"下一步：{next_action}")
    lines.append(f"尝试次数：{attempts or 0}")
    if preview:
        lines.extend(["", "AI 生成片段：", preview])
    return _body(*lines)


def _queue_submit_available(state) -> bool:
    item = _current_task_item(state)
    if item is not None:
        return bool(getattr(item, "last_attempt_id", "") and getattr(item, "status", "") == "review_ready")

    snapshot = select_queue_snapshot(state)
    current = read_value(snapshot, "current", default=None) if snapshot is not None else None
    status = str(read_value(current, "status", default="") or "")
    next_action = str(read_value(current, "next_action_label", default="") or "")
    return status == "review_ready" or next_action == "submit_current"


def _current_task_item(state):
    task = state.queue.current_task
    return task.current_item() if task is not None else None


def _status_body(state) -> str:
    snapshot = select_health_snapshot(state)
    if state.center_view == ScreenMode.HOME:
        return _home_status_body(state, snapshot)
    if state.center_view == ScreenMode.QUEUE:
        return _queue_status_body(state, snapshot)

    lines = []
    if snapshot is not None:
        api = read_value(snapshot, "api", default=None)
        pta = read_value(snapshot, "pta", default=None)
        runtime = read_value(snapshot, "runtime", default=None)
        lines.append(f"API：{localize_text(read_value(api, 'label', default=read_value(api, 'state', default='-')))}")
        lines.append(f"PTA：{localize_text(read_value(pta, 'label', default=read_value(pta, 'state', default='-')))}")
        lines.append(f"运行：{localize_text(read_value(runtime, 'label', default=read_value(runtime, 'state', default='-')))}")
    else:
        lines.append(f"API：{localize_text(state.health.api_label())}")
        lines.append(f"PTA：{localize_text(state.health.pta_label())}")
    message = localize_text(state.message)
    if message:
        lines.append(f"提示：{message}")
    return _body(*lines)


def _home_status_body(state, snapshot: object | None) -> str:
    if snapshot is not None:
        api = read_value(snapshot, "api", default=None)
        pta = read_value(snapshot, "pta", default=None)
        lines = [
            f"API：{localize_text(read_value(api, 'label', default=read_value(api, 'state', default='-')))}",
            f"PTA：{localize_text(read_value(pta, 'label', default=read_value(pta, 'state', default='-')))}",
            f"已选题单：{len(state.selected_sets)}",
        ]
    else:
        lines = [
            f"API：{localize_text(state.health.api_label())}",
            f"PTA：{localize_text(state.health.pta_label())}",
            f"已选题单：{len(state.selected_sets)}",
        ]
    if state.message:
        lines.append(f"提示：{localize_text(state.message)}")
    lines.append("按 P 打开设置。")
    return _body(*lines)


def _queue_status_body(state, snapshot: object | None) -> str:
    queue_snapshot = select_queue_snapshot(state)
    current_task = state.queue.current_task
    summary = None if _use_live_queue_summary(state) else read_value(queue_snapshot, "summary", default=None) if queue_snapshot is not None else None
    lifecycle = localize_text(_queue_lifecycle(state))

    lines = [f"队列：{lifecycle}"]
    if summary is not None:
        lines.append(
            "进度："
            f"{read_value(summary, 'accepted', default=0)}/{read_value(summary, 'total', default=0)} 通过"
            f" | {read_value(summary, 'failed', default=0)} 未过"
            f" | {read_value(summary, 'pending', default=0)} 等待"
        )
    elif current_task is not None:
        counts = current_task.counts()
        lines.append(
            "进度："
            f"{counts['accepted']}/{len(current_task.items)} 通过"
            f" | {counts['failed']} 未过"
            f" | {counts['pending']} 等待"
        )
    if state.message:
        lines.append(f"提示：{localize_text(state.message)}")
    return _body(*lines)


def _use_live_queue_summary(state) -> bool:
    return bool(getattr(getattr(state, "queue", None), "worker_active", False) and getattr(state.queue, "current_task", None) is not None)


def _queue_lifecycle(state) -> str:
    live = str(getattr(getattr(state, "queue", None), "lifecycle", "") or "").strip()
    if live and live != "idle":
        return live
    snapshot = select_queue_snapshot(state)
    if snapshot is not None:
        lifecycle = str(read_value(snapshot, "lifecycle", default="") or "").strip()
        if lifecycle:
            return lifecycle
    return live


def _attempt_preview(state) -> str:
    data = getattr(state, "data", None)
    current_item = _current_task_item(state)
    if _preview_matches_item(data, current_item):
        preview = str(getattr(data, "current_attempt_preview", "") or "").strip()
    else:
        task = state.queue.current_task
        current_item = task.current_item() if current_item is None and task is not None else current_item
        preview = _latest_attempt_code_for_item(state, current_item)
    preview = " ".join(preview.split())
    if len(preview) > PREVIEW_LIMIT:
        preview = preview[: PREVIEW_LIMIT - 1].rstrip() + "…"
    return preview


def _preview_matches_item(data, item) -> bool:
    if data is None or item is None:
        return False
    cached_item_id = str(getattr(data, "current_attempt_preview_item_id", "") or "")
    if cached_item_id != str(getattr(item, "item_id", "") or ""):
        return False
    target_attempt_id = str(getattr(item, "last_attempt_id", "") or "")
    if target_attempt_id:
        return str(getattr(data, "current_attempt_preview_attempt_id", "") or "") == target_attempt_id
    return True


def _latest_attempt_code_for_item(state, item) -> str:
    if item is None:
        return ""
    item_id = str(getattr(item, "item_id", "") or "")
    attempts = [
        attempt
        for attempt in list(getattr(getattr(state, "data", None), "attempts_for_current_item", []) or [])
        if str(getattr(attempt, "item_id", "") or "") == item_id
    ]
    target_attempt_id = str(getattr(item, "last_attempt_id", "") or "")
    if target_attempt_id:
        for attempt in reversed(attempts):
            if str(getattr(attempt, "attempt_id", "") or "") == target_attempt_id:
                return _attempt_preview_text(attempt)
    if attempts:
        return _attempt_preview_text(attempts[-1])
    return ""


def _attempt_preview_text(attempt: AttemptRecord) -> str:
    code = str(getattr(attempt, "code", "") or "").strip()
    if code:
        return code
    feedback = str(getattr(attempt, "judge_feedback", "") or "").strip()
    if feedback:
        return feedback
    return str(read_value(getattr(attempt, "submission_result", None), "summary", default="") or "")


def _page_label(view: str) -> str:
    return {
        ScreenMode.HOME: "首页",
        ScreenMode.API_CONFIG: "API 设置",
        ScreenMode.PTA_LOGIN: "PTA 登录",
        ScreenMode.PREFERENCES: "设置",
        ScreenMode.SETS: "题单列表",
        ScreenMode.PROBLEMS: "题目列表",
        ScreenMode.QUEUE: "执行工作台",
        ScreenMode.ATTEMPTS: "尝试记录",
    }.get(view, view)


def _default_detail(state) -> str:
    return _body(f"当前页面：{_page_label(state.center_view)}")


def _default_status(state) -> str:
    return _body(localize_text(state.message) or "暂无状态消息。")


def _non_empty_block(text: str, fallback: str) -> str:
    value = str(text or "").strip()
    return value if value else fallback


def _body(*lines: object) -> str:
    rendered: list[str] = []
    for line in lines:
        text = str(line or "").strip()
        if text:
            rendered.append(text)
    return "\n".join(rendered)
