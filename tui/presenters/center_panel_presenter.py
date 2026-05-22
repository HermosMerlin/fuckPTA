"""Center panel presenter for the Phase 3 task-flow TUI."""

from __future__ import annotations

import re

from rich.cells import cell_len
from rich.text import Text

from app_models import ProblemSetSummary, TaskItem
from domain.enums import ScreenMode
from domain.presentation import build_problem_set_card, normalize_problem_set_title, problem_set_card_sort_key, remaining_time_badge
from tui.ui_text import (
    animated_status_label,
    is_queue_preparation_loading_screen,
    is_startup_loading_screen,
    localize_text,
    startup_progress_lines,
)
from tui.view_models import (
    CenterPanelViewModel,
    ListRow,
    StyledPrompt,
    read_value,
    select_problem_set_cards,
    select_queue_current_index,
    select_queue_snapshot,
)


PROBLEM_SET_ROW_LIMIT = 86


def present_center_panel(state) -> CenterPanelViewModel:
    if is_queue_preparation_loading_screen(state):
        return CenterPanelViewModel(
            title="正在准备队列",
            rows=[ListRow(line, row_id=f"queue-preparing-{index}", disabled=True) for index, line in enumerate(startup_progress_lines(state))],
            step_title="EXECUTION",
            step_subtitle="正在从已选题单获取题目并创建执行队列。",
            footer_summary="准备完成后进入执行工作台。",
            is_loading_screen=True,
        )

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
    if state.center_view == ScreenMode.QUEUE:
        return _present_queue(state)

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
    footer = "↑↓ 选择题单，Enter 选中/取消，Space 开始执行，R 刷新。"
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


def _problem_set_source(state) -> tuple[str, object | None]:
    cards = select_problem_set_cards(state)
    if cards is not None:
        return "cards", cards
    legacy_sets = getattr(getattr(state, "data", None), "problem_sets", None)
    if isinstance(legacy_sets, list):
        return "legacy", legacy_sets
    return "none", None


def _queue_source(state) -> object | None:
    snapshot = select_queue_snapshot(state)
    if snapshot is not None:
        return snapshot
    return state.queue.current_task


def _problem_set_rows(state) -> list[ListRow]:
    source_kind, source = _problem_set_source(state)
    if source_kind == "cards" and isinstance(source, list):
        selected_sets = state.selected_sets
        cards = [
            build_problem_set_card(item, selected=item.problem_set_id in selected_sets)
            if isinstance(item, ProblemSetSummary)
            else item
            for item in source
        ]
        rows: list[ListRow] = []
        for item in sorted(cards, key=_problem_set_card_row_sort_key):
            row = _present_problem_set_card_row(item)
            if row is not None:
                rows.append(row)
        return rows
    if source_kind == "legacy" and isinstance(source, list):
        cards = [build_problem_set_card(item, selected=item.problem_set_id in state.selected_sets) for item in source]
        rows: list[ListRow] = []
        for item in sorted(cards, key=problem_set_card_sort_key):
            row = _present_problem_set_card_row(item)
            if row is not None:
                rows.append(row)
        return rows
    return []


def _queue_item_rows(state) -> list[ListRow]:
    task = state.queue.current_task
    if task is not None:
        return [_queue_item_row_from_task_item(state, item, index == task.current_index, index) for index, item in enumerate(task.items)]

    snapshot = select_queue_snapshot(state)
    snapshot_items = read_value(snapshot, "items", default=None) if snapshot is not None else None
    if isinstance(snapshot_items, list):
        return [_queue_item_row_from_view(state, item, index) for index, item in enumerate(snapshot_items)]
    return []


def _queue_item_row_from_view(state: object, item: object, index: int) -> ListRow:
    marker = ">" if bool(read_value(item, "is_current", default=False)) else " "
    label = str(read_value(item, "label", default="") or "").strip()
    title = str(read_value(item, "title", default="") or "").strip()
    raw_status = str(read_value(item, "status", "status_badge", default="") or "").strip()
    status = animated_status_label(state, localize_text(read_value(item, "status_badge", "status", default="")), raw_status)
    attempts = read_value(item, "attempt_count", default=0) or 0
    parts = [part for part in (status, f"尝试 {attempts}") if str(part).strip()]
    prompt = f"{marker} {label} {title}".strip()
    if parts:
        prompt += "  |  " + " / ".join(str(part) for part in parts)
    return ListRow(
        StyledPrompt(prompt, _queue_item_visual(marker=marker, label=label, title=title, status=status, attempts=attempts, raw_status=raw_status)),
        payload=item,
        row_id=f"queue-item:{index}",
)


