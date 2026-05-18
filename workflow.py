"""Workflow engine for queue-based PTA solving."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import unified_diff
from typing import Iterable

from ai_client import AISolver, SolveRequest, summarize_history
from app_models import (
    AttemptRecord,
    ProblemSetSummary,
    ProblemSummary,
    SubmissionResult,
    TaskItem,
    TaskRun,
    UserPreferences,
)
from local_store import LocalStore
from pta_models import ProblemRow, ProblemSetCandidate


TERMINAL_ITEM_STATUSES = {
    "accepted",
    "failed",
    "skipped",
}


@dataclass(slots=True)
class WorkflowEvent:
    message: str
    task: TaskRun
    item: TaskItem | None = None
    attempt: AttemptRecord | None = None
    requires_review: bool = False
    queue_finished: bool = False


def classify_submission_result(text: str) -> SubmissionResult:
    raw_text = (text or "").strip()
    normalized = raw_text.lower()
    kind = "unknown"
    summary = raw_text or "No judge result captured."

    keyword_groups = [
        ("accepted", ["accepted", "通过", "正确", "满分"]),
        ("compile_error", ["compile error", "编译错误", "编译失败"]),
        ("runtime_error", ["runtime error", "运行时错误", "段错误", "segmentation"]),
        ("time_limit", ["time limit exceeded", "超时", "tle"]),
        ("format_error", ["presentation error", "格式错误", "输出格式"]),
        ("wrong_answer", ["wrong answer", "答案错误", "部分正确", "未通过"]),
    ]
    for candidate_kind, keywords in keyword_groups:
        if any(keyword in normalized for keyword in keywords):
            kind = candidate_kind
            break

    accepted = kind == "accepted"
    if not raw_text:
        summary = "Submission sent, but no result text was captured."

    return SubmissionResult(
        kind=kind,
        raw_text=raw_text,
        summary=summary,
        accepted=accepted,
    )


class WorkflowEngine:
    def __init__(self, store: LocalStore, solver: AISolver | None = None) -> None:
        self.store = store
        self.solver = solver or AISolver()

    @staticmethod
    def problem_set_from_candidate(candidate: ProblemSetCandidate) -> ProblemSetSummary:
        return ProblemSetSummary(
            problem_set_id=candidate.id,
            name=candidate.name,
            url=candidate.url,
            source=candidate.source,
            course_name=candidate.course_name,
            teacher_name=candidate.teacher_name,
            deadline=candidate.deadline,
            problem_count=candidate.problem_count,
            status=candidate.status,
            context=candidate.context,
        )

    @staticmethod
    def problem_from_row(row: ProblemRow, problem_set_id: str = "") -> ProblemSummary:
        problem_id = row.url or f"{problem_set_id}:{row.label}:{row.row_index}"
        return ProblemSummary(
            problem_id=problem_id,
            label=row.label,
            title=row.title,
            url=row.url,
            problem_set_id=problem_set_id,
            row_index=row.row_index,
            status_text=row.status_text,
            accepted=row.accepted,
        )

    def create_single_problem_task(
        self,
        problem: ProblemSummary,
        preferences: UserPreferences,
        problem_set: ProblemSetSummary | None = None,
    ) -> TaskRun:
        task = TaskRun.new(
            mode="single",
            title=f"{problem.label} {problem.title}".strip(),
            items=[TaskItem.new(problem)],
            preferences=preferences,
            problem_set=problem_set,
        )
        self.store.save_task(task)
        self.store.log("info", f"created single task {task.task_id} for {problem.title}")
        return task

    def create_problem_set_task(
        self,
        problem_set: ProblemSetSummary,
        problems: list[ProblemSummary],
        preferences: UserPreferences,
    ) -> TaskRun:
        items = [TaskItem.new(problem) for problem in problems]
        task = TaskRun.new(
            mode="problem_set",
            title=problem_set.name,
            items=items,
            preferences=preferences,
            problem_set=problem_set,
        )
        self.store.save_task(task)
        self.store.log("info", f"created problem-set task {task.task_id} with {len(items)} items")
        return task

    def continue_task(self, task: TaskRun, client) -> WorkflowEvent:
        task.status = "running"
        self._advance_to_next_actionable(task)
        event = WorkflowEvent(message="Queue resumed.", task=task, item=task.current_item())

        while True:
            item = task.current_item()
            if item is None:
                task.status = "completed"
                self.store.save_task(task)
                return WorkflowEvent("Queue completed.", task, queue_finished=True)

            if item.problem.accepted and task.preferences.skip_accepted and item.status == "pending":
                item.status = "skipped"
                item.skip_reason = "Already marked as accepted on PTA."
                item.touch()
                self.store.save_task(task)
                self._advance_to_next_actionable(task)
                continue

            if item.status in {"pending", "retrying"}:
                attempt = self._generate_attempt(task, item, client)
                event = WorkflowEvent(
                    message=f"Generated v{attempt.version} for {item.problem.label}.",
                    task=task,
                    item=item,
                    attempt=attempt,
                    requires_review=task.preferences.submission_policy != "auto_submit",
                )
                self.store.save_task(task)
                if task.preferences.submission_policy != "auto_submit":
                    task.status = "paused"
                    self.store.save_task(task)
                    return event

            if item.status == "review_ready":
                if task.preferences.submission_policy == "generate_only":
                    task.status = "paused"
                    self.store.save_task(task)
                    return WorkflowEvent(
                        "Code generated. Submission policy is generate-only.",
                        task,
                        item=item,
                        requires_review=True,
                    )
                if task.preferences.submission_policy == "review_required":
                    task.status = "paused"
                    self.store.save_task(task)
                    return WorkflowEvent(
                        "Review required before submission.",
                        task,
                        item=item,
                        requires_review=True,
                    )
                event = self.submit_current(task, client)
                if event.requires_review or event.queue_finished:
                    return event
                if task.status == "paused":
                    return event
                continue

            if item.status in TERMINAL_ITEM_STATUSES:
                self._advance_to_next_actionable(task)
                continue

            task.status = "paused"
            self.store.save_task(task)
            return WorkflowEvent(
                f"Queue paused on {item.problem.label} with status {item.status}.",
                task,
                item=item,
            )

    def submit_current(self, task: TaskRun, client) -> WorkflowEvent:
        item = task.current_item()
        if item is None:
            task.status = "completed"
            self.store.save_task(task)
            return WorkflowEvent("Queue completed.", task, queue_finished=True)

        attempt = self.store.load_attempt(task.task_id, item.last_attempt_id)
        if attempt is None:
            return WorkflowEvent("No generated attempt is available for submission.", task, item=item)

        self._ensure_problem_page(task, item, client)
        if not client.find_code_editor_and_fill(attempt.code):
            task.status = "paused"
            self.store.save_task(task)
            return WorkflowEvent("Could not locate the code editor on PTA.", task, item=item, attempt=attempt)

        if not client.find_and_click_submit():
            task.status = "paused"
            self.store.save_task(task)
            return WorkflowEvent("Could not locate the submit button on PTA.", task, item=item, attempt=attempt)

        result = classify_submission_result(client.get_submit_result())
        attempt.submission_result = result
        self.store.save_attempt(attempt)

        item.last_result = result
        item.status = "accepted" if result.accepted else result.kind
        item.touch()

        if result.accepted:
            self.store.log("info", f"{task.task_id}:{item.problem.label} accepted")
            self.store.save_task(task)
            self._advance_to_next_actionable(task)
            if task.current_item() is None:
                task.status = "completed"
                self.store.save_task(task)
                return WorkflowEvent(
                    f"{item.problem.label} accepted. Queue completed.",
                    task,
                    item=item,
                    attempt=attempt,
                    queue_finished=True,
                )
            return WorkflowEvent(
                f"{item.problem.label} accepted.",
                task,
                item=item,
                attempt=attempt,
            )

        if self._should_retry(task, item):
            item.status = "retrying"
            item.notes.append(f"Retry scheduled after {result.kind}.")
            self.store.log("warning", f"{task.task_id}:{item.problem.label} retry scheduled ({result.kind})")
            self.store.save_task(task)
            if task.preferences.submission_policy == "auto_submit":
                return self.continue_task(task, client)
            generated = self._generate_attempt(task, item, client)
            task.status = "paused"
            self.store.save_task(task)
            return WorkflowEvent(
                f"{item.problem.label} failed with {result.kind}. Generated retry v{generated.version}.",
                task,
                item=item,
                attempt=generated,
                requires_review=True,
            )

        item.status = "failed"
        item.notes.append(f"Stopped after {item.attempt_count} attempts: {result.kind}.")
        self.store.log("warning", f"{task.task_id}:{item.problem.label} failed after {item.attempt_count} attempts")
        self.store.save_task(task)

        if task.preferences.stop_on_first_failure:
            task.status = "paused"
            task.last_error = f"{item.problem.label} failed with {result.kind}."
            self.store.save_task(task)
            return WorkflowEvent(
                f"{item.problem.label} failed and the queue paused.",
                task,
                item=item,
                attempt=attempt,
            )

        self._advance_to_next_actionable(task)
        if task.current_item() is None:
            task.status = "completed"
            self.store.save_task(task)
            return WorkflowEvent(
                f"{item.problem.label} failed. Queue completed with failures.",
                task,
                item=item,
                attempt=attempt,
                queue_finished=True,
            )
        return WorkflowEvent(
            f"{item.problem.label} failed with {result.kind}. Moving to the next item.",
            task,
            item=item,
            attempt=attempt,
        )

    def pause_task(self, task: TaskRun) -> TaskRun:
        task.status = "paused"
        self.store.save_task(task)
        return task

    def skip_current(self, task: TaskRun, reason: str = "Skipped by user.") -> WorkflowEvent:
        item = task.current_item()
        if item is None:
            return WorkflowEvent("No current item to skip.", task)
        item.status = "skipped"
        item.skip_reason = reason
        item.touch()
        self._advance_to_next_actionable(task)
        task.status = "paused" if task.current_item() else "completed"
        self.store.save_task(task)
        return WorkflowEvent(f"{item.problem.label} skipped.", task, item=item, queue_finished=task.status == "completed")

    def rerun_failed(self, task: TaskRun) -> WorkflowEvent:
        rerun_count = 0
        for item in task.items:
            if item.status == "failed":
                item.status = "pending"
                item.last_result = None
                item.last_attempt_id = ""
                item.attempt_count = 0
                item.notes.append("Reset for rerun-failed.")
                item.touch()
                rerun_count += 1
        task.current_index = 0
        task.status = "queued"
        self._advance_to_next_actionable(task)
        self.store.save_task(task)
        return WorkflowEvent(f"Reset {rerun_count} failed items for rerun.", task)

    def load_attempts_for_item(self, task: TaskRun, item: TaskItem | None) -> list[AttemptRecord]:
        if item is None:
            return []
        return self.store.load_attempts(task.task_id, item.item_id)

    def diff_attempt_versions(
        self,
        attempts: Iterable[AttemptRecord],
        left_version: int,
        right_version: int,
    ) -> str:
        version_map = {attempt.version: attempt for attempt in attempts}
        left = version_map.get(left_version)
        right = version_map.get(right_version)
        if left is None or right is None:
            return "Requested attempt versions were not found."
        diff = unified_diff(
            left.code.splitlines(),
            right.code.splitlines(),
            fromfile=f"v{left.version}",
            tofile=f"v{right.version}",
            lineterm="",
        )
        result = "\n".join(diff)
        return result or "No code differences."

    def _generate_attempt(self, task: TaskRun, item: TaskItem, client) -> AttemptRecord:
        self._ensure_problem_content(task, item, client)
        attempts = self.store.load_attempts(task.task_id, item.item_id)
        previous_attempt = attempts[-1] if attempts else None
        previous_feedback = previous_attempt.submission_result.raw_text if previous_attempt and previous_attempt.submission_result else ""
        history = summarize_history(
            [
                f"v{attempt.version}: {attempt.submission_result.kind if attempt.submission_result else 'generated'}"
                for attempt in attempts
            ]
        )
        request = SolveRequest(
            title=item.problem.title,
            content=item.problem.content_snapshot,
            solver_mode=task.preferences.solver_mode,
            previous_code=previous_attempt.code if previous_feedback else "",
            judge_feedback=previous_feedback,
            edit_summary=previous_attempt.edit_summary if previous_attempt else "",
            attempt_index=item.attempt_count + 1,
            attempt_history=history,
        )
        prompt, code = self.solver.generate(request)
        attempt = AttemptRecord.new(
            task_id=task.task_id,
            item_id=item.item_id,
            version=item.attempt_count + 1,
            solver_mode=task.preferences.solver_mode,
            prompt=prompt,
            code=code,
            judge_feedback=previous_feedback,
            edit_summary="Generated by AI solver.",
        )
        self.store.save_attempt(attempt)
        item.attempt_count = attempt.version
        item.last_attempt_id = attempt.attempt_id
        item.status = "review_ready"
        if not item.started_at:
            item.started_at = attempt.created_at
        item.touch()
        return attempt

    def _ensure_problem_content(self, task: TaskRun, item: TaskItem, client) -> None:
        if item.problem.content_snapshot.strip():
            return
        self._ensure_problem_page(task, item, client)
        problem = client.get_problem_content()
        item.problem.title = problem.title or item.problem.title
        item.problem.content_snapshot = problem.content
        item.problem.url = problem.url or item.problem.url
        item.touch()
        self.store.save_task(task)

    def _ensure_problem_page(self, task: TaskRun, item: TaskItem, client) -> None:
        if item.problem.url:
            client.open_problem_url(item.problem.url)
            return
        if task.problem_set and task.problem_set.problem_set_id:
            client.enter_problem_set(task.problem_set.problem_set_id)
            client.goto_preferred_problem_type()
            client.click_problem_row(item.problem.row_index)
            problem = client.get_problem_content()
            item.problem.url = problem.url
            item.problem.content_snapshot = item.problem.content_snapshot or problem.content
            item.touch()
            self.store.save_task(task)

    def _should_retry(self, task: TaskRun, item: TaskItem) -> bool:
        if not task.preferences.auto_retry_enabled:
            return False
        retry_count = max(0, item.attempt_count - 1)
        return retry_count < task.preferences.max_retries

    def _advance_to_next_actionable(self, task: TaskRun) -> None:
        while task.current_index < len(task.items):
            item = task.items[task.current_index]
            if item.status in TERMINAL_ITEM_STATUSES:
                task.current_index += 1
                continue
            break
        task.touch()
