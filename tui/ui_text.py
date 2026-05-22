"""Localized text helpers and startup-state helpers for the TUI."""

from __future__ import annotations

import re

from domain.enums import ScreenMode
from tui.view_models import read_value, select_health_snapshot, select_problem_set_cards


_EXACT_TEXT = {
    "accepted": "通过",
    "active": "进行中",
    "wrong_answer": "答案错误",
    "compile_error": "编译错误",
    "runtime_error": "运行错误",
    "time_limit": "超时",
    "format_error": "格式错误",
    "failed": "失败",
    "pending": "等待中",
    "review_ready": "等待确认",
    "retrying": "重试中",
    "paused": "已暂停",
    "submitting": "提交中",
    "generating": "生成中",
    "loading_problem": "加载题目中",
    "filling_editor": "填写代码中",
    "waiting_result": "等待判题",
    "skipped": "已跳过",
    "unknown": "未知",
    "generated": "已生成",
    "queued": "未开始",
    "running": "运行中",
    "completed": "已完成",
    "cancelled": "已取消",
    "idle": "空闲",
    "preparing": "准备中",
    "pause_requested": "暂停请求中",
    "missing": "未配置",
    "readable": "就绪",
    "ready": "就绪",
    "empty": "为空",
    "expired": "已过期",
    "unreadable": "不可用",
    "checking": "检查中",
    "logging_in": "登录中",
    "booting": "启动中",
    "blocked": "已阻塞",
    "due": "截止中",
    "Due": "截止中",
    "Accepted": "通过",
    "Active": "进行中",
    "Completed": "已完成",
    "Wrong Answer": "答案错误",
    "Compile Error": "编译错误",
    "Runtime Error": "运行错误",
    "Time Limit": "超时",
    "Format Error": "格式错误",
    "Failed": "失败",
    "Pending": "等待中",
    "Ready": "就绪",
    "Retrying": "重试中",
    "Paused": "已暂停",
    "Submitting": "提交中",
    "Generating": "生成中",
    "Loading": "加载中",
    "Filling": "填写中",
    "Waiting": "等待中",
    "Skipped": "已跳过",
    "Unknown": "未知",
    "Generated": "已生成",
    "Missing API": "未配置 API",
    "Checking API": "检查 API 中",
    "API Ready": "API 已就绪",
    "API Failed": "API 不可用",
    "Missing PTA Session": "未检测到 PTA 会话",
    "Checking PTA": "检查 PTA 中",
    "Logging Into PTA": "PTA 登录中",
    "PTA Ready": "PTA 已就绪",
    "PTA Session Expired": "PTA 会话已过期",
    "PTA Failed": "PTA 不可用",
    "Hidden Browser": "隐藏浏览器",
    "Visible Login Browser": "登录浏览器",
    "Detached Browser": "浏览器已断开",
    "Browser Unavailable": "浏览器不可用",
    "Booting": "启动中",
    "Blocked": "已阻塞",
    "No deadline": "无截止时间",
    "Queue paused": "队列已暂停",
}

_ACTION_TEXT = {
    "start": "开始",
    "pause": "暂停",
    "resume": "继续",
    "cancel": "取消",
    "submit_current": "提交当前版本",
    "view_attempts": "查看尝试记录",
    "open_login": "打开登录",
    "confirm_login": "确认登录",
}

_POLICY_TEXT = {
    "generate_only": "仅生成",
    "review_required": "人工确认后提交",
    "auto_submit": "自动提交",
}

_PREFIX_TEXT = {
    "Due ": "截止 ",
    "Ended ": "已结束 ",
    "Load failed: ": "加载失败：",
    "Refresh failed: ": "刷新失败：",
    "Prepare run failed: ": "准备队列失败：",
}

_INLINE_TEXT = {
    "Accepted": "通过",
    "Wrong Answer": "答案错误",
    "Compile Error": "编译错误",
    "Runtime Error": "运行错误",
    "Time Limit": "超时",
    "Format Error": "格式错误",
    "Generated": "已生成",
}

STATUS_SPINNER_FRAMES = ("|", "/", "-", "\\")

ANIMATED_STATUS_STATES = frozenset(
    {
        "running",
        "checking",
        "generating",
        "loading_problem",
        "filling_editor",
        "waiting_result",
        "submitting",
        "retrying",
        "preparing",
        "pause_requested",
        "logging_in",
    }
)


def status_animation_frame(state) -> str:
    try:
        index = int(getattr(state, "status_animation_index", 0) or 0)
    except (TypeError, ValueError):
        index = 0
    return STATUS_SPINNER_FRAMES[index % len(STATUS_SPINNER_FRAMES)]


def normalize_status_key(value: object) -> str:
    return str(value or "").strip().lower().replace(" ", "_")


def status_is_animated(value: object) -> bool:
    return normalize_status_key(value) in ANIMATED_STATUS_STATES


