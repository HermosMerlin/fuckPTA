"""Right panel presenter for compact state summaries."""

from __future__ import annotations

from domain.enums import ScreenMode
from tui.ui_text import is_startup_loading_screen, localize_text, startup_detail_text
from tui.view_models import (
    ListRow,
    RightPanelViewModel,
    read_value,
    select_attempt_list_snapshot,
    select_health_snapshot,
    select_queue_snapshot,
)


def present_right_panel(state) -> RightPanelViewModel:
    return RightPanelViewModel(
        detail_title="当前摘要",
        detail_body=_non_empty_block(_detail_body(state), _default_detail(state)),
        supplement_title="页面状态",
        supplement_rows=[],
        status_title="运行状态",
        status_body=_non_empty_block(_status_body(state), _default_status(state)),
    )


def present_right_rows(state) -> list[ListRow]:
    return []


def present_detail_body(state) -> str:
    return present_right_panel(state).detail_body


def _detail_body(state) -> str:
    if is_startup_loading_screen(state):
        return startup_detail_text(state)

    page = _page_label(state.center_view)
    lines = [f"当前页：{page}"]
    if state.center_view == ScreenMode.API_CONFIG:
        lines.append("API 配置可保存后再次编辑。")
    elif state.center_view == ScreenMode.PTA_LOGIN:
        lines.append("打开浏览器完成登录后再确认。")
    elif state.center_view == ScreenMode.PREFERENCES:
        lines.append("偏好会影响后续队列运行。")
    elif state.center_view == ScreenMode.SETS:
        lines.append("仅显示当前题集摘要。")
    elif state.center_view == ScreenMode.PROBLEMS:
        lines.append("仅显示当前题目摘要。")
    elif state.center_view == ScreenMode.QUEUE:
        snapshot = select_queue_snapshot(state)
        if snapshot is not None:
            lines.extend(_queue_snapshot_lines(snapshot))
        elif state.queue.current_task is not None:
            lines.append(f"任务：{state.queue.current_task.title}")
            if state.queue.last_event_message:
                lines.append(localize_text(state.queue.last_event_message))
        else:
            lines.append("仅显示队列运行摘要。")
    elif state.center_view == ScreenMode.ATTEMPTS:
        snapshot = select_attempt_list_snapshot(state)
        if snapshot is not None:
            lines.extend(_attempt_snapshot_lines(snapshot))
        elif state.data.attempts_for_current_item:
            lines.append(f"记录数：{len(state.data.attempts_for_current_item)}")
        else:
            lines.append("仅显示尝试记录摘要。")
    else:
        lines.append("首页仅显示整体状态。")
    return _body(*lines)