def _queue_item_row_from_task_item(state: object, item: TaskItem, current: bool, index: int) -> ListRow:
    marker = ">" if current else " "
    label = str(getattr(item.problem, "label", "") or "").strip()
    title = str(getattr(item.problem, "title", "") or "").strip()
    raw_status = str(getattr(item, "status", "") or "").strip()
    status = animated_status_label(state, localize_text(raw_status), raw_status)
    attempts = getattr(item, "attempt_count", 0) or 0
    parts = [part for part in (status, f"尝试 {attempts}") if str(part).strip()]
    prompt = f"{marker} {label} {title}".strip()
    if parts:
        prompt += "  |  " + " / ".join(str(part) for part in parts)
    return ListRow(
        StyledPrompt(prompt, _queue_item_visual(marker=marker, label=label, title=title, status=status, attempts=attempts, raw_status=raw_status)),
        payload=item,
        row_id=f"queue-item:{index}",
    )


def _queue_item_visual(*, marker: str, label: str, title: str, status: str, attempts: object, raw_status: str) -> Text:
    visual = Text()
    visual.append(marker, style="bold #8cc7ff" if marker == ">" else "#6f7d8c")
    body = f"{label} {title}".strip()
    if body:
        visual.append(f" {body}", style="#e8eef5")
    if status:
        visual.append("  |  ", style="#6f7d8c")
        visual.append(status, style=_queue_status_style(raw_status))
    if str(attempts).strip():
        visual.append(" / ", style="#6f7d8c")
        visual.append(f"尝试 {attempts}", style="#aab2bb")
    return visual


def _queue_status_style(status: str) -> str:
    normalized = str(status or "").strip().lower().replace(" ", "_")
    if normalized in {"accepted", "completed", "done", "finished"}:
        return "bold #a9cdb2"
    if normalized in {"failed", "wrong_answer", "compile_error", "runtime_error", "time_limit", "format_error", "cancelled", "unknown"}:
        return "bold #ddb384"
    if normalized in {"running", "checking", "generating", "loading_problem", "filling_editor", "waiting_result", "submitting", "retrying", "preparing", "pause_requested"}:
        return "bold #a8bed3"
    if normalized in {"pending", "queued", "missing", "skipped", "paused", "review_ready", "ready"}:
        return "bold #aab2bb"
    return "#cfd8e1"


def _queue_step_subtitle(state) -> str:
    if _queue_submit_available(state):
        return "当前题等待提交；Space 提交当前版本。"
    if _queue_lifecycle(state) == "ready":
        return "队列已准备，按 Space 开始。"
    return "选择题目查看状态；按 Space 继续队列。"


def _queue_footer_summary(state) -> str:
    if _queue_submit_available(state):
        return "↑↓ 选择题目，Space 提交当前版本，X 暂停。"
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


def _present_problem_set_card_row(item: object) -> ListRow | None:
    row_id = str(read_value(item, "problem_set_id", default="")).strip()
    title = normalize_problem_set_title(str(read_value(item, "display_title", "raw_name", default="")).strip())
    if not row_id or not title:
        return None
    selected = bool(read_value(item, "selected", default=False))
    prefix = _selection_marker(selected)
    deadline, deadline_state = _problem_set_remaining_label(item)
    pass_status, pass_state = _problem_set_pass_label(item)
    pass_chip = f" {pass_status} "
    tag_gap = "  "
    deadline_chip = f" {deadline} "
    right = f"{pass_chip}{tag_gap}{deadline_chip}"
    left_prefix = f"{prefix} "
    title_limit = max(12, PROBLEM_SET_ROW_LIMIT - cell_len(left_prefix) - cell_len(right) - 2)
    clipped_title = _truncate_text(title, title_limit)
    gap = " " * max(2, PROBLEM_SET_ROW_LIMIT - cell_len(left_prefix) - cell_len(clipped_title) - cell_len(right))
    prompt = f"{left_prefix}{clipped_title}{gap}{right}"
    visual = _problem_set_row_visual(
        selected=selected,
        deadline=deadline,
        deadline_state=deadline_state,
        pass_status=pass_status,
        pass_state=pass_state,
        title=clipped_title,
        gap=gap,
        tag_gap=tag_gap,
    )
    return ListRow(StyledPrompt(prompt, visual), payload=item, row_id=row_id)


