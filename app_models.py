"""Persistent application models for the interactive PTA workflow."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
import uuid


PROBLEM_ITEM_STATUSES = {
    "pending",
    "generating",
    "review_ready",
    "submitting",
    "accepted",
    "wrong_answer",
    "compile_error",
    "runtime_error",
    "time_limit",
    "format_error",
    "unknown",
    "retrying",
    "paused",
    "failed",
    "skipped",
}

TASK_RUN_STATUSES = {
    "queued",
    "running",
    "paused",
    "completed",
    "failed",
    "cancelled",
}

SUBMISSION_POLICIES = {
    "generate_only",
    "review_required",
    "auto_submit",
}

RETRY_PROFILES = {
    "off",
    "retry_3",
    "retry_10",
}

SOLVER_MODES = {
    "conservative",
    "aggressive",
}

SOLVER_PROFILES = {
    "focused",
    "balanced",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def dataclass_to_dict(value: Any) -> Any:
    if hasattr(value, "__dataclass_fields__"):
        return asdict(value)
    if isinstance(value, list):
        return [dataclass_to_dict(item) for item in value]
    if isinstance(value, dict):
        return {key: dataclass_to_dict(item) for key, item in value.items()}
    return value


@dataclass(slots=True)
class UserPreferences:
    submission_policy: str = "auto_submit"
    retry_profile: str = "retry_3"
    skip_accepted: bool = True
    solver_mode: str = "conservative"
    solver_profile: str = "focused"
    queue_concurrency: int = 1

    @property
    def auto_retry_enabled(self) -> bool:
        return self.retry_profile != "off"

    @property
    def max_retries(self) -> int:
        if self.retry_profile == "retry_10":
            return 10
        if self.retry_profile == "retry_3":
            return 3
        return 0

    @staticmethod
    def retry_profile_from_legacy(auto_retry_enabled: bool, max_retries: int) -> str:
        if not auto_retry_enabled or max_retries <= 0:
            return "off"
        if max_retries >= 10:
            return "retry_10"
        return "retry_3"

    def normalized(self) -> "UserPreferences":
        submission_policy = (
            self.submission_policy
            if self.submission_policy in SUBMISSION_POLICIES
            else "auto_submit"
        )
        retry_profile = self.retry_profile if self.retry_profile in RETRY_PROFILES else "retry_3"
        solver_mode = self.solver_mode if self.solver_mode in SOLVER_MODES else "conservative"
        solver_profile = self.solver_profile if self.solver_profile in SOLVER_PROFILES else "focused"
        return UserPreferences(
            submission_policy=submission_policy,
            retry_profile=retry_profile,
            skip_accepted=bool(self.skip_accepted),
            solver_mode=solver_mode,
            solver_profile=solver_profile,
            queue_concurrency=max(1, int(self.queue_concurrency or 1)),
        )

    @classmethod
    def from_dict(cls, payload: dict[str, Any] | None) -> "UserPreferences":
        if not isinstance(payload, dict):
            return cls()
        retry_profile = payload.get("retry_profile")
        if retry_profile not in RETRY_PROFILES:
            retry_profile = cls.retry_profile_from_legacy(
                bool(payload.get("auto_retry_enabled", True)),
                int(payload.get("max_retries", 3) or 0),
            )
        return cls(
            submission_policy=str(payload.get("submission_policy", "auto_submit") or "auto_submit"),
            retry_profile=str(retry_profile or "retry_3"),
            skip_accepted=bool(payload.get("skip_accepted", True)),
            solver_mode=str(payload.get("solver_mode", "conservative") or "conservative"),
            solver_profile=str(payload.get("solver_profile", "focused") or "focused"),
            queue_concurrency=int(payload.get("queue_concurrency", 1) or 1),
        ).normalized()


@dataclass(slots=True)
class ProblemSetSummary:
    problem_set_id: str
    name: str
    url: str
    source: str = ""
    course_name: str = ""
    teacher_name: str = ""
    deadline: str = ""
    problem_count: int | None = None
    status: str = "unknown"
    context: str = ""
    cached_at: str = field(default_factory=now_iso)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ProblemSetSummary":
        return cls(
            problem_set_id=str(payload.get("problem_set_id", "")),
            name=str(payload.get("name", "")),
            url=str(payload.get("url", "")),
            source=str(payload.get("source", "")),
            course_name=str(payload.get("course_name", "")),
            teacher_name=str(payload.get("teacher_name", "")),
            deadline=str(payload.get("deadline", "")),
            problem_count=payload.get("problem_count"),
            status=str(payload.get("status", "unknown")),
            context=str(payload.get("context", "")),
            cached_at=str(payload.get("cached_at", now_iso())),
        )


@dataclass(slots=True)
class ProblemSummary:
    problem_id: str
    label: str
    title: str
    url: str
    problem_set_id: str = ""
    row_index: int = -1
    status_text: str = ""
    accepted: bool = False
    source_type: str = ""
    content_snapshot: str = ""
    raw_content_snapshot: str = ""

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ProblemSummary":
        return cls(
            problem_id=str(payload.get("problem_id", "")),
            label=str(payload.get("label", "")),
            title=str(payload.get("title", "")),
            url=str(payload.get("url", "")),
            problem_set_id=str(payload.get("problem_set_id", "")),
            row_index=int(payload.get("row_index", -1)),
            status_text=str(payload.get("status_text", "")),
            accepted=bool(payload.get("accepted", False)),
            source_type=str(payload.get("source_type", "")),
            content_snapshot=str(payload.get("content_snapshot", "")),
            raw_content_snapshot=str(payload.get("raw_content_snapshot", "")),
        )


@dataclass(slots=True)
class SubmissionResult:
    kind: str
    raw_text: str
    summary: str
    accepted: bool
    score: str = ""
    submitted_at: str = field(default_factory=now_iso)

    @classmethod
    def from_dict(cls, payload: dict[str, Any] | None) -> "SubmissionResult | None":
        if not isinstance(payload, dict):
            return None
        return cls(
            kind=str(payload.get("kind", "unknown")),
            raw_text=str(payload.get("raw_text", "")),
            summary=str(payload.get("summary", "")),
            accepted=bool(payload.get("accepted", False)),
            score=str(payload.get("score", "")),
            submitted_at=str(payload.get("submitted_at", now_iso())),
        )


@dataclass(slots=True)
class AttemptRecord:
    attempt_id: str
    task_id: str
    item_id: str
    version: int
    solver_mode: str
    prompt: str
    code: str
    judge_feedback: str = ""
    edit_summary: str = ""
    manually_edited: bool = False
    created_at: str = field(default_factory=now_iso)
    submission_result: SubmissionResult | None = None

    @classmethod
    def new(
        cls,
        task_id: str,
        item_id: str,
        version: int,
        solver_mode: str,
        prompt: str,
        code: str,
        judge_feedback: str = "",
        edit_summary: str = "",
        manually_edited: bool = False,
    ) -> "AttemptRecord":
        return cls(
            attempt_id=new_id("attempt"),
            task_id=task_id,
            item_id=item_id,
            version=version,
            solver_mode=solver_mode,
            prompt=prompt,
            code=code,
            judge_feedback=judge_feedback,
            edit_summary=edit_summary,
            manually_edited=manually_edited,
        )

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "AttemptRecord":
        return cls(
            attempt_id=str(payload.get("attempt_id", "")),
            task_id=str(payload.get("task_id", "")),
            item_id=str(payload.get("item_id", "")),
            version=int(payload.get("version", 1)),
            solver_mode=str(payload.get("solver_mode", "conservative")),
            prompt=str(payload.get("prompt", "")),
            code=str(payload.get("code", "")),
            judge_feedback=str(payload.get("judge_feedback", "")),
            edit_summary=str(payload.get("edit_summary", "")),
            manually_edited=bool(payload.get("manually_edited", False)),
            created_at=str(payload.get("created_at", now_iso())),
            submission_result=SubmissionResult.from_dict(payload.get("submission_result")),
        )


@dataclass(slots=True)
class TaskItem:
    item_id: str
    problem: ProblemSummary
    status: str = "pending"
    current_stage: str = "pending"
    current_stage_label: str = "等待开始"
    next_action_label: str = "开始运行"
    blocking_issue_kind: str = ""
    attempt_count: int = 0
    last_attempt_id: str = ""
    last_result: SubmissionResult | None = None
    skip_reason: str = ""
    notes: list[str] = field(default_factory=list)
    started_at: str = ""
    updated_at: str = field(default_factory=now_iso)

    def touch(self) -> None:
        self.updated_at = now_iso()

    @classmethod
    def new(cls, problem: ProblemSummary) -> "TaskItem":
        return cls(item_id=new_id("item"), problem=problem)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "TaskItem":
        return cls(
            item_id=str(payload.get("item_id", "")),
            problem=ProblemSummary.from_dict(payload.get("problem", {})),
            status=str(payload.get("status", "pending")),
            current_stage=str(payload.get("current_stage", "pending")),
            current_stage_label=str(payload.get("current_stage_label", "等待开始")),
            next_action_label=str(payload.get("next_action_label", "开始运行")),
            blocking_issue_kind=str(payload.get("blocking_issue_kind", "")),
            attempt_count=int(payload.get("attempt_count", 0)),
            last_attempt_id=str(payload.get("last_attempt_id", "")),
            last_result=SubmissionResult.from_dict(payload.get("last_result")),
            skip_reason=str(payload.get("skip_reason", "")),
            notes=[str(item) for item in payload.get("notes", []) if str(item).strip()],
            started_at=str(payload.get("started_at", "")),
            updated_at=str(payload.get("updated_at", now_iso())),
        )


@dataclass(slots=True)
class TaskRun:
    task_id: str
    mode: str
    title: str
    status: str = "queued"
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
    problem_set: ProblemSetSummary | None = None
    items: list[TaskItem] = field(default_factory=list)
    current_index: int = 0
    preferences: UserPreferences = field(default_factory=UserPreferences)
    last_error: str = ""
    last_user_message: str = ""

    def touch(self) -> None:
        self.updated_at = now_iso()

    def current_item(self) -> TaskItem | None:
        if 0 <= self.current_index < len(self.items):
            return self.items[self.current_index]
        return None

    def counts(self) -> dict[str, int]:
        buckets = {
            "accepted": 0,
            "failed": 0,
            "skipped": 0,
            "pending": 0,
            "running": 0,
        }
        for item in self.items:
            if item.status == "accepted":
                buckets["accepted"] += 1
            elif item.status in {"failed", "wrong_answer", "compile_error", "runtime_error", "time_limit", "format_error", "unknown"}:
                buckets["failed"] += 1
            elif item.status == "skipped":
                buckets["skipped"] += 1
            elif item.status in {"pending", "review_ready", "paused", "retrying"}:
                buckets["pending"] += 1
            else:
                buckets["running"] += 1
        return buckets

    @classmethod
    def new(
        cls,
        mode: str,
        title: str,
        items: list[TaskItem],
        preferences: UserPreferences,
        problem_set: ProblemSetSummary | None = None,
    ) -> "TaskRun":
        return cls(
            task_id=new_id("task"),
            mode=mode,
            title=title,
            problem_set=problem_set,
            items=items,
            preferences=preferences.normalized(),
        )

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "TaskRun":
        return cls(
            task_id=str(payload.get("task_id", "")),
            mode=str(payload.get("mode", "single")),
            title=str(payload.get("title", "")),
            status=str(payload.get("status", "queued")),
            created_at=str(payload.get("created_at", now_iso())),
            updated_at=str(payload.get("updated_at", now_iso())),
            problem_set=ProblemSetSummary.from_dict(payload["problem_set"]) if isinstance(payload.get("problem_set"), dict) else None,
            items=[TaskItem.from_dict(item) for item in payload.get("items", [])],
            current_index=int(payload.get("current_index", 0)),
            preferences=UserPreferences.from_dict(payload.get("preferences")),
            last_error=str(payload.get("last_error", "")),
            last_user_message=str(payload.get("last_user_message", "")),
        )
