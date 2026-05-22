"""Right panel presenter for the Phase 3 task-flow TUI."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import cast

from domain.enums import ScreenMode
from rich.cells import cell_len
from rich.text import Text

from tui.ui_text import animated_status_label, localize_action, localize_text, status_animation_frame
from tui.view_models import (
    ListRow,
    RightPanelViewModel,
    StyledPrompt,
    select_queue_snapshot,
)


STATUS_CARD_WIDTH = 26
STATUS_CARD_TEXT_WIDTH = STATUS_CARD_WIDTH - 6


def present_right_panel(state: object) -> RightPanelViewModel:
    if _shows_queue_status_panel(state):
        return RightPanelViewModel(
            detail_title="当前任务",
            detail_body=_queue_detail_body(state),
            supplement_title="执行状态",
            supplement_rows=_queue_status_rows(state),
            status_title="队列概览",
            status_body=_queue_status_body(state),
        )

    return RightPanelViewModel(
        detail_title="",
        detail_body="",
        supplement_title="",
        supplement_rows=present_right_rows(state),
        status_title="",
        status_body="",
    )


def present_right_rows(state: object) -> list[ListRow]:
    if _shows_queue_status_panel(state):
        return _queue_status_rows(state)

    return [
        ListRow(_pta_status_row(state), row_id="right-pta-status"),
        ListRow(_api_status_row(state), row_id="right-api-status"),
        ListRow("", row_id="right-pref-spacer-1", disabled=True),
        ListRow("", row_id="right-pref-spacer-2", disabled=True),
        ListRow(_skip_accepted_row(state), row_id="right-pref-skip-accepted"),
        ListRow(_auto_retry_row(state), row_id="right-pref-auto-retry"),
    ]


def present_detail_body(state: object) -> str:
    return present_right_panel(state).detail_body


def _shows_queue_status_panel(state: object) -> bool:
    return str(getattr(state, "center_view", "") or "") == ScreenMode.QUEUE or _queue_lifecycle(state) == "preparing"


def _queue_status_rows(state: object) -> list[ListRow]:
    current = _queue_current_info(state)
    lifecycle = _queue_lifecycle(state)
    rows = [
        _disabled_queue_row("queue-status", f"队列：{_localized_status(state, lifecycle or current['status'] or 'idle')}"),
        _disabled_queue_row("queue-current", f"当前：{current['title']}"),
        _disabled_queue_row("queue-stage", f"阶段：{current['stage']}"),
        _disabled_queue_row("queue-progress", f"进度：{_queue_progress_text(state)}"),
    ]
    next_action = str(current.get("next_action", "") or "").strip()
    if next_action:
        rows.append(_disabled_queue_row("queue-next-action", f"下一步：{localize_action(next_action)}"))
    return rows


def _disabled_queue_row(row_id: str, prompt: str) -> ListRow:
    return ListRow(prompt, row_id=row_id, disabled=True)


def _queue_detail_body(state: object) -> str:
    current = _queue_current_info(state)
    lines = [
        f"当前：{current['title']}",
        f"状态：{_localized_status(state, current['status'])}",
        f"阶段：{current['stage']}",
    ]
    attempts = _to_int(current.get("attempt_count", 0))
    if attempts:
        lines.append(f"尝试：{attempts}")
    next_action = str(current.get("next_action", "") or "").strip()
    if next_action:
        lines.append(f"下一步：{localize_action(next_action)}")
    return "\n".join(line for line in lines if line.strip())


def _queue_status_body(state: object) -> str:
    lifecycle = _queue_lifecycle(state)
    lines = [
        f"队列：{_localized_status(state, lifecycle or 'idle')}",
        f"进度：{_queue_progress_text(state)}",
    ]
    message = _queue_message(state)
    if message:
        lines.append(message)
    return "\n".join(lines)


def _queue_current_info(state: object) -> dict[str, object]:
    if _queue_lifecycle(state) == "preparing":
        return {
            "title": "正在准备执行队列",
            "status": "preparing",
            "stage": "正在获取题目与缓存",
            "next_action": "",
            "attempt_count": 0,
        }

    task = _read_value(_read_value(state, "queue"), "current_task")
    if task is not None:
        current_item = getattr(task, "current_item", None)
        item = current_item() if callable(current_item) else None
        if item is not None:
            problem = _read_value(item, "problem")
            title = _join_label_title(_read_value(problem, "label"), _read_value(problem, "title"))
            return {
                "title": title or "未命名题目",
                "status": str(_read_value(item, "status") or "pending"),
                "stage": _queue_stage_label(_read_value(item, "current_stage_label"), _read_value(item, "current_stage")),
                "next_action": _queue_next_action_for_item(item),
                "attempt_count": _to_int(_read_value(item, "attempt_count")),
            }

    snapshot = select_queue_snapshot(state)
    current = _read_value(snapshot, "current")
    if current is not None:
        title = _join_label_title(_read_value(current, "problem_label"), _read_value(current, "problem_title"))
        return {
            "title": title or "未命名题目",
            "status": str(_read_value(current, "status") or "pending"),
            "stage": _queue_stage_label(_read_value(current, "stage_label"), _read_value(current, "stage")),
            "next_action": str(_read_value(current, "next_action_label") or ""),
            "attempt_count": _to_int(_read_value(current, "attempt_count")),
        }

    return {
        "title": "正在准备执行队列",
        "status": "preparing",
        "stage": "正在获取题目与缓存",
        "next_action": "",
        "attempt_count": 0,
    }


def _queue_lifecycle(state: object) -> str:
    queue = _read_value(state, "queue")
    live = str(_read_value(queue, "lifecycle") or "").strip()
    if live and live != "idle":
        return live
    snapshot = select_queue_snapshot(state)
    snapshot_lifecycle = str(_read_value(snapshot, "lifecycle") or "").strip()
    if snapshot_lifecycle:
        return snapshot_lifecycle
    task = _read_value(queue, "current_task")
    return str(_read_value(task, "status") or live or "idle").strip()


def _queue_progress_text(state: object) -> str:
    summary = _queue_summary(state)
    total = int(summary.get("total", 0) or 0)
    if total <= 0:
        return "等待队列生成"
    accepted = int(summary.get("accepted", 0) or 0)
    failed = int(summary.get("failed", 0) or 0)
    skipped = int(summary.get("skipped", 0) or 0)
    pending = int(summary.get("pending", 0) or 0)
    running = int(summary.get("running", 0) or 0)
    parts = [f"{accepted}/{total} 通过", f"待处理 {pending}"]
    if running:
        parts.append(f"运行中 {running}")
    if failed:
        parts.append(f"未通过 {failed}")
    if skipped:
        parts.append(f"跳过 {skipped}")
    return " | ".join(parts)


def _queue_summary(state: object) -> dict[str, int]:
    task = _read_value(_read_value(state, "queue"), "current_task")
    counts_method = getattr(task, "counts", None)
    if task is not None and callable(counts_method):
        raw_counts = counts_method()
        counts: Mapping[object, object] = cast(Mapping[object, object], raw_counts) if isinstance(raw_counts, Mapping) else {}
        task_items = _read_value(task, "items")
        total = len(task_items) if isinstance(task_items, list) else 0
        result = {key: _to_int(counts.get(key)) for key in ("accepted", "failed", "skipped", "pending", "running")}
        result["total"] = total
        return result

    snapshot_summary = _read_value(select_queue_snapshot(state), "summary")
    if snapshot_summary is not None:
        return {
            key: _to_int(_read_value(snapshot_summary, key))
            for key in ("total", "accepted", "failed", "skipped", "pending", "running")
        }

    raw_selected_sets = getattr(state, "selected_sets", set()) or set()
    selected_sets = len(raw_selected_sets) if isinstance(raw_selected_sets, (set, list, tuple)) else 0
    return {"total": selected_sets, "accepted": 0, "failed": 0, "skipped": 0, "pending": 0, "running": 0}


def _queue_message(state: object) -> str:
    queue = _read_value(state, "queue")
    for candidate in (
        _read_value(queue, "last_event_message"),
        _read_value(select_queue_snapshot(state), "last_message"),
        _read_value(state, "message"),
    ):
        text = str(candidate or "").strip()
        if text:
            return text
    return ""


def _queue_stage_label(label: object, stage: object) -> str:
    for candidate in (label, stage):
        text = localize_text(candidate)
        if text:
            return text
    return "等待更新"


def _queue_next_action_for_item(item: object) -> str:
    status = str(_read_value(item, "status") or "").strip()
    if status == "review_ready" and str(_read_value(item, "last_attempt_id") or "").strip():
        return "submit_current"
    return str(_read_value(item, "next_action_label") or "")


def _localized_status(state: object, status: object) -> str:
    raw_status = str(status or "").strip()
    return animated_status_label(state, localize_text(raw_status), raw_status) or "等待更新"


def _join_label_title(label: object, title: object) -> str:
    return " ".join(part for part in (str(label or "").strip(), str(title or "").strip()) if part)


def _to_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return default
        try:
            return int(text)
        except ValueError:
            return default
    try:
        index = getattr(value, "__index__")
    except AttributeError:
        return default
    if callable(index):
        index_callable = cast(Callable[[], int], index)
        try:
            return index_callable()
        except (TypeError, ValueError):
            return default
    return default


def _pta_status_row(state: object) -> str:
    status_state = _pta_status_state(state)
    return _status_card_prompt(
        "PTA",
        _pta_login_label(state),
        status_state,
        _right_focused(state),
        _status_card_animation_frame(state, status_state),
    )


def _api_status_row(state: object) -> str:
    status_state = _api_status_state(state)
    return _status_card_prompt(
        "API",
        _api_status_label(state),
        status_state,
        _right_focused(state),
        _status_card_animation_frame(state, status_state),
    )


def _skip_accepted_row(state: object) -> str:
    enabled = bool(getattr(getattr(state, "preferences", None), "skip_accepted", True))
    return _preference_prompt(
        _selection_marker(enabled),
        "跳过已通过",
        "开" if enabled else "关",
        enabled,
    )


def _auto_retry_row(state: object) -> str:
    preferences = getattr(state, "preferences", None)
    retry_profile = str(getattr(preferences, "retry_profile", "retry_3") or "retry_3")
    enabled = retry_profile != "off"
    return _preference_prompt(_selection_marker(enabled), "自动重试", "开" if enabled else "关", enabled)


def _status_card_prompt(label: str, value: str, state: str, focused: bool, animation_frame: str = "") -> StyledPrompt:
    hint = "Enter 设置" if focused else ""
    body = _status_card_body(value, hint)
    top = _status_card_top(label, animation_frame)
    bottom = _status_card_bottom()
    plain = f"{top}\n│ {_status_dot_plain()} {body}{_status_card_body_pad(body)}│\n{bottom}"
    visual = Text()
    frame_style = _status_frame_style(state)
    body_style = _status_body_style(state)
    _append_text(visual, top, style=frame_style)
    _append_text(visual, "\n", style=frame_style)
    _append_text(visual, "│ ", style=frame_style)
    _append_text(visual, _status_dot_plain(), style=_status_dot_style(state))
    _append_text(visual, " ", style=body_style)
    _append_text(visual, body, style=body_style)
    _append_text(visual, _status_card_body_pad(body), style=body_style)
    _append_text(visual, "│", style=frame_style)
    _append_text(visual, "\n", style=frame_style)
    _append_text(visual, bottom, style=frame_style)
    return StyledPrompt(plain, visual)


def _status_card_top(label: str, animation_frame: str = "") -> str:
    frame = str(animation_frame or "").strip()
    title = f"╭─ {label}{f' {frame}' if frame else ''} "
    return title + ("─" * max(1, STATUS_CARD_WIDTH - cell_len(title) - 1)) + "╮"


def _status_card_bottom() -> str:
    return "╰" + ("─" * (STATUS_CARD_WIDTH - 2)) + "╯"


def _status_card_body(value: str, hint: str) -> str:
    text = str(value or "").strip()
    if hint:
        text = f"{text}  {hint}" if text else hint
    return _truncate_card_text(text, STATUS_CARD_TEXT_WIDTH)


def _status_card_body_pad(body: str) -> str:
    return " " * max(1, STATUS_CARD_WIDTH - 5 - cell_len(body))


def _truncate_card_text(text: str, limit: int) -> str:
    clean = " ".join(str(text or "").split())
    if cell_len(clean) <= limit:
        return clean
    if limit <= 1:
        return "…"
    available = limit - cell_len("…")
    clipped = ""
    for char in clean:
        if cell_len(clipped + char) > available:
            break
        clipped += char
    return clipped.rstrip() + "…"


def _status_dot_plain() -> str:
    return "●"


def _preference_prompt(marker: str, label: str, value: str, enabled: bool, *, top_padding: int = 0) -> StyledPrompt:
    spacer = "\n" * max(0, top_padding)
    plain = f"{spacer}  {marker} {label}  {value}"
    visual = Text()
    _append_text(visual, spacer)
    _append_text(visual, "  ")
    _append_text(visual, marker, style="bold #8cc7ff" if enabled else "#6f7d8c")
    _append_text(visual, f" {label}  ", style="#cfd8e1")
    _append_text(visual, value, style="bold #9ad7b1" if enabled else "#9aa6b2")
    return StyledPrompt(plain, visual)


def _append_text(visual: Text, text: str, *, style: str | None = None) -> None:
    _ = visual.append(text, style=style)


def _status_card_animation_frame(state: object, status_state: str) -> str:
    if status_state in {"checking", "logging_in"}:
        return status_animation_frame(state)
    return ""


def _status_frame_style(state: str) -> str:
    if state == "ready":
        return "#6fa783"
    if state in {"checking", "logging_in"}:
        return "#6f90aa"
    if state == "missing":
        return "#6f7d8c"
    return "#b98578"


def _status_dot_style(state: str) -> str:
    if state == "ready":
        return "bold #8fbe9d"
    if state in {"checking", "logging_in"}:
        return "bold #8aa8c2"
    if state == "missing":
        return "bold #8c96a1"
    return "bold #cf8d81"


def _status_body_style(state: str) -> str:
    if state == "ready":
        return "#cfe2d5"
    if state in {"checking", "logging_in"}:
        return "#c7d5e1"
    if state == "missing":
        return "#c5ccd3"
    return "#e0b3aa"


def _right_focused(state: object) -> bool:
    return str(getattr(state, "focus_region", "") or "") == "right"


def _selection_marker(selected: bool) -> str:
    return "[x]" if selected else "[ ]"


def _pta_login_label(state: object) -> str:
    pta_state = _pta_raw_state(state)
    account_label = ""
    snapshot = _health_snapshot(state)
    if snapshot is not None:
        pta = _read_value(snapshot, "pta")
        account_label = _clean_pta_account_label(
            _read_value(pta, "account_name", "account", "username", "user", "name", "label")
        )
    if pta_state in {"ready", "readable"}:
        return account_label or "已登录"
    if pta_state == "logging_in":
        return "继续登录"
    if pta_state in {"checking", "failed", "unreadable"}:
        return "重新检查"
    return "去登录"


def _pta_status_state(state: object) -> str:
    pta_state = _pta_raw_state(state)
    if pta_state in {"ready", "readable"}:
        return "ready"
    if pta_state == "logging_in":
        return "logging_in"
    if pta_state == "checking":
        return "checking"
    if pta_state in {"missing", "", "expired", "empty"}:
        return "missing"
    return "failed"


def _pta_raw_state(state: object) -> str:
    pta_state = ""
    snapshot = _health_snapshot(state)
    if snapshot is not None:
        pta_state = str(_read_value(_read_value(snapshot, "pta"), "state") or "").strip()
    if not pta_state:
        pta_state = str(getattr(getattr(state, "health", None), "pta_session_state", "") or "").strip()
    return pta_state


def _clean_pta_account_label(value: object) -> str:
    text = str(value or "").strip()
    generic = {"", "ready", "readable", "已登录", "就绪", "pta ready", "pta readable"}
    return "" if text.casefold() in generic else text


def _api_status_label(state: object) -> str:
    api_state = _api_raw_state(state)
    model = ""
    snapshot = _health_snapshot(state)
    if snapshot is not None:
        api = _read_value(snapshot, "api")
        model = str(_read_value(api, "model") or "").strip()
    if not model:
        health = getattr(state, "health", None)
        model = str(getattr(health, "model_name", "") or "").strip() or model
    if api_state in {"ready", "readable"}:
        return model or "可用"
    if api_state in {"missing", ""}:
        return "去配置"
    return "重新检查"


def _api_status_state(state: object) -> str:
    api_state = _api_raw_state(state)
    if api_state in {"ready", "readable"}:
        return "ready"
    if api_state == "checking":
        return "checking"
    if api_state in {"missing", ""}:
        return "missing"
    return "failed"


def _api_raw_state(state: object) -> str:
    api_state = ""
    snapshot = _health_snapshot(state)
    if snapshot is not None:
        api_state = str(_read_value(_read_value(snapshot, "api"), "state") or "").strip()
    if not api_state:
        api_state = str(getattr(getattr(state, "health", None), "api_state", "") or "").strip()
    return api_state


def _health_snapshot(state: object) -> object | None:
    ui = _read_value(state, "ui")
    return _read_value(ui, "health_snapshot")


def _read_value(source: object | None, *names: str) -> object | None:
    if source is None:
        return None
    for name in names:
        if isinstance(source, Mapping):
            mapping = cast(Mapping[object, object], source)
            value = mapping.get(name)
            if value is not None:
                return value
            continue
        if not hasattr(source, name):
            continue
        value = cast(object | None, getattr(source, name))
        if value is not None:
            return value
    return None