def _status_body(state) -> str:
    snapshot = select_health_snapshot(state)
    if snapshot is not None:
        api = read_value(snapshot, "api", default=None)
        pta = read_value(snapshot, "pta", default=None)
        browser = read_value(snapshot, "browser", default=None)
        runtime = read_value(snapshot, "runtime", default=None)
        lines = [
            f"API：{localize_text(read_value(api, 'label', default=read_value(api, 'state', default='-')))}",
            f"PTA：{localize_text(read_value(pta, 'label', default=read_value(pta, 'state', default='-')))}",
            f"浏览器：{localize_text(read_value(browser, 'label', default='-') or '-')}",
            f"运行：{localize_text(read_value(runtime, 'label', default='-') or '-')}",
        ]
        if state.center_view == ScreenMode.API_CONFIG:
            lines.append(f"模型：{read_value(api, 'model', default='-') or '-'}")
        if state.center_view == ScreenMode.PTA_LOGIN:
            lines.append(f"提示：{localize_text(read_value(pta, 'detail', default='-') or '-')}")
        if state.center_view in {ScreenMode.SETS, ScreenMode.PROBLEMS}:
            lines.append(f"已选：{state.selection_count()}")
        if state.center_view == ScreenMode.QUEUE:
            queue_snapshot = select_queue_snapshot(state)
            if queue_snapshot is not None:
                summary = read_value(queue_snapshot, "summary", default=None)
                lines.append(f"队列：{localize_text(read_value(queue_snapshot, 'lifecycle', default='-'))}")
                if summary is not None:
                    lines.append(
                        "统计："
                        + " / ".join(
                            [
                                f"总 {read_value(summary, 'total', default=0)}",
                                f"运行 {read_value(summary, 'running', default=0)}",
                                f"待 {read_value(summary, 'pending', default=0)}",
                                f"过 {read_value(summary, 'accepted', default=0)}",
                                f"错 {read_value(summary, 'failed', default=0)}",
                            ]
                        )
                    )
            else:
                lines.append(f"队列：{localize_text(state.queue.lifecycle)}")
        if state.center_view == ScreenMode.ATTEMPTS:
            attempt_snapshot = select_attempt_list_snapshot(state)
            if attempt_snapshot is not None:
                lines.append(f"尝试：{len(read_value(attempt_snapshot, 'attempts', default=[]))}")
            else:
                lines.append(f"尝试：{len(state.data.attempts_for_current_item)}")
        return _body(*lines)

    lines = [
        f"API：{localize_text(state.health.api_label())}",
        f"PTA：{localize_text(state.health.pta_label())}",
        f"浏览器：-",
        f"运行：-",
    ]
    if state.center_view == ScreenMode.API_CONFIG:
        lines.append(f"模型：{state.health.model_name or '-'}")
    if state.center_view == ScreenMode.PTA_LOGIN:
        lines.append(f"提示：{localize_text(state.health.pta_message) or '-'}")
    if state.center_view in {ScreenMode.SETS, ScreenMode.PROBLEMS}:
        lines.append(f"已选：{state.selection_count()}")
    if state.center_view == ScreenMode.QUEUE:
        lines.append(f"队列：{localize_text(state.queue.lifecycle)}")
    if state.center_view == ScreenMode.ATTEMPTS:
        lines.append(f"尝试：{len(state.data.attempts_for_current_item)}")
    return _body(*lines)


def _default_detail(state) -> str:
    return _body(
        f"当前页：{_page_label(state.center_view)}",
        "右栏仅保留状态摘要，不再展示细节列表。",
    )


def _default_status(state) -> str:
    return _body(
        f"当前页：{_page_label(state.center_view)}",
        localize_text(state.message) or "暂无状态消息。",
    )


def _page_label(view: str) -> str:
    return {
        ScreenMode.HOME: "首页",
        ScreenMode.API_CONFIG: "API 配置",
        ScreenMode.PTA_LOGIN: "PTA 登录",
        ScreenMode.PREFERENCES: "偏好设置",
        ScreenMode.SETS: "题集列表",
        ScreenMode.PROBLEMS: "题目列表",
        ScreenMode.QUEUE: "队列",
        ScreenMode.ATTEMPTS: "尝试记录",
    }.get(view, view)


def _queue_snapshot_lines(snapshot: object) -> list[str]:
    current = read_value(snapshot, "current", default=None)
    summary = read_value(snapshot, "summary", default=None)
    lines = [
        f"任务：{read_value(snapshot, 'title', default='-') or '-'}",
        f"队列：{localize_text(read_value(snapshot, 'lifecycle', default='-'))}",
    ]
    current_text = " ".join(
        part
        for part in [
            str(read_value(current, "problem_label", default="") or "").strip(),
            str(read_value(current, "problem_title", default="") or "").strip(),
        ]
        if part
    ).strip()
    if current_text:
        lines.append(f"当前：{current_text}")
    if summary is not None:
        lines.append(
            "统计："
            + " / ".join(
                [
                    f"总 {read_value(summary, 'total', default=0)}",
                    f"运行 {read_value(summary, 'running', default=0)}",
                    f"待 {read_value(summary, 'pending', default=0)}",
                    f"过 {read_value(summary, 'accepted', default=0)}",
                    f"错 {read_value(summary, 'failed', default=0)}",
                ]
            )
        )
    return lines


def _attempt_snapshot_lines(snapshot: object) -> list[str]:
    attempts = read_value(snapshot, "attempts", default=[]) or []
    lines = [
        f"题目：{read_value(snapshot, 'problem_label', default='-') or '-'} {read_value(snapshot, 'problem_title', default='-') or '-'}".strip(),
        f"记录数：{len(attempts)}",
    ]
    default_view = read_value(snapshot, "default_view", default="")
    if default_view:
        lines.append(f"默认视图：{localize_text(default_view)}")
    return lines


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