def _problem_set_row_visual(
    *,
    selected: bool,
    deadline: str,
    deadline_state: str,
    pass_status: str,
    pass_state: str,
    title: str,
    gap: str,
    tag_gap: str,
) -> Text:
    visual = Text()
    visual.append(_selection_marker(selected), style="bold #8cc7ff" if selected else "#6f7d8c")
    visual.append(" ")
    visual.append(title, style="bold #f7f9fb" if selected else "#e8eef5")
    visual.append(gap)
    visual.append(f" {pass_status} ", style=_pass_chip_style(pass_state))
    visual.append(tag_gap)
    visual.append(f" {deadline} ", style=_deadline_chip_style(deadline_state, deadline))
    return visual


def _deadline_chip_style(state: str, label: str = "") -> str:
    if state == "expired":
        return "bold #e0aaa3"
    if state == "upcoming":
        days = _remaining_days_from_label(label)
        if days is not None and days <= 3:
            return "bold #ddb384"
        if days is not None and days <= 7:
            return "bold #d5c18c"
        return "bold #a8bed3"
    return "bold #aab2bb"


def _pass_chip_style(state: str) -> str:
    if state == "accepted":
        return "bold #a9cdb2"
    if state == "partial":
        return "bold #ddb384"
    return "bold #aab2bb"


def _remaining_days_from_label(label: str) -> int | None:
    match = re.search(r"(\d+)天", str(label or ""))
    if not match:
        return None
    return int(match.group(1))


def _selection_marker(selected: bool) -> str:
    return "[x]" if selected else "[ ]"


def _problem_set_remaining_label(item: object) -> tuple[str, str]:
    label, computed_state = remaining_time_badge(
        str(read_value(item, "deadline", "display_deadline", default="") or ""),
        sort_key=str(read_value(item, "deadline_sort_key", default="") or ""),
        state=str(read_value(item, "deadline_state", default="") or ""),
    )
    state = str(read_value(item, "deadline_state", default="") or "").strip().lower()
    return (_compact_inline_text(localize_text(label) or "无期限"), computed_state or state or "none")


def _problem_set_pass_label(item: object) -> tuple[str, str]:
    raw_status = str(read_value(item, "status", "status_badge", "display_status", default="") or "").strip()
    normalized = raw_status.lower().replace(" ", "_")
    if normalized in {"accepted", "completed", "done", "finished", "closed"}:
        return ("全部通过", "accepted")
    if normalized in {"wrong_answer", "compile_error", "runtime_error", "time_limit", "format_error", "failed"}:
        return ("未完全通过", "partial")
    return ("未交", "missing")


def _compact_inline_text(value: object) -> str:
    return str(value or "").replace(" ", "").strip()


def _truncate_text(text: str, limit: int) -> str:
    clean = " ".join(str(text or "").split())
    if cell_len(clean) <= limit:
        return clean
    if limit <= 1:
        return "…"
    ellipsis = "…"
    available = max(0, limit - cell_len(ellipsis))
    clipped = ""
    used = 0
    for character in clean:
        width = cell_len(character)
        if used + width > available:
            break
        clipped += character
        used += width
    clipped = clipped.rstrip()
    return f"{clipped}{ellipsis}" if clipped else ellipsis


def _problem_set_card_row_sort_key(item: object) -> tuple[int, str, str, str]:
    status = str(read_value(item, "status", default="") or "")
    deadline_state = str(read_value(item, "deadline_state", default="none") or "none").strip().lower()
    has_actionable_deadline = deadline_state in {"upcoming", "expired"}
    finished = status.strip().lower().replace(" ", "_") in {"accepted", "completed", "done", "finished", "closed"}
    if not finished and deadline_state == "upcoming":
        bucket = 0
    elif not finished and deadline_state == "expired":
        bucket = 1
    elif not finished and has_actionable_deadline:
        bucket = 2
    elif not finished:
        bucket = 3
    elif has_actionable_deadline:
        bucket = 4
    else:
        bucket = 5
    return (
        bucket,
        str(read_value(item, "deadline_sort_key", default="9999-12-31T23:59:59") or "9999-12-31T23:59:59"),
        str(read_value(item, "display_title", default="") or "").casefold(),
        str(read_value(item, "problem_set_id", default="") or ""),
    )


def _health_branch_state(state, branch: str) -> str:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    if snapshot is not None:
        return str(read_value(read_value(snapshot, branch, default=None), "state", default="") or "")
    if branch == "api":
        return str(getattr(state.health, "api_state", "") or "")
    return str(getattr(state.health, "pta_session_state", "") or "")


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
