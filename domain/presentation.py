"""Presentation contracts and snapshot builders shared by the backend and TUI."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
import re

from app_models import ProblemSetSummary, TaskItem, TaskRun


_STATUS_BADGES = {
    "active": "Active",
    "accepted": "Accepted",
    "completed": "Completed",
    "done": "Completed",
    "finished": "Completed",
    "due": "截止中",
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

_FINISHED_PROBLEM_SET_STATUSES = {
    "accepted",
    "completed",
    "done",
    "finished",
    "closed",
}

_NEGATIVE_ACCEPTED_MARKERS = (
    "not accepted",
    "partially accepted",
    "partially correct",
    "未通过",
    "部分正确",
)

_METADATA_PASTED_JUNK_RE = re.compile(
    r"\s*[（(【\[]\s*(?:pasted|粘贴|已粘贴)\s*~?\s*\d*\s*(?:lines?|行)?\s*[）)】\]]\s*",
    re.IGNORECASE,
)

_METADATA_NOISE_RE = re.compile(
    r"\b(?:toggle\s+sidebar|active|history|pta|pintia|all\s*problem\s*sets?|problem\s*sets?|collect|favorite)\b|(?:题目集广场|全部题集|我的题集|收藏|返回|刷新)",
    re.IGNORECASE,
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


def normalize_problem_set_title(name: str) -> str:
    raw = _strip_problem_set_leading_date_prefix(_normalize_problem_set_title_punctuation(" ".join((name or "").split())))
    if not raw:
        return "未命名题集"
    separators = [" / ", "／", "｜", "|", " - ", " — ", " -- "]
    for separator in separators:
        if separator in raw:
            for candidate in [part.strip() for part in raw.split(separator) if part.strip()]:
                cleaned = _strip_problem_set_title_noise(candidate)
                if cleaned and not _looks_like_title_context_noise(cleaned):
                    return _normalize_problem_set_title_punctuation(cleaned)
            break
    return _normalize_problem_set_title_punctuation(_strip_problem_set_title_noise(raw)) or "未命名题集"


_TITLE_PUNCTUATION_TRANSLATION = str.maketrans(
    {
        "：": ":",
        "、": ".",
        "（": "(",
        "）": ")",
        "－": "-",
        "–": "-",
        "—": "-",
    }
)

_TITLE_LEADING_DATE_PREFIX_RE = re.compile(
    r"""
    ^\s*
    (?:
        \d{4}[./-]\d{1,2}(?:[./-]\d{1,2})?
        |\d{4}年\d{1,2}月(?:\d{1,2}[日号]?)?
    )
    (?:\s*[:：\-–—]\s*|\s+)
    """,
    re.VERBOSE,
)


def _normalize_problem_set_title_punctuation(text: str) -> str:
    return str(text or "").translate(_TITLE_PUNCTUATION_TRANSLATION)


def _strip_problem_set_leading_date_prefix(text: str) -> str:
    return _TITLE_LEADING_DATE_PREFIX_RE.sub("", str(text or "")).strip()


_TITLE_PASTED_JUNK_RE = re.compile(
    r"\s*[（(【\[]\s*(?:pasted|粘贴|已粘贴)\s*~?\s*\d*\s*(?:lines?|行)?\s*[）)】\]]\s*",
    re.IGNORECASE,
)

_TITLE_REPEATED_CONTEXT_RE = re.compile(
    r"\b(?:active|history|dashboard|problem\s*sets?|all\s*problem\s*sets?|pta|pintia|toggle\s*sidebar|collect|favorite)\b",
    re.IGNORECASE,
)

_TITLE_CHINESE_CONTEXT_RE = re.compile(r"(?:进行中|截止中|已结束|未开始|已完成|题集广场|全部题集|我的题集|返回|刷新|收藏)")

_TITLE_NOISE_BRACKET_RE = re.compile(
    r"""
    (?:
        \s*[（(【\[]\s*
        (?:(?:截止|截至|deadline|due|提交|提交时间|截止时间|剩余时间|remaining\s*time|time\s*left)\s*[:：]?\s*)?
        (?:(?:\d{4}[./年-]\d{1,2}(?:[./月-]\d{1,2})?(?:[日号])?(?:\s+\d{1,2}:\d{2})?)|(?:\d{1,2}[./-]\d{1,2}(?:\s+\d{1,2}:\d{2})?)|(?:\d{1,2}:\d{2}))
        \s*[）)】\]]\s*
    )+$
    """,
    re.IGNORECASE | re.VERBOSE,
)

_TITLE_NOISE_SEPARATOR_RE = re.compile(
    r"""
    (?:
        \s*[-–—|/·•]\s*
        (?:(?:截止|截至|deadline|due|提交|提交时间|截止时间|剩余时间|remaining\s*time|time\s*left)\s*[:：]?\s*)?
        (?:(?:\d{4}[./年-]\d{1,2}(?:[./月-]\d{1,2})?(?:[日号])?(?:\s+\d{1,2}:\d{2})?)|(?:\d{1,2}[./-]\d{1,2}(?:\s+\d{1,2}:\d{2})?)|(?:\d{1,2}:\d{2}))
    )+
    $
    """,
    re.IGNORECASE | re.VERBOSE,
)

_TITLE_INLINE_METADATA_RE = re.compile(
    r"""
    (?:\b(?:due|ended)\s+\d{1,2}/\d{1,2}(?:\s+\d{1,2}:\d{2})?\b)
    |(?:\b\d+\s+problems?\b)
    |(?:\b(?:accepted|completed|pending|active|due|ended)\b)
    |(?:(?:截止|截至|截止时间|提交时间|剩余|剩余时间|已结束|结束于)\s*[:：]?\s*(?:\d{4}[./年-]\d{1,2}(?:[./月-]\d{1,2})?(?:[日号])?(?:\s+\d{1,2}:\d{2})?|\d{1,2}[./-]\d{1,2}(?:\s+\d{1,2}:\d{2})?|\d{1,3}\s*(?:天|小时|分钟|分)))
    |(?:\b\d{1,2}:\d{2}\b)
    |(?:\d+\s*题(?:目)?)
    |(?:通过状态|已通过|未通过|截止中|进行中|已完成|未开始)
    """,
    re.IGNORECASE | re.VERBOSE,
)

_TITLE_LEADING_ROW_METADATA_RE = re.compile(
    r"""
    ^\s*
    (?:
        (?:D\s*[:：]\s*(?:余\s*\d+\s*天|逾\s*\d+\s*天|无期限|已截止))
        |(?:P\s*[:：]\s*(?:全部通过|未完全通过|未交|已交|通过|未通过))
        |(?:\d+\s*题(?:目)?)
    )
    \s*
    """,
    re.IGNORECASE | re.VERBOSE,
)

_TITLE_TAIL_DEADLINE_RE = re.compile(
    r"""
    \s+
    (?:关闭时间|开放时间|截止时间|提交时间|结束时间|截止|截至|due|deadline|close(?:d)?\s*time)
    \s*[:：]?\s*
    .*$
    """,
    re.IGNORECASE | re.VERBOSE,
)

_TITLE_TAIL_STATUS_TOKENS = {
    "已开放",
    "开放",
    "未开放",
    "已关闭",
    "关闭",
    "进行中",
    "截止中",
    "已结束",
    "未开始",
    "已完成",
}

_TITLE_TAIL_PERSON_RE = re.compile(r"[A-Z][A-Za-z.'_-]{1,31}")

_TITLE_EMPTY_BRACKET_RE = re.compile(r"\s*[（(【\[]\s*[）)】\]]\s*")


def _strip_problem_set_title_noise(text: str) -> str:
    cleaned = _strip_problem_set_leading_date_prefix(_normalize_problem_set_title_punctuation(_TITLE_PASTED_JUNK_RE.sub(" ", text or ""))).strip()
    if not cleaned:
        return ""
    for _ in range(6):
        updated = _strip_problem_set_leading_metadata(cleaned)
        updated = _strip_problem_set_tail_metadata(updated)
        updated = _TITLE_NOISE_BRACKET_RE.sub("", updated).strip()
        updated = _TITLE_NOISE_SEPARATOR_RE.sub("", updated).strip()
        updated = _TITLE_INLINE_METADATA_RE.sub(" ", updated).strip()
        updated = _strip_problem_set_tail_metadata(updated)
        updated = _TITLE_EMPTY_BRACKET_RE.sub(" ", updated).strip()
        updated = _remove_repeated_title_segments(updated)
        updated = _strip_context_noise_edges(updated)
        updated = re.sub(r"[\s\-–—|/·•]+$", "", updated).strip()
        updated = re.sub(r"\s{2,}", " ", updated).strip()
        if updated == cleaned:
            break
        cleaned = updated
        if not cleaned:
            break
    return cleaned


def _strip_problem_set_leading_metadata(text: str) -> str:
    cleaned = str(text or "").strip()
    for _ in range(4):
        updated = _TITLE_LEADING_ROW_METADATA_RE.sub("", cleaned).strip()
        if updated == cleaned:
            break
        cleaned = updated
        if not cleaned:
            break
    return cleaned


def _strip_problem_set_tail_metadata(text: str) -> str:
    cleaned = _TITLE_TAIL_DEADLINE_RE.sub("", str(text or "")).strip()
    if not cleaned:
        return ""

    parts = cleaned.split()
    if len(parts) <= 1:
        return cleaned

    strip_start = len(parts)
    saw_metadata_anchor = False
    index = len(parts) - 1
    while index > 0:
        token = parts[index].strip()
        if _looks_like_tail_person_name(token):
            strip_start = index
            index -= 1
            continue
        if _looks_like_tail_metadata_token(token):
            saw_metadata_anchor = True
            strip_start = index
            index -= 1
            continue
        break

    if saw_metadata_anchor and strip_start > 0:
        return " ".join(parts[:strip_start]).strip()
    return cleaned


def _looks_like_tail_metadata_token(token: str) -> bool:
    clean = token.strip()
    if not clean:
        return False
    if clean in _TITLE_TAIL_STATUS_TOKENS:
        return True
    lowered = clean.casefold()
    if lowered in {"open", "opened", "closed", "active", "available", "ended"}:
        return True
    return bool(re.search(r"(?:大学|学院|学校|中学|小学|university|college|school)$", clean, flags=re.IGNORECASE))


def _looks_like_tail_person_name(token: str) -> bool:
    clean = token.strip().strip(",，;；")
    if not clean:
        return False
    return bool(_TITLE_TAIL_PERSON_RE.fullmatch(clean))


def _remove_repeated_title_segments(text: str) -> str:
    parts = [part.strip() for part in re.split(r"\s*(?:/|／|｜|\||--|—|–)\s*", text) if part.strip()]
    if len(parts) <= 1:
        return text.strip()
    kept: list[str] = []
    seen: set[str] = set()
    for part in parts:
        key = re.sub(r"\W+", "", part, flags=re.UNICODE).casefold()
        if not key or key in seen or _looks_like_title_context_noise(part):
            continue
        seen.add(key)
        kept.append(part)
    return " / ".join(kept or parts[:1]).strip()


def _strip_context_noise_edges(text: str) -> str:
    cleaned = str(text or "").strip()
    cleaned = re.sub(
        r"^\s*(?:(?:进行中|截止中|已结束|未开始|已完成|题集广场|全部题集|我的题集|返回|刷新|收藏)|(?:active|history|dashboard|all\s*problem\s*sets?|problem\s*sets?|pta|pintia|toggle\s*sidebar|collect|favorite))\s*[:：\-–—|/·•]*\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s*[-–—|/·•]*\s*(?:题集广场|全部题集|我的题集|all\s*problem\s*sets?|problem\s*sets?|dashboard|pta|pintia)\s*$", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _looks_like_title_context_noise(text: str) -> bool:
    compact = " ".join(str(text or "").split()).strip()
    if not compact:
        return True
    if _TITLE_REPEATED_CONTEXT_RE.fullmatch(compact) or _TITLE_CHINESE_CONTEXT_RE.fullmatch(compact):
        return True
    return False


def compress_problem_title(title: str, limit: int = 48) -> str:
    clean = " ".join((title or "").split())
    if len(clean) <= limit:
        return clean or "未命名题目"
    return clean[: limit - 1].rstrip() + "…"


_DEADLINE_KEYWORD_RE = re.compile(
    r"(?:关闭时间|截止时间|提交时间|结束时间|截止|截至|due|deadline|close(?:d)?\s*time)",
    re.IGNORECASE,
)

_DEADLINE_DATETIME_RE = re.compile(
    r"""
    (?P<year>\d{4})
    [./年-]
    (?P<month>\d{1,2})
    [./月-]
    (?P<day>\d{1,2})
    (?:[日号])?
    (?:
        [T\s]+
        (?P<hour>\d{1,2})
        :
        (?P<minute>\d{2})
        (?: : (?P<second>\d{2}(?:\.\d+)?))?
        (?:\s*(?P<tz>Z|[+-]\d{2}:?\d{2}))?
    )?
    """,
    re.IGNORECASE | re.VERBOSE,
)


def deadline_badge(deadline: str) -> tuple[str, str, str]:
    text = (deadline or "").strip()
    if not text:
        return ("No deadline", "none", "9999-12-31T23:59:59")
    parsed = _parse_deadline_datetime(text)
    if parsed is None:
        return (text, "unknown", text)
    now = datetime.now(parsed.tzinfo) if parsed.tzinfo else datetime.now()
    compact = f"{parsed:%m/%d %H:%M}"
    if parsed < now:
        return (f"Ended {compact}", "expired", parsed.isoformat())
    return (f"Due {compact}", "upcoming", parsed.isoformat())


def remaining_time_badge(deadline: str, *, sort_key: str = "", state: str = "") -> tuple[str, str]:
    deadline_state = (state or "").strip().lower()
    sort_source = (sort_key or "").strip()
    if sort_source.startswith("9999-12-31"):
        sort_source = ""
    deadline_source = (deadline or "").strip()
    source = sort_source or deadline_source
    if not source:
        return ("无期限", "none")

    parsed = _parse_deadline_datetime(source)
    if parsed is None and sort_source and deadline_source:
        source = deadline_source
        parsed = _parse_deadline_datetime(source)
    if parsed is None:
        if deadline_state == "none":
            return ("无期限", "none")
        if deadline_state == "expired":
            return ("已截止", "expired")
        return (source, deadline_state or "unknown")

    now = datetime.now(parsed.tzinfo) if parsed.tzinfo else datetime.now()
    seconds = int((parsed - now).total_seconds())
    expired = seconds < 0 or deadline_state == "expired"
    label = _compact_day_duration(abs(seconds))
    return (f"逾{label}" if expired else f"余{label}", "expired" if expired else "upcoming")


def _compact_day_duration(seconds: int) -> str:
    return f"{max(1, (seconds + 86399) // 86400)}天"


def _parse_deadline_datetime(text: str) -> datetime | None:
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return None

    for candidate in _deadline_datetime_text_candidates(cleaned):
        parsed = _parse_deadline_datetime_candidate(candidate)
        if parsed is not None:
            return parsed
    return None


def _deadline_datetime_text_candidates(text: str) -> Iterable[str]:
    seen: set[str] = set()

    def add(value: str) -> Iterable[str]:
        clean = value.strip().strip("：:，,。;；")
        if clean and clean not in seen:
            seen.add(clean)
            yield clean

    for keyword_match in _DEADLINE_KEYWORD_RE.finditer(text):
        suffix = text[keyword_match.end() : keyword_match.end() + 80]
        deadline_match = _DEADLINE_DATETIME_RE.search(suffix)
        if deadline_match:
            yield from add(deadline_match.group(0))

    yield from add(text)
    for deadline_match in _DEADLINE_DATETIME_RE.finditer(text):
        yield from add(deadline_match.group(0))


def _parse_deadline_datetime_candidate(candidate: str) -> datetime | None:
    clean = candidate.strip()
    if not clean:
        return None
    try:
        return datetime.fromisoformat(clean.replace("Z", "+00:00"))
    except ValueError:
        pass

    match = _DEADLINE_DATETIME_RE.search(clean)
    if not match:
        return None

    year = int(match.group("year"))
    month = int(match.group("month"))
    day = int(match.group("day"))
    hour_text = match.group("hour")
    minute_text = match.group("minute")
    second_text = match.group("second") or "00"
    tz_text = _normalize_deadline_timezone(match.group("tz") or "")
    if hour_text is None or minute_text is None:
        normalized = f"{year:04d}-{month:02d}-{day:02d}T00:00:00"
    else:
        normalized = f"{year:04d}-{month:02d}-{day:02d}T{int(hour_text):02d}:{int(minute_text):02d}:{second_text}{tz_text}"
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def _normalize_deadline_timezone(value: str) -> str:
    if not value:
        return ""
    if value.upper() == "Z":
        return "+00:00"
    if re.fullmatch(r"[+-]\d{4}", value):
        return f"{value[:3]}:{value[3:]}"
    return value


def _extract_explicit_deadline_text(*sources: str) -> str:
    for source in sources:
        cleaned = " ".join(str(source or "").split()).strip()
        if not cleaned:
            continue
        for candidate in _deadline_datetime_text_candidates(cleaned):
            if _parse_deadline_datetime_candidate(candidate) is not None:
                return candidate
    return ""


def problem_set_card_sort_key(card: ProblemSetCardModel) -> tuple[int, str, str, str]:
    finished = _is_finished_problem_set_status(card.status)
    deadline_state = (card.deadline_state or "none").strip().lower()
    has_actionable_deadline = deadline_state in {"upcoming", "expired"}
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
        card.deadline_sort_key or "9999-12-31T23:59:59",
        card.display_title.casefold(),
        card.problem_set_id,
    )


def _is_finished_problem_set_status(status: str) -> bool:
    normalized = (status or "").strip().lower().replace(" ", "_")
    return normalized in _FINISHED_PROBLEM_SET_STATUSES


def _clean_problem_set_metadata_text(text: str) -> str:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return ""
    for _ in range(4):
        updated = _METADATA_PASTED_JUNK_RE.sub(" ", cleaned)
        updated = _METADATA_NOISE_RE.sub(" ", updated)
        updated = re.sub(r"^[\s\-–—|/·•]+", "", updated).strip()
        updated = re.sub(r"[\s\-–—|/·•]+$", "", updated).strip()
        updated = re.sub(r"\s{2,}", " ", updated).strip()
        if updated == cleaned:
            break
        cleaned = updated
    return cleaned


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
    deadline = _problem_set_effective_deadline(summary)
    deadline_label, deadline_state, deadline_sort_key = deadline_badge(deadline)
    status_label, badge = status_badge(summary.status)
    course_name = _clean_problem_set_metadata_text(summary.course_name)
    teacher_name = _clean_problem_set_metadata_text(summary.teacher_name)
    subtitle_parts = [part for part in [course_name, teacher_name] if part]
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
        problem_count_label="",
        course_name=course_name,
        teacher_name=teacher_name,
        deadline=deadline,
        problem_count=int(summary.problem_count or 0),
        status=summary.status,
        url=summary.url,
        selected=selected,
    )


def _problem_set_effective_deadline(summary: ProblemSetSummary) -> str:
    explicit = _extract_explicit_deadline_text(summary.name)
    if explicit:
        return explicit
    explicit = _extract_explicit_deadline_text(summary.deadline)
    if explicit:
        return explicit
    return (summary.deadline or "").strip()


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


def build_queue_item_view(_item_task: TaskRun, item: TaskItem, is_current: bool) -> QueueItemView:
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
