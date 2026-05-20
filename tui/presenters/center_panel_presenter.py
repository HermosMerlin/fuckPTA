"""Center panel presenter for the Phase 3 task-flow TUI."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass

from app_models import TaskItem
from domain.enums import ScreenMode
from tui.ui_text import is_startup_loading_screen, localize_text, startup_progress_lines
from tui.view_models import (
    CenterPanelViewModel,
    ListRow,
    read_value,
    select_problem_cards,
    select_problem_set_cards,
    select_queue_current_index,
    select_queue_snapshot,
)


@dataclass(slots=True)
class QueueSetGroup:
    set_id: str
    title: str
    total: int = 0
    accepted: int = 0
    failed: int = 0
    pending: int = 0
    current: bool = False


def present_center_panel(state) -> CenterPanelViewModel:
    if is_startup_loading_screen(state):
        return CenterPanelViewModel(
            title="正在启动",
            rows=[ListRow(line, row_id=f"startup-{index}", disabled=True) for index, line in enumerate(startup_progress_lines(state))],
            step_title="FuckPTA",
            step_subtitle="正在检查环境并准备任务流首页。",
            footer_summary="启动完成后进入题单首页。",
            is_loading_screen=True,
        )

    if state.center_view == ScreenMode.HOME:
        return _present_home(state)
    if state.center_view == ScreenMode.API_CONFIG:
        return _present_api_config(state)
    if state.center_view == ScreenMode.PTA_LOGIN:
        return _present_pta_login(state)
    if state.center_view == ScreenMode.PREFERENCES:
        return _present_preferences(state)
    if state.center_view == ScreenMode.SETS:
        return _present_sets_compat(state)
    if state.center_view == ScreenMode.PROBLEMS:
        return _present_problems_compat(state)
    if state.center_view == ScreenMode.QUEUE:
        return _present_queue(state)
    if state.center_view == ScreenMode.ATTEMPTS:
        return _present_attempts_compat(state)

    return CenterPanelViewModel(title="首页", rows=[ListRow("暂无内容", row_id="empty", disabled=True)])


def present_center_rows(state) -> list[ListRow]:
    return present_center_panel(state).rows


def _present_home(state) -> CenterPanelViewModel:
    rows = _problem_set_rows(state)
    api_ready = _api_ready(state)
    pta_ready = _pta_ready(state)
    queue_ready = _queue_source(state) is not None
    selected = len(state.selected_sets)

    if not rows:
        rows = [
            ListRow(
                _home_empty_message(api_ready, pta_ready),
                row_id="home-empty",
                disabled=True,
            )
        ]

    subtitle = _home_subtitle(api_ready, pta_ready, queue_ready, selected)
    footer = "↑↓ 选择题单，Enter 选中/取消，Space 开始执行，R 刷新，P 设置。"
    if not api_ready or not pta_ready:
        footer = "先完成右侧状态中的 API / PTA 准备，再在左侧选择题单。"

    return CenterPanelViewModel(
        title="题单首页",
        rows=rows,
        step_title="HOME",
        step_subtitle=subtitle,
        footer_summary=footer,
        preferred_index=0,
    )


def _present_api_config(state) -> CenterPanelViewModel:
    rows = [
        ListRow(_field_row_text("API Key", _api_key_label(state)), row_id="api-edit-key"),
        ListRow(_field_row_text("求解档位", state.onboarding.solver_profile_input or state.preferences.solver_profile), row_id="api-edit-solver"),
        ListRow(_field_row_text("并发数", str(state.onboarding.queue_concurrency_input or state.preferences.queue_concurrency)), row_id="api-edit-queue"),
        ListRow("保存 API 设置", row_id="api-save"),
        ListRow("返回", row_id="api-back"),
    ]
    return CenterPanelViewModel(
        title="API 设置",
        rows=rows,
        step_title="SETTINGS",
        step_subtitle=_api_config_subtitle(state),
        footer_summary="↑↓ 选择字段，Enter 编辑或保存，Esc 返回首页。",
    )


def _present_pta_login(state) -> CenterPanelViewModel:
    ready = _pta_ready(state)
    rows = [
        ListRow("重新登录 PTA" if ready else "打开浏览器登录 PTA", row_id="login-open-browser"),
        ListRow("确认已完成登录", row_id="login-confirm"),
        ListRow("返回", row_id="login-back"),
    ]
    return CenterPanelViewModel(
        title="PTA 登录",
        rows=rows,
        step_title="SETTINGS",
        step_subtitle=_pta_login_subtitle(state, ready),
        footer_summary="↑↓ 选择动作，Enter 执行，Esc 返回首页。",
        preferred_index=0,
    )


def _present_preferences(state) -> CenterPanelViewModel:
    rows = [
        ListRow("配置 API 与求解参数", row_id="settings-open-api"),
        ListRow("打开 PTA 登录入口", row_id="settings-open-login"),
        ListRow("返回首页", row_id="settings-back"),
    ]
    return CenterPanelViewModel(
        title="设置",
        rows=rows,
        step_title="SETTINGS",
        step_subtitle="这里只保留 API 配置与 PTA 登录入口。",
        footer_summary="↑↓ 选择入口，Enter 打开，Esc 返回首页。",
    )


def _present_sets_compat(state) -> CenterPanelViewModel:
    rows = _problem_set_rows(state)
    if not rows:
        rows = [ListRow("暂无题单，请先刷新。", row_id="sets-empty", disabled=True)]
    return CenterPanelViewModel(
        title="题单列表",
        rows=rows,
        step_title="HOME",
        step_subtitle="兼容页：当前版本的主题单选择已回到首页。",
        footer_summary="Esc 返回首页。",
    )


def _present_problems_compat(state) -> CenterPanelViewModel:
    rows = _problem_rows(state)
    if not rows:
        rows = [ListRow("当前题单暂无题目。", row_id="problems-empty", disabled=True)]
    return CenterPanelViewModel(
        title="题目列表",
        rows=rows,
        step_title="HOME",
        step_subtitle="兼容页：主流程不再以题目层级作为首页入口。",
        footer_summary="Esc 返回首页。",
    )


def _present_queue(state) -> CenterPanelViewModel:
    rows = _queue_item_rows(state)
    if not rows:
        rows = [ListRow("当前没有执行任务。", row_id="queue-empty", disabled=True)]

    return CenterPanelViewModel(
        title="执行工作台",
        rows=rows,
        step_title="EXECUTION",
        step_subtitle=_queue_step_subtitle(state),
        footer_summary=_queue_footer_summary(state),
        preferred_index=select_queue_current_index(state) or 0,
    )


def _present_attempts_compat(state) -> CenterPanelViewModel:
    return CenterPanelViewModel(
        title="尝试记录",
        rows=[ListRow("尝试记录不再作为主层级页面入口。", row_id="attempts-compat", disabled=True)],
        step_title="EXECUTION",
        step_subtitle="旧 attempts 页面已降为兼容路径。",
        footer_summary="Esc 返回执行工作台。",
    )


def _home_subtitle(api_ready: bool, pta_ready: bool, queue_ready: bool, selected: int) -> str:
    if not api_ready and not pta_ready:
        return "先完成 API 配置与 PTA 登录，再在左侧选择完整题单。"
    if not api_ready:
        return "API 未就绪。先到右侧设置完成求解配置。"
    if not pta_ready:
        return "PTA 未登录。先到右侧设置打开登录入口。"
    if queue_ready and selected == 0:
        return "已有执行任务；也可以重新勾选完整题单后直接开始新任务。"
    if selected > 0:
        return f"已选择 {selected} 个完整题单。按 Space 直接开始执行。"
    return "在左侧选择完整题单；Enter 只切换选中，Space 负责开始执行。"


def _home_empty_message(api_ready: bool, pta_ready: bool) -> str:
    if not api_ready:
        return "API 未就绪，请先到右侧设置完成配置。"
    if not pta_ready:
        return "PTA 未就绪，请先到右侧设置完成登录。"
    return "题单尚未加载，按 R 刷新。"


def _api_key_label(state) -> str:
    api_state = _health_branch_state(state, "api")
    return "已保存" if api_state == "ready" else "未设置"


def _api_config_subtitle(state) -> str:
    api_state = localize_text(_health_branch_state(state, "api"))
    api_detail = localize_text(_health_branch_detail(state, "api"))
    if api_detail:
        return f"API 状态：{api_state} | {api_detail}"
    return f"API 状态：{api_state}"


def _pta_login_subtitle(state, ready: bool) -> str:
    pta_state = localize_text(_health_branch_state(state, "pta"))
    pta_detail = localize_text(_health_branch_detail(state, "pta"))
    if ready:
        return f"当前会话可用 | {pta_detail or pta_state}"
    if pta_detail:
        return f"PTA 状态：{pta_state} | {pta_detail}"
    return f"PTA 状态：{pta_state}"


def _field_row_text(label: str, value: object) -> str:
    text = str(value or "").strip() or "未设置"
    return f"{label}：{text}"


def _problem_set_source(state) -> tuple[str, object | None]:
    cards = select_problem_set_cards(state)
    if cards is not None:
        return "cards", cards
    legacy_sets = getattr(getattr(state, "data", None), "problem_sets", None)
    if isinstance(legacy_sets, list):
        return "legacy", legacy_sets
    return "none", None


def _problem_source(state) -> tuple[str, object | None]:
    cards = select_problem_cards(state, state.current_problem_set_id)
    if cards is not None:
        return "cards", cards
    cache = getattr(getattr(state, "data", None), "problem_cache", None)
    if isinstance(cache, dict):
        return "legacy", cache.get(state.current_problem_set_id, [])
    return "none", None


def _queue_source(state) -> object | None:
    snapshot = select_queue_snapshot(state)
    if snapshot is not None:
        return snapshot
    return state.queue.current_task


def _problem_set_rows(state) -> list[ListRow]:
    source_kind, source = _problem_set_source(state)
    if source_kind == "cards" and isinstance(source, list):
        rows: list[ListRow] = []
        for item in source:
            row = _present_problem_set_card_row(item)
            if row is not None:
                rows.append(row)
        return rows
    if source_kind == "legacy" and isinstance(source, list):
        rows: list[ListRow] = []
        for item in source:
            selected = item.problem_set_id in state.selected_sets
            prefix = "[x]" if selected else "[ ]"
            rows.append(ListRow(f"{prefix} {item.name}".strip(), payload=item, row_id=item.problem_set_id))
        return rows
    return []


def _problem_rows(state) -> list[ListRow]:
    source_kind, source = _problem_source(state)
    if source_kind == "cards" and isinstance(source, list):
        return [
            ListRow(
                _problem_prompt_card(item),
                payload=item,
                row_id=str(read_value(item, "problem_id", default="")),
            )
            for item in source
        ]
    if source_kind == "legacy" and isinstance(source, list):
        rows: list[ListRow] = []
        selected_ids = state.selected_problems_by_set.get(state.current_problem_set_id, set())
        for item in source:
            selected = item.problem_id in selected_ids or state.current_problem_set_id in state.selected_sets
            rows.append(ListRow(_problem_prompt_legacy(item, selected=selected), payload=item, row_id=item.problem_id))
        return rows
    return []


def _queue_group_rows(state) -> list[ListRow]:
    groups = _queue_groups(state)
    rows: list[ListRow] = []
    for index, group in enumerate(groups):
        marker = ">" if group.current else " "
        subtitle = f"总 {group.total} | 通过 {group.accepted} | 待处理 {group.pending}"
        if group.failed:
            subtitle += f" | 未通过 {group.failed}"
        rows.append(ListRow(f"{marker} {group.title}  |  {subtitle}", row_id=f"queue-group:{group.set_id}"))
    return rows


def _queue_item_rows(state) -> list[ListRow]:
    task = state.queue.current_task
    if task is not None:
        return [_queue_item_row_from_task_item(item, index == task.current_index, index) for index, item in enumerate(task.items)]

    snapshot = select_queue_snapshot(state)
    snapshot_items = read_value(snapshot, "items", default=None) if snapshot is not None else None
    if isinstance(snapshot_items, list):
        return [_queue_item_row_from_view(item, index) for index, item in enumerate(snapshot_items)]
    return []


def _queue_item_row_from_view(item: object, index: int) -> ListRow:
    marker = ">" if bool(read_value(item, "is_current", default=False)) else " "
    label = str(read_value(item, "label", default="") or "").strip()
    title = str(read_value(item, "title", default="") or "").strip()
    status = localize_text(read_value(item, "status_badge", "status", default=""))
    attempts = read_value(item, "attempt_count", default=0) or 0
    parts = [part for part in (status, f"尝试 {attempts}") if str(part).strip()]
    prompt = f"{marker} {label} {title}".strip()
    if parts:
        prompt += "  |  " + " / ".join(str(part) for part in parts)
    return ListRow(prompt, payload=item, row_id=f"queue-item:{index}")


def _queue_item_row_from_task_item(item: TaskItem, current: bool, index: int) -> ListRow:
    marker = ">" if current else " "
    label = str(getattr(item.problem, "label", "") or "").strip()
    title = str(getattr(item.problem, "title", "") or "").strip()
    status = localize_text(getattr(item, "status", ""))
    attempts = getattr(item, "attempt_count", 0) or 0
    parts = [part for part in (status, f"尝试 {attempts}") if str(part).strip()]
    prompt = f"{marker} {label} {title}".strip()
    if parts:
        prompt += "  |  " + " / ".join(str(part) for part in parts)
    return ListRow(prompt, payload=item, row_id=f"queue-item:{index}")


def _queue_step_subtitle(state) -> str:
    if _queue_submit_available(state):
        return "当前题等待提交；Space 或 S 提交当前版本。"
    if _queue_lifecycle(state) == "ready":
        return "队列已准备，按 Space 开始。"
    return "选择题目查看状态；按 Space 继续队列。"


def _queue_footer_summary(state) -> str:
    if _queue_submit_available(state):
        return "↑↓ 选择题目，Space/S 提交当前版本，X 暂停。"
    if _queue_lifecycle(state) == "ready":
        return "↑↓ 选择题目，Space 开始队列，X 暂停。"
    return "↑↓ 选择题目，Space 继续队列，X 暂停。"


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


def _queue_groups(state) -> list[QueueSetGroup]:
    task = state.queue.current_task
    if task is None:
        return []

    current_item_id = ""
    snapshot = select_queue_snapshot(state)
    if snapshot is not None:
        current_item_id = str(read_value(read_value(snapshot, "current", default=None), "item_id", default="") or "")
    if not current_item_id and task.current_item() is not None:
        current_item_id = task.current_item().item_id

    groups: OrderedDict[str, QueueSetGroup] = OrderedDict()
    for item in list(task.items or []):
        group = _ensure_group(groups, item)
        group.total += 1
        if _is_item_accepted(item):
            group.accepted += 1
        elif _is_item_failed(item):
            group.failed += 1
        else:
            group.pending += 1
        if item.item_id == current_item_id:
            group.current = True
    return list(groups.values())


def _ensure_group(groups: OrderedDict[str, QueueSetGroup], item: TaskItem) -> QueueSetGroup:
    set_id = str(getattr(item.problem, "problem_set_id", "") or "").strip() or "__ungrouped__"
    if set_id not in groups:
        groups[set_id] = QueueSetGroup(
            set_id=set_id,
            title=_queue_group_title(item),
        )
    return groups[set_id]


def _queue_group_title(item: TaskItem) -> str:
    set_id = str(getattr(item.problem, "problem_set_id", "") or "").strip()
    for candidate in (
        getattr(getattr(item, "problem", None), "problem_set_title", ""),
        getattr(getattr(item, "problem", None), "set_title", ""),
    ):
        title = str(candidate or "").strip()
        if title:
            return title
    if set_id:
        return f"题单 {set_id}"
    return "未标识题单"


def _is_item_accepted(item: TaskItem) -> bool:
    if str(getattr(item, "status", "") or "") == "accepted":
        return True
    last_result = getattr(item, "last_result", None)
    return str(getattr(last_result, "kind", "") or "") == "accepted"


def _is_item_failed(item: TaskItem) -> bool:
    return str(getattr(item, "status", "") or "") in {
        "failed",
        "wrong_answer",
        "compile_error",
        "runtime_error",
        "time_limit",
        "format_error",
        "unknown",
    }


def _present_problem_set_card_row(item: object) -> ListRow | None:
    row_id = str(read_value(item, "problem_set_id", default="")).strip()
    title = str(read_value(item, "display_title", default="")).strip()
    if not row_id or not title:
        return None
    subtitle = localize_text(read_value(item, "display_subtitle", default=""))
    deadline = localize_text(read_value(item, "display_deadline", default=""))
    problem_count = localize_text(read_value(item, "problem_count_label", default=""))
    prefix = "[x]" if bool(read_value(item, "selected", default=False)) else "[ ]"
    compact = " | ".join(part for part in (subtitle, deadline, problem_count) if part)
    prompt = f"{prefix} {title}" + (f"  |  {compact}" if compact else "")
    return ListRow(prompt, payload=item, row_id=row_id)


def _problem_prompt_card(item: object) -> str:
    label = str(read_value(item, "label", default="")).strip()
    title = str(read_value(item, "display_title", default="")).strip()
    status = localize_text(read_value(item, "display_status", default=""))
    prefix = "[x]" if bool(read_value(item, "selected", default=False)) else "[ ]"
    body = f"{prefix} {label} {title}".strip()
    return body + (f"  |  {status}" if status else "")


def _problem_prompt_legacy(item: object, *, selected: bool) -> str:
    prefix = "[x]" if selected else "[ ]"
    body = f"{prefix} {getattr(item, 'label', '')} {getattr(item, 'title', '')}".strip()
    status = localize_text(getattr(item, "status_text", ""))
    return body + (f"  |  {status}" if status else "")


def _health_branch_state(state, branch: str) -> str:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    if snapshot is not None:
        return str(read_value(read_value(snapshot, branch, default=None), "state", default="") or "")
    if branch == "api":
        return str(getattr(state.health, "api_state", "") or "")
    return str(getattr(state.health, "pta_session_state", "") or "")


def _health_branch_detail(state, branch: str) -> str:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    if snapshot is not None:
        return str(read_value(read_value(snapshot, branch, default=None), "detail", default="") or "")
    if branch == "api":
        return str(getattr(state.health, "api_message", "") or "")
    return str(getattr(state.health, "pta_message", "") or "")


def _api_ready(state) -> bool:
    return _health_branch_state(state, "api") in {"readable", "ready"}


def _pta_ready(state) -> bool:
    return _health_branch_state(state, "pta") in {"readable", "ready"}


def _queue_submit_available(state) -> bool:
    task = state.queue.current_task
    if task is not None:
        current_item = task.current_item()
        return bool(current_item is not None and current_item.last_attempt_id and current_item.status == "review_ready")

    snapshot = select_queue_snapshot(state)
    current = read_value(snapshot, "current", default=None) if snapshot is not None else None
    status = str(read_value(current, "status", default="") or "")
    next_action = str(read_value(current, "next_action_label", default="") or "")
    return status == "review_ready" or next_action == "submit_current"
