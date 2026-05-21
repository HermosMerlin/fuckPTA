"""Presentation contracts and snapshot builders shared by the backend and TUI."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable

from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, TaskItem, TaskRun


_STATUS_BADGES = {
    "accepted": "Accepted",
    "wrong_answer": "Wrong Answer",
    "compile_error": "Compile Error",
    "runtime_error": "Runtime Error",
    "time_limit": "Time Limit",
    "format_error": "Format Error",
    "failed": "Failed",
    "pending": "Pending",
    "review_ready": "Ready",
    "retrying": "Retrying",
    "paused": "Paused",
    "submitting": "Submitting",
    "generating": "Generating",
    "loading_problem": "Loading",
    "filling_editor": "Filling",
    "waiting_result": "Waiting",
    "skipped": "Skipped",
    "unknown": "Unknown",
}

_NEGATIVE_ACCEPTED_MARKERS = (
    "not accepted",
    "partially accepted",
    "partially correct",
    "未通过",
    "部分正确",
)

_QUEUE_ACTIONS = {
    "queued": ["start", "cancel"],
    "running": ["pause", "cancel"],
    "paused": ["resume", "submit_current", "cancel"],
    "completed": ["view_attempts"],
    "cancelled": ["view_attempts"],
    "failed": ["resume", "view_attempts", "cancel"],
}


@dataclass(slots=True)
class UiError:
    kind: str
    title: str
    detail: str
    recoverable: bool = True
    suggested_actions: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ApiHealth:
    state: str
    label: str
    detail: str = ""
    model: str = ""
    base_url: str = ""


@dataclass(slots=True)
class PtaHealth:
    state: str
    label: str
    detail: str = ""
    resume_action: str = ""


@dataclass(slots=True)
class BrowserHealth:
    state: str
    label: str
    detail: str = ""


@dataclass(slots=True)
class RuntimeHealth:
    state: str
    label: str
    detail: str = ""


@dataclass(slots=True)
class HealthSnapshot:
    api: ApiHealth
    pta: PtaHealth
    browser: BrowserHealth
    runtime: RuntimeHealth


@dataclass(slots=True)
class AuthActionResult:
    success: bool
    message: str
    state: str = ""
    session_state: str = ""
    error_kind: str = ""
    next_action: str = "none"
    browser_state: str = "unavailable"
    browser_label: str = ""
    resume_action: str | None = None
    interrupts_workflow: bool = True
    can_resume_client: bool = False

    def __post_init__(self) -> None:
        if self.state and not self.session_state:
            self.session_state = {
                "ready": "readable",
                "logging_in": "logging_in",
                "missing": "missing",
                "expired": "empty",
                "failed": "unreadable",
            }.get(self.state, self.state)
        elif self.session_state and not self.state:
            self.state = {
                "readable": "ready",
                "logging_in": "logging_in",
                "missing": "missing",
                "empty": "expired",
                "unreadable": "failed",
            }.get(self.session_state, self.session_state)


@dataclass(slots=True)
class ProblemSetCardModel:
    problem_set_id: str
    raw_name: str
    display_title: str
    display_subtitle: str
    display_deadline: str
    deadline_state: str
    deadline_sort_key: str
    display_status: str
    status_badge: str
    problem_count_label: str
    course_name: str
    teacher_name: str
    deadline: str
    problem_count: int
    status: str
    url: str
    selected: bool = False


@dataclass(slots=True)
class ProblemCardModel:
    problem_id: str
    label: str
    raw_title: str
    display_title: str
    display_status: str
    status_badge: str
    accepted: bool
    url: str
    row_index: int
    selected: bool = False


@dataclass(slots=True)
class QueueSummary:
    total: int
    accepted: int
    failed: int
    skipped: int
    pending: int
    running: int


@dataclass(slots=True)
class CurrentRunState:
    item_id: str = ""
    problem_label: str = ""
    problem_title: str = ""
    stage: str = ""
    stage_label: str = ""
    status: str = ""
    next_action_label: str = ""
    attempt_count: int = 0


@dataclass(slots=True)
class QueueItemView:
    item_id: str
    problem_id: str
    label: str
    title: str
    status: str
    status_badge: str
    stage: str
    stage_label: str
    next_action_label: str
    attempt_count: int
    blocking_issue_kind: str
    is_current: bool
    accepted: bool
    selected: bool = False


@dataclass(slots=True)
class BlockingIssue:
    kind: str
    title: str
    detail: str
    recoverable: bool = True
    suggested_actions: list[str] = field(default_factory=list)


@dataclass(slots=True)
class QueueSnapshot:
    task_id: str
    lifecycle: str
    title: str
    summary: QueueSummary
    current: CurrentRunState
    items: list[QueueItemView]
    available_actions: list[str]
    last_message: str = ""
    blocking_issue: BlockingIssue | None = None


@dataclass(slots=True)
class AttemptView:
    attempt_id: str
    version: int
    solver_mode: str
    created_at: str
    verdict: str
    verdict_badge: str
    judge_feedback: str
    edit_summary: str
    manually_edited: bool
    code: str
    prompt: str
    selected: bool = False


@dataclass(slots=True)
class AttemptListSnapshot:
    task_id: str
    item_id: str
    problem_label: str
    problem_title: str
    attempts: list[AttemptView]
    default_view: str = "result"


def normalize_problem_set_title(name: str) -> str:
    raw = " ".join((name or "").split())
    if not raw:
        return "未命名题集"
    separators = [" / ", "｜", "|", " - ", " — "]
    for separator in separators:
        if separator in raw:
            primary = raw.split(separator, 1)[0].strip()
            if primary:
                return primary
    return raw


def compress_problem_title(title: str, limit: int = 48) -> str:
    clean = " ".join((title or "").split())
    if len(clean) <= limit:
        return clean or "未命名题目"
    return clean[: limit - 1].rstrip() + "…"


def deadline_badge(deadline: str) -> tuple[str, str, str]:
    text = (deadline or "").strip()
    if not text:
        return ("No deadline", "none", "9999-12-31T23:59:59")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return (text, "unknown", text)
    now = datetime.now(parsed.tzinfo) if parsed.tzinfo else datetime.now()
    if parsed < now:
        return (f"Ended {parsed:%Y-%m-%d %H:%M}", "expired", parsed.isoformat())
    return (f"Due {parsed:%Y-%m-%d %H:%M}", "upcoming", parsed.isoformat())


def status_badge(status: str, accepted: bool = False, status_text: str = "") -> tuple[str, str]:
    if accepted:
        return ("Accepted", "accepted")
    clean = (status_text or status or "").strip()
    if not clean:
        return ("Unknown", "unknown")
    normalized = (status or "").strip().lower().replace(" ", "_")
    if normalized in _STATUS_BADGES:
        return (_STATUS_BADGES[normalized], normalized)
    lower_clean = clean.lower()
    if any(marker in lower_clean for marker in _NEGATIVE_ACCEPTED_MARKERS):
        return ("Wrong Answer", "wrong_answer")
    if "wrong answer" in lower_clean:
        return ("Wrong Answer", "wrong_answer")
    if "accepted" in lower_clean:
        return ("Accepted", "accepted")
    return (clean, normalized or "unknown")


def build_problem_set_card(summary: ProblemSetSummary, selected: bool = False) -> ProblemSetCardModel:
    title = normalize_problem_set_title(summary.name)
    deadline_label, deadline_state, deadline_sort_key = deadline_badge(summary.deadline)
    status_label, badge = status_badge(summary.status)
    subtitle_parts = [part for part in [summary.course_name.strip(), summary.teacher_name.strip()] if part]
    return ProblemSetCardModel(
        problem_set_id=summary.problem_set_id,
        raw_name=summary.name,
        display_title=title,
        display_subtitle=" / ".join(subtitle_parts) or "未提供课程信息",
        display_deadline=deadline_label,
        deadline_state=deadline_state,
        deadline_sort_key=deadline_sort_key,
        display_status=status_label,
        status_badge=badge,
        problem_count_label=f"{summary.problem_count or 0} problems",
        course_name=summary.course_name,
        teacher_name=summary.teacher_name,
        deadline=summary.deadline,
        problem_count=int(summary.problem_count or 0),
        status=summary.status,
        url=summary.url,
        selected=selected,
    )


def build_problem_card(problem: ProblemSummary, selected: bool = False) -> ProblemCardModel:
    status_label, badge = status_badge(problem.status_text, accepted=problem.accepted, status_text=problem.status_text)
    return ProblemCardModel(
        problem_id=problem.problem_id,
        label=problem.label,
        raw_title=problem.title,
        display_title=compress_problem_title(problem.title),
        display_status=status_label,
        status_badge=badge,
        accepted=problem.accepted,
        url=problem.url,
        row_index=problem.row_index,
        selected=selected,
    )


def build_queue_snapshot(
    task: TaskRun,
    *,
    lifecycle: str | None = None,
    last_message: str = "",
) -> QueueSnapshot:
    counts = task.counts()
    current_item = task.current_item()
    items = [build_queue_item_view(task, item, index == task.current_index) for index, item in enumerate(task.items)]
    blocking_issue = _build_blocking_issue(current_item, task.last_error)
    available_actions = _QUEUE_ACTIONS.get(lifecycle or task.status, ["view_attempts"])
    return QueueSnapshot(
        task_id=task.task_id,
        lifecycle=lifecycle or task.status,
        title=task.title,
        summary=QueueSummary(
            total=len(task.items),
            accepted=counts["accepted"],
            failed=counts["failed"],
            skipped=counts["skipped"],
            pending=counts["pending"],
            running=counts["running"],
        ),
        current=CurrentRunState(
            item_id=current_item.item_id if current_item else "",
            problem_label=current_item.problem.label if current_item else "",
            problem_title=current_item.problem.title if current_item else "",
            stage=current_item.current_stage if current_item else "",
            stage_label=current_item.current_stage_label if current_item else "",
            status=current_item.status if current_item else "",
            next_action_label=current_item.next_action_label if current_item else "",
            attempt_count=current_item.attempt_count if current_item else 0,
        ),
        items=items,
        available_actions=available_actions,
        last_message=last_message or task.last_user_message,
        blocking_issue=blocking_issue,
    )


def build_queue_item_view(item_task: TaskRun, item: TaskItem, is_current: bool) -> QueueItemView:
    label, badge = status_badge(item.status, accepted=item.status == "accepted")
    return QueueItemView(
        item_id=item.item_id,
        problem_id=item.problem.problem_id,
        label=item.problem.label,
        title=compress_problem_title(item.problem.title),
        status=item.status,
        status_badge=badge or label.lower().replace(" ", "_"),
        stage=item.current_stage,
        stage_label=item.current_stage_label,
        next_action_label=item.next_action_label,
        attempt_count=item.attempt_count,
        blocking_issue_kind=item.blocking_issue_kind,
        is_current=is_current,
        accepted=item.problem.accepted,
        selected=False,
    )


def build_attempt_list_snapshot(
    task: TaskRun,
    item: TaskItem | None,
    attempts: Iterable[AttemptRecord],
) -> AttemptListSnapshot:
    attempt_views = [build_attempt_view(attempt, selected=False) for attempt in attempts]
    if attempt_views:
        attempt_views[-1].selected = True
    return AttemptListSnapshot(
        task_id=task.task_id,
        item_id=item.item_id if item else "",
        problem_label=item.problem.label if item else "",
        problem_title=item.problem.title if item else "",
        attempts=attempt_views,
        default_view="result",
    )


def build_attempt_view(attempt: AttemptRecord, selected: bool = False) -> AttemptView:
    verdict_kind = attempt.submission_result.kind if attempt.submission_result else "generated"
    verdict_label = (
        attempt.submission_result.summary if attempt.submission_result else "Generated"
    )
    _, verdict_badge = status_badge(verdict_kind)
    return AttemptView(
        attempt_id=attempt.attempt_id,
        version=attempt.version,
        solver_mode=attempt.solver_mode,
        created_at=attempt.created_at,
        verdict=verdict_label,
        verdict_badge=verdict_badge,
        judge_feedback=attempt.judge_feedback,
        edit_summary=attempt.edit_summary,
        manually_edited=attempt.manually_edited,
        code=attempt.code,
        prompt=attempt.prompt,
        selected=selected,
    )


def _build_blocking_issue(item: TaskItem | None, task_error: str) -> BlockingIssue | None:
    if item is None or not item.blocking_issue_kind:
        if task_error:
            return BlockingIssue(
                kind="task_error",
                title="Queue paused",
                detail=task_error,
                recoverable=True,
                suggested_actions=["resume", "cancel"],
            )
        return None
    titles = {
        "auth_required": "需要重新登录 PTA",
        "editor_missing": "未找到代码编辑器",
        "submit_missing": "未找到提交按钮",
        "problem_load_failed": "题面加载失败",
        "submission_result_unknown": "无法识别判题结果",
    }
    actions = {
        "auth_required": ["open_login", "confirm_login"],
        "editor_missing": ["resume", "cancel"],
        "submit_missing": ["resume", "cancel"],
        "problem_load_failed": ["resume", "cancel"],
        "submission_result_unknown": ["resume", "view_attempts", "cancel"],
    }
    return BlockingIssue(
        kind=item.blocking_issue_kind,
        title=titles.get(item.blocking_issue_kind, "需要处理的阻塞问题"),
        detail=task_error or item.current_stage_label or item.problem.title,
        recoverable=True,
        suggested_actions=actions.get(item.blocking_issue_kind, ["resume", "cancel"]),
    )