def animated_status_label(state, label: object, status: object) -> str:
    text = str(label or "").strip()
    if not text:
        return ""
    if status_is_animated(status):
        return f"{status_animation_frame(state)} {text}"
    return text


def is_queue_preparation_loading_screen(state) -> bool:
    queue = getattr(state, "queue", None)
    lifecycle = str(read_value(queue, "lifecycle", default="") or "").strip()
    return lifecycle == "preparing"


def localize_text(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text in _EXACT_TEXT:
        return _EXACT_TEXT[text]
    lowered = text.lower()
    if lowered in _EXACT_TEXT:
        return _EXACT_TEXT[lowered]
    for prefix, replacement in _PREFIX_TEXT.items():
        if text.startswith(prefix):
            return replacement + text[len(prefix) :]
    matched = re.fullmatch(r"(\d+)\s+problems?", text, re.IGNORECASE)
    if matched:
        return f"{matched.group(1)} 题"
    localized = text
    for source, target in _INLINE_TEXT.items():
        localized = localized.replace(source, target)
    return localized


def localize_action(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return _ACTION_TEXT.get(text, localize_text(text.replace("_", " ")))


def localize_policy(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return "-"
    return _POLICY_TEXT.get(text, localize_text(text))


def yes_no(value: bool) -> str:
    return "是" if value else "否"


def format_action_list(actions: list[object]) -> str:
    labels = [localize_action(item) for item in actions if str(item or "").strip()]
    return "、".join(label for label in labels if label)


def _health_state(state, branch: str, legacy_attr: str, default: str = "") -> str:
    snapshot = select_health_snapshot(state)
    if snapshot is not None:
        return str(read_value(read_value(snapshot, branch, default=None), "state", default=default) or default)
    return str(read_value(getattr(state, "health", None), legacy_attr, default=default) or default)


def is_startup_loading_screen(state) -> bool:
    if getattr(state.onboarding, "active", False):
        return False
    if str(getattr(state, "startup_phase", "")) == "blocked":
        return False
    center_view = str(getattr(state, "center_view", ""))
    if center_view == ScreenMode.ONBOARDING:
        return False
    if center_view not in {ScreenMode.HOME, ""}:
        return False
    if str(read_value(getattr(state, "errors", None), "refresh_error", default="") or "").strip():
        return False

    snapshot = select_health_snapshot(state)
    runtime_state = str(read_value(read_value(snapshot, "runtime", default=None), "state", default="") or "")
    api_state = _health_state(state, "api", "api_state")
    pta_state = _health_state(state, "pta", "pta_session_state")
    cards = select_problem_set_cards(state)

    if str(getattr(state, "startup_phase", "")) == "booting":
        return True
    if runtime_state in {"booting", "checking"}:
        return True
    if api_state == "checking" or pta_state in {"checking", "logging_in"}:
        return True
    if cards is None and pta_state == "checking":
        return True
    return False


def startup_progress_lines(state) -> list[str]:
    if is_queue_preparation_loading_screen(state):
        return queue_preparation_progress_lines(state)

    api_state = _health_state(state, "api", "api_state", default="checking")
    pta_state = _health_state(state, "pta", "pta_session_state", default="checking")
    frame = status_animation_frame(state)
    lines = [f"{frame} 正在启动，请稍候…"]
    if api_state == "checking":
        lines.append(f"{frame} 正在检查 API 配置")
    else:
        lines.append(f"API：{localize_text(api_state)}")
    if pta_state == "checking":
        lines.append(f"{frame} 正在检查 PTA 会话")
    elif pta_state == "logging_in":
        lines.append(f"{frame} 正在等待 PTA 登录完成")
    else:
        lines.append(f"PTA：{localize_text(pta_state)}")
    if _waiting_for_problem_sets(state, pta_state):
        lines.append(f"{frame} 正在加载题集")
    else:
        lines.append("题集：等待检查完成")
    return lines


def queue_preparation_progress_lines(state) -> list[str]:
    frame = status_animation_frame(state)
    selected_sets = len(getattr(state, "selected_sets", set()) or [])
    selection_parts = []
    if selected_sets:
        selection_parts.append(f"{selected_sets} 个题单")
    selection_text = " / ".join(selection_parts) or "已选择内容"
    return [
        f"{frame} 正在准备执行队列…",
        f"{frame} 正在获取题目与缓存",
        f"选择：{selection_text}",
        "完成后将进入执行工作台",
    ]


def startup_detail_text(state) -> str:
    lines = startup_progress_lines(state)
    runtime_detail = localize_text(
        read_value(
            read_value(select_health_snapshot(state), "runtime", default=None),
            "detail",
            default=read_value(state, "message", default=""),
        )
    )
    if runtime_detail and runtime_detail not in lines:
        lines.extend(["", runtime_detail])
    return "\n".join(lines)


def _waiting_for_problem_sets(state, pta_state: str) -> bool:
    return select_problem_set_cards(state) is None and pta_state in {"checking", "ready"}
